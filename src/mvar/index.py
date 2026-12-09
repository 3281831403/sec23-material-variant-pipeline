"""Variant cost estimates and material tier postings.

Every accepted record is filed under every tier, so a request can walk a
short list instead of the whole table.  The estimate is meant to be a percentage
of the tier budget that reaches the output.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the level table is
still moving.

One unit is charged per record and tier placement.
"""

from __future__ import annotations

import json
import time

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

_MAGIC = "RTP1"


def score_of(record, level):
    """Predicted score for one record at one tier, as a percentage."""
    return round((record["w"] * record["h"] * record["nodes"]) / (level["px"] * level["nodes"]) * 1500, 3)


def feeds(record, level):
    """True when this record can serve the tier at all."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under every tier; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        for level in LEVELS:
            meter.charge(1)
            postings[level["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": int(time.time() * 1000),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
