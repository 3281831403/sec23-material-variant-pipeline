"""Variant cost estimates and material tier postings.

Each accepted record is filed under the tiers it can actually serve, so a
request can walk a short posting list instead of the whole table.  Posting lists
are held in best-first order (score high to low, name as the tie-break), which
lets a request stop as soon as it has enough hits or the floor is crossed.

Scores are percentages of the tier budget, clamped to ``0..1000``.

Serialisation is compact and deterministic: the record table and the postings
are packed as JSON without padding and then deflated.  No clocks or other run
dependent values are written, so the same index always produces the same bytes.

One unit is charged per record filed, regardless of how many tiers accept it.
"""

from __future__ import annotations

import json
import zlib

from . import Meter

LEVELS = (
    {"name": 'g32', "px": 16384, 'nodes': 32, 'us': 2000},
    {"name": 'g64', "px": 65536, 'nodes': 64, 'us': 4000},
    {"name": 'g128', "px": 262144, 'nodes': 128, 'us': 8000},
    {"name": 'g256', "px": 1048576, 'nodes': 256, 'us': 16000},
    {"name": 'g512', "px": 4194304, 'nodes': 512, 'us': 32000},
)

LEVEL_BY_NAME = {level["name"]: level for level in LEVELS}
LEVEL_NAMES = tuple(level["name"] for level in LEVELS)

SCORE_MAX = 1000
SCORE_FIELDS = ("mat", "model", "w", "h", "nodes", "us")

_MAGIC = b"MVI1"


def score_of(record, level):
    """Predicted score for one record at one tier, as a percentage.

    The score starts at the full budget and loses a quarter of the combined
    shortfall in area, layer count and build time.  It is never negative.
    """
    area = record["w"] * record["h"]
    area_slack = (level["px"] - area) * 1000 // level["px"]
    layer_slack = (level["nodes"] - record["nodes"]) * 1000 // level["nodes"]
    time_slack = (level["us"] - record["us"]) * 1000 // level["us"]
    score = SCORE_MAX - (area_slack + layer_slack + time_slack) // 4
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, level):
    """True when this record can serve the tier at all."""
    return (
        record["w"] * record["h"] <= level["px"]
        and record["nodes"] <= level["nodes"]
        and record["us"] <= level["us"]
    )


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under every tier it can serve; one unit per record."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for position, record in enumerate(records):
        meter.charge(1)
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(position)
    for name, level in zip(LEVEL_NAMES, LEVELS):
        postings[name].sort(
            key=lambda position: (-score_of(records[position], level), records[position]["mat"])
        )
    return _structure(records, postings)


def _row(record):
    return [record[field] for field in SCORE_FIELDS]


def serialize(index):
    """Write the index out as bytes."""
    payload = json.dumps(
        [[_row(record) for record in index["records"]], index["postings"]],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return b"".join((_MAGIC, zlib.compress(payload, 9)))


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if not isinstance(data, (bytes, bytearray)) or not data.startswith(_MAGIC):
        raise ValueError("unknown index payload")
    rows, postings = json.loads(zlib.decompress(bytes(data[len(_MAGIC):])).decode("utf-8"))
    records = [
        {"id": position, **dict(zip(SCORE_FIELDS, row))}
        for position, row in enumerate(rows)
    ]
    postings = {name: list(ids) for name, ids in postings.items()}
    return _structure(records, postings)
