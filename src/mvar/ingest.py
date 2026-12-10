"""Intake for raw material build lines.

A line carries six pipe separated segments::

    name | model | width | height | nodes | duration

Every segment is checked before a record is filed.  Anything that does not
match the documented shape is dropped and counted under a short reason code, so
later stages only ever see records that are guaranteed to fold cleanly into a
variant tier.

Each raw line is charged one unit for the split; rejected lines are not charged
again, and accepted lines are charged once more by the index stage when they
are filed.  A normal line therefore costs two units in total.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ('opaque', 'masked', 'translucent', 'decal')

# The accepted spelling of a material name: lower case start, then up to
# fifteen further letters, digits, underscores or dashes.
NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")

# Integers only: an optional minus sign and at most seven digits.  A leading
# zero is tolerated here so out of range values get a range reason rather than
# a parsing reason.
NUMBER_PATTERN = re.compile(r"-?[0-9]{1,7}\Z")

# field, lowest value, highest value, must be even
FIELDS = (
    ("w", 128, 4096, True),
    ("h", 128, 4096, True),
    ("nodes", 4, 512, False),
    ("us", 100, 200000, False),
)


def clean_kind(kind):
    """Normalise a model spelling."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def check_line(line):
    """Return ``(record_without_id, "")`` or ``(None, reason_code)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"

    name, kind, t1, t2, t3, t4 = parts

    if not NAME_PATTERN.match(name):
        return None, "bad_name"

    model = clean_kind(kind)
    if model not in KINDS:
        return None, "bad_model"

    record = {"mat": name, "model": model}
    for text, (field, low, high, even) in zip((t1, t2, t3, t4), FIELDS):
        if not NUMBER_PATTERN.match(text):
            return None, "bad_number"
        value = int(text)
        if even and value % 2:
            return None, "bad_size"
        if not low <= value <= high:
            if field in ("w", "h"):
                return None, "bad_size"
            if field == "nodes":
                return None, "bad_nodes"
            return None, "bad_us"
        record[field] = value

    return record, ""


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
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
