"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters, the store statistics and the busiest models.  It carries no wall
clock reading, so two identical runs always render identical text.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["model"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    store = state["cache"].stats()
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
        "cache_hits": int(store["hits"]),
        "cache_misses": int(store["misses"]),
        "top_models": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
