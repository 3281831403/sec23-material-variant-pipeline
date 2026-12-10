"""End to end wiring.

``build`` turns a batch of raw lines into the state every later call works
against; ``plan`` answers one request; ``summarize`` and ``text`` expose the
run summary.

The intake is fed the whole batch at once and validates every line strictly:
rejected lines are fully counted but never become records or reach the index,
so the accepted ids are stable regardless of where junk sits in the batch.
Records are put into canonical order before indexing, which makes the derived
bytes and answers independent of the arrival order.

The meter handed to ``build`` accounts for intake and indexing work (the
counted build budget).  The state carries a separate meter that only query
assembly charges, so request-side budgets stay independent of corpus size.
"""

from __future__ import annotations

from . import Meter
from . import cache as cache_mod
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 8


def build(lines, capacity=DEFAULT_CAPACITY, meter=None):
    """Build the state for a batch of raw lines."""
    meter = meter if meter is not None else Meter()
    records, reasons = ingest_mod.parse_lines(lines, meter=meter)
    records = index_mod.order_records(records)
    index_obj = index_mod.build(records, meter=meter)
    accepted = len(records)
    rejected = sum(reasons.values())
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": cache_mod.Cache(capacity),
        "meter": Meter(),
        "stats": {
            "accepted": accepted,
            "rejected": rejected,
            "reject_reasons": reasons,
            "plans": 0,
            "candidates": 0,
        },
    }


def plan(state, spec):
    """Answer one request; ``{"ok": bool, "hits": [...]}``.

    A malformed request is refused before any work and returns
    ``{"ok": False, "reason": ..., "hits": []}``; it leaves the query meter,
    the cache, the counters and the index exactly as they were.
    """
    ok, reason = query_mod.validate(spec)
    if not ok:
        return {"ok": False, "reason": reason, "hits": []}
    hits = query_mod.run(
        state["index"], state["cache"], spec, meter=state["meter"]
    )
    state["stats"]["plans"] += 1
    state["stats"]["candidates"] += len(hits)
    return {"ok": True, "hits": hits}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
