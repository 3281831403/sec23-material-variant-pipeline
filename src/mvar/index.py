"""Variant cost estimates and material tier postings.

Every accepted record is filed under each tier it can actually serve
(area, node count and duration budgets all fit).  A tier posting is stored
best first -- the same ordering the independent reference uses,
``(-score, material name, record id)`` -- so a request walks only the short
prefix it can emit instead of scanning the whole library.

The score is the reference slack formula worked out in integer arithmetic and
clamped to ``[0, SCORE_MAX]``; it is recomputed at query time rather than stored
twice.

Serialisation is a compact deterministic binary container behind the
``MVAR1`` magic: no wall clock, no indentation whitespace and no derived
postings (those are rebuilt from the records on load).  The same batch always
produces the same bytes, a round trip is byte identical and a batch is
independent of the order its lines arrived in.

One unit is charged per record filed.
"""

from __future__ import annotations

from . import Meter
from .ingest import KINDS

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

_MAGIC = b"MVAR1"
_VERSION = 1

_MODEL_CODE = {kind: code for code, kind in enumerate(KINDS)}
_MODEL_NAME = {code: kind for kind, code in _MODEL_CODE.items()}

# Fields that define a record's canonical position.  The integer id is
# position derived and never part of the ordering key.
_SORT_FIELDS = ("mat", "model", "w", "h", "nodes", "us")


def score_of(record, level):
    """Ground-truth adaptation score for one record at one tier.

    Worked from the three budget slacks with integer floor division, exactly
    like the independent reference; the result is clamped to ``[0, 1000]``.
    """
    area = record["w"] * record["h"]
    area_slack = (level["px"] - area) * 1000 // level["px"]
    layer_slack = (level["nodes"] - record["nodes"]) * 1000 // level["nodes"]
    time_slack = (level["us"] - record["us"]) * 1000 // level["us"]
    score = 1000 - (area_slack + layer_slack + time_slack) // 4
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


def canonical_key(record):
    """Ordering key that makes a batch independent of intake order."""
    return tuple(record[field] for field in _SORT_FIELDS)


def order_records(records):
    """Sort records into canonical order and assign positional ids."""
    ordered = sorted(records, key=canonical_key)
    for position, record in enumerate(ordered):
        record["id"] = position
    return ordered


def _ranked_ids(records, level):
    entries = [
        (score_of(record, level), record["mat"], record["id"])
        for record in records
        if feeds(record, level)
    ]
    entries.sort(key=lambda entry: (-entry[0], entry[1], entry[2]))
    return [entry[2] for entry in entries]


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under every tier it can serve.

    Each posting list holds record ids in result order.  One unit is charged
    per record filed; the five-tier ladder is fixed.
    """
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        meter.charge(1)
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(record["id"])
    for level in LEVELS:
        postings[level["name"]] = _ranked_ids(records, level)
    return _structure(records, postings)


def _encode_uvarint(value):
    """Unsigned LEB128 encoding."""
    value = int(value)
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _decode_uvarint(data, offset):
    value = 0
    shift = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def serialize(index):
    """Write the index's canonical record table as deterministic bytes.

    Postings are derived data and are not stored, so the payload stays small
    and a rebuilt index re-serialises to exactly these bytes.
    """
    records = index["records"]
    out = bytearray()
    out += _MAGIC
    out.append(_VERSION)
    out += _encode_uvarint(len(records))
    for record in records:
        name = record["mat"].encode("utf-8")
        out += _encode_uvarint(len(name))
        out += name
        out.append(_MODEL_CODE[record["model"]])
        for field in ("w", "h", "nodes", "us"):
            out += _encode_uvarint(record[field])
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if data[: len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown index payload")
    offset = len(_MAGIC)
    version = data[offset]
    offset += 1
    if version != _VERSION:
        raise ValueError("unsupported index payload version")
    count, offset = _decode_uvarint(data, offset)
    records = []
    for position in range(count):
        name_len, offset = _decode_uvarint(data, offset)
        if offset + name_len > len(data):
            raise ValueError("truncated index payload")
        name = data[offset:offset + name_len].decode("utf-8")
        offset += name_len
        if offset >= len(data):
            raise ValueError("truncated index payload")
        model = _MODEL_NAME.get(data[offset])
        offset += 1
        if model is None:
            raise ValueError("unknown model in index payload")
        record = {"id": position, "mat": name, "model": model}
        for field in ("w", "h", "nodes", "us"):
            value, offset = _decode_uvarint(data, offset)
            record[field] = value
        records.append(record)
    if offset != len(data):
        raise ValueError("trailing bytes in index payload")
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(record["id"])
    for level in LEVELS:
        postings[level["name"]] = _ranked_ids(records, level)
    return _structure(records, postings)
