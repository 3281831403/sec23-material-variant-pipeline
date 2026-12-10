"""Run summary.

The summary is the fixed flat shape the public contract pins: intake counters,
the total line count, the index placement count, request and emitted-hit
tallies, cache counters, the three busiest models as ``[name, count]`` pairs
and the format version.  Everything is derived from the state alone -- there
is no wall clock reading -- so the same state always renders to the same
text and ``json.loads(text)`` equals the summary exactly.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()

    per_model = {}
    for record in state["records"]:
        name = record["model"]
        per_model[name] = per_model.get(name, 0) + 1
    busiest = sorted(per_model.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "mats": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "indexed": int(state["index"].get("indexed", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_models": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as deterministic JSON text."""
    return json.dumps(report, indent=1, sort_keys=True)
