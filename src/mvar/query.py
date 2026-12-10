"""Request validation and result assembly.

A request is accepted only when it is a mapping with exactly the three
documented keys, a known tier name, an integer score floor in ``[0, 1000]``
and an integer limit in ``[1, LIMIT_MAX]`` (booleans are not integers).  A
malformed request is refused by :mod:`mvar.pipeline` before this module runs,
so it never reaches the cache, the index or the meter.

Assembly walks only the requested tier's posting list, which is stored best
first with the reference tie break.  The walk stops as soon as the score floor
is crossed (the list is descending) or the caller's limit of qualifying hits
is reached, so a request touches only the short answer prefix.  Order and
content therefore match the independent reference exactly.

Accounting: one unit is charged per posting entry examined on a cache miss
and one unit per hit emitted; a cache hit serves a copied resident and costs
nothing, which keeps a warm replay free.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = frozenset(("tier", "min_score", "limit"))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != _FIELDS:
        return False, "bad_keys"
    tier = spec["tier"]
    if not isinstance(tier, str) or tier not in index_mod.LEVEL_BY_NAME:
        return False, "bad_tier"
    floor = spec["min_score"]
    if not _is_int(floor) or not 0 <= floor <= SCORE_MAX:
        return False, "bad_min_score"
    limit = spec["limit"]
    if not _is_int(limit) or not 1 <= limit <= LIMIT_MAX:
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
    """Assemble the hits for an already validated request."""
    meter = meter if meter is not None else Meter()
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    level = index_mod.LEVEL_BY_NAME[name]

    cached = cache.get(spec)
    if cached is not None:
        return cached

    records = index["records"]
    hits = []
    for record_id in index["postings"][name]:
        meter.charge(1)
        record = records[record_id]
        score = index_mod.score_of(record, level)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break

    meter.charge(len(hits))
    cache.put(spec, hits)
    return hits
