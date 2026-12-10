"""Bounded store for assembled request results.

The key of an entry is the whole request -- tier, score floor and limit -- so
two requests that differ in any deciding field never share an answer.  When
the store is full the least recently touched resident is evicted, which makes
admission deterministic and keeps a burst of distinct requests from growing
the store without bound.  A capacity of zero makes every write a no-op.

Stored values are copied on the way in and on the way out: a caller mutating
a returned list can never corrupt a later answer or the resident value.
"""

from __future__ import annotations

import copy
from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("min_score"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        value = self._data.get(key)
        if value is None:
            self.misses += 1
            return None
        self.hits += 1
        self._data.move_to_end(key)
        return copy.deepcopy(value)

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        stored = copy.deepcopy(value)
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = stored
            return
        if len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = stored

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data.keys())
