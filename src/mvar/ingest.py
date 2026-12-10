"""Intake for raw material build lines.

A material build line has six pipe separated segments::

    mat|model|w|h|nodes|us

Intake is strict and mirrors the independent reference reading of a batch:

* exactly six segments;
* the material name matches ``[a-z][a-z0-9_-]{1,15}``;
* the model is one of :data:`KINDS` after case/whitespace normalisation;
* ``w``/``h`` are plain integers in ``[128, 4096]`` and even;
* ``nodes`` is a plain integer in ``[4, 512]``;
* ``us`` is a plain integer in ``[100, 200000]``.

Every dropped line is filed under exactly one field level reason code, so the
reason buckets always add up to the rejected total.  Accepted records are
normalised (the model is lower cased) and never repaired from bad numbers.

Each raw line costs one unit for the split and validation pass; the record
filing work is charged by :mod:`mvar.index`.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ('opaque', 'masked', 'translucent', 'decal')
_KIND_SET = frozenset(KINDS)

_NAME_RE = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_NUMBER_RE = re.compile(r"-?[0-9]{1,7}\Z")

# field name, inclusive low, inclusive high, must be even
FIELDS = (
    ("w", 128, 4096, True),
    ("h", 128, 4096, True),
    ("nodes", 4, 512, False),
    ("us", 100, 200000, False),
)

# Stable presentation order for reject reason tallies.
REASON_ORDER = (
    "bad_fields",
    "bad_name",
    "bad_model",
    "bad_width",
    "bad_height",
    "bad_nodes",
    "bad_us",
)


def clean_kind(kind):
    """Normalise a model spelling for display and matching."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def check_line(line):
    """Return ``(record_without_id, "")`` or ``(None, reason_code)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind, t_w, t_h, t_nodes, t_us = parts
    if not _NAME_RE.match(name):
        return None, "bad_name"
    model = clean_kind(kind)
    if model not in _KIND_SET:
        return None, "bad_model"

    record = {"mat": name, "model": model}
    for text, (field, low, high, even) in zip(
        (t_w, t_h, t_nodes, t_us), FIELDS
    ):
        if not _NUMBER_RE.match(text):
            return None, "bad_" + field
        value = int(text)
        if even and value % 2:
            return None, "bad_" + field
        if not low <= value <= high:
            return None, "bad_" + field
        record[field] = value
    return record, ""


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short field level code
    to the number of lines dropped for it.  Ids are assigned in acceptance
    order starting at 0; the pipeline reassigns canonical ids after ordering
    the batch.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        payload, code = check_line(line)
        if payload is None:
            _bump(reasons, code)
            continue
        payload["id"] = len(records)
        records.append(payload)
    return records, reasons


def ordered_reasons(reasons):
    """Return the reason mapping in the stable :data:`REASON_ORDER`."""
    return {code: reasons[code] for code in REASON_ORDER if reasons.get(code)}
