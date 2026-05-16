"""
STAGE 2 — MemoryStore
======================
A single-process, in-memory storage backend.
Thread-safe: use a threading.Lock around every mutation.
Data lives in plain Python dicts — no external dependencies.

Your job: implement every method so the algorithms can use it.

Hint on data structures:
  self._store      → dict mapping key → (value: str, expires_at: float | None)
  self._zsets      → dict mapping key → dict of {member: score}

expires_at = None means no expiry.
"""

import threading
import time
from typing import Optional
from .base import StorageBackend


class MemoryStore(StorageBackend):

    def __init__(self):
        self._lock = threading.Lock()
        self._store: dict = {}  # key → (value, expires_at)
        self._zsets: dict = {}  # key → {member: score}

    # ------------------------------------------------------------------ #
    # TODO: implement each method below.                                   #
    # Use self._lock as a context manager on every read AND write.         #
    # ------------------------------------------------------------------ #

    def get(self, key: str) -> Optional[str]:
        # Returns the string value stored at key, or None if missing or expired.
        # If the key exists but is expired: delete it from _store and return None.
        # If expires_at is None the key never expires — return the value as-is.
        with self._lock:
            if key in self._store:
                val, expires_at = self._store[key]

                if expires_at is not None and expires_at < time.time():
                    del self._store[key]
                    return None

                return val

            return None

    def set(self, key: str, value: str, ttl_seconds: Optional[int] = None) -> None:
        # Upsert: always overwrites an existing key, including its TTL.
        # If ttl_seconds is given, record expires_at = time.time() + ttl_seconds.
        # If ttl_seconds is None, the key has no expiry.
        # To update TTL only without changing the value, use expire() instead.
        with self._lock:
            self._store[key] = (
                value,
                time.time() + ttl_seconds if ttl_seconds is not None else None,
            )

    def incr(self, key: str) -> int:
        # Atomically increment an integer counter stored at key. Returns the new value.
        # Key missing or expired → treat as 0, store "1", return 1.
        # Key exists with a non-integer value → raise ValueError.
        # Preserves the existing expires_at on increment (does not reset TTL).
        # Operates on _store (not _zsets) — values are stored as strings.
        with self._lock:
            if key not in self._store:  # missing key
                self._store[key] = ("1", None)
                return 1

            value, expired_at = self._store[key]
            if expired_at is not None and expired_at < time.time():  # expired key
                self._store[key] = ("1", None)
                return 1

            try:
                v = int(value)
            except ValueError:
                raise ValueError(f"""Key {key} has non integer value""")

            self._store[key] = (str(v + 1), expired_at)
            return v + 1

    def expire(self, key: str, ttl_seconds: int) -> None:
        # Updates the TTL of an existing key without changing its value.
        # Sets expires_at = time.time() + ttl_seconds on the existing (value, _) tuple.
        # If the key does not exist in _store, do nothing (no error).

        with self._lock:
            if key in self._store:
                val, expire_at_old = self._store[key]
                self._store[key] = (val, time.time() + ttl_seconds)

    def delete(self, key: str) -> None:
        # Removes key from both _store and _zsets if present.
        # Silent no-op if the key does not exist in either.
        with self._lock:
            if key in self._store:
                del self._store[key]
            if key in self._zsets:
                del self._zsets[key]

    def zadd(self, key: str, score: float, member: str) -> None:
        # Adds or updates member in the sorted set at key with the given score.
        # _zsets[key] is a plain dict {member: score} — score is a float (typically a timestamp).
        # If the sorted set doesn't exist yet, create it.
        # If the member already exists, overwrite its score.
        with self._lock:
            self._zsets.setdefault(key, {})[member] = score

    def zremrangebyscore(self, key: str, min_score: float, max_score: float) -> None:
        # Removes all members from the sorted set at key whose score is in [min_score, max_score] (inclusive).
        # Used by sliding window log to evict timestamps older than the window.
        # If the key doesn't exist, do nothing.

        with self._lock:
            if key not in self._zsets:
                return

            self._zsets[key] = {
                member: score
                for member, score in self._zsets[key].items()
                if not (min_score <= score <= max_score)
            }

    def zcard(self, key: str) -> int:
        # Returns the number of members in the sorted set at key.
        # Returns 0 if the key does not exist in _zsets.
        with self._lock:
            return len(self._zsets.get(key, {}))