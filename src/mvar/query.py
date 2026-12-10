"""Request validation and result assembly.

A request names a tier, a score floor and a result limit.  Validation is strict:
anything that is not exactly those three keys, with a known tier, an integer
floor in ``0..1000`` and an integer limit in ``1..50``, is refused before any
state is touched.

Assembly walks the tier's posting list, which is kept in best-first order, so it
can stop as soon as it has ``limit`` hits or the score drops below the floor.

One unit is charged per posted record examined.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("tier", "min_score", "limit")


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"

    name = spec["tier"]
    if not isinstance(name, str) or name not in index_mod.LEVEL_BY_NAME:
        return False, "bad_tier"

    floor = spec["min_score"]
    if isinstance(floor, bool) or not isinstance(floor, int) or not 0 <= floor <= SCORE_MAX:
        return False, "bad_score"

    limit = spec["limit"]
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"

    return True, ""


def _hit(record, name, score):
    return {
        "id": record["mat"],
        "tier": name,
        "score": score,
        "us": record["us"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request."""
    meter = meter if meter is not None else Meter()
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    level = index_mod.LEVEL_BY_NAME[name]
    records = index["records"]

    cached = cache.get(spec)
    if cached is not None:
        return [dict(hit) for hit in cached]

    hits = []
    for position in index["postings"][name]:
        meter.charge(1)
        record = records[position]
        score = index_mod.score_of(record, level)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break

    cache.put(spec, hits)
    return [dict(hit) for hit in hits]
