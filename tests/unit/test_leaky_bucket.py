"""
Unit tests for LeakyBucketLimiter.
Focus: drain behavior, overflow denial, constant output rate, retry_after.

Setup: capacity = limit, leak_rate = limit / window_seconds
  e.g. limit=5, window=10 → leak_rate = 0.5 requests/sec
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import pytest
from unittest.mock import patch
from storage.memory_store import MemoryStore
from algorithms.leaky_bucket import LeakyBucketLimiter


def make_limiter(limit=5, window=10):
    # leak_rate = 0.5 requests/sec
    return LeakyBucketLimiter(storage=MemoryStore(), limit=limit, window_seconds=window)


class TestLeakyBucketBasic:
    def test_first_request_allowed(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True
        assert result.remaining == 4

    def test_fill_up_to_capacity(self):
        """All requests up to capacity should be allowed at once."""
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            results = [limiter.is_allowed("user:1") for _ in range(5)]
        assert all(r.allowed for r in results)

    def test_denied_when_bucket_full(self):
        """One over capacity should be denied."""
        limiter = make_limiter(limit=3)
        with patch("time.time", return_value=1000.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.remaining == 0

    def test_remaining_decrements(self):
        limiter = make_limiter(limit=3)
        with patch("time.time", return_value=1000.0):
            r1 = limiter.is_allowed("user:1")
            r2 = limiter.is_allowed("user:1")
            r3 = limiter.is_allowed("user:1")
        assert r1.remaining == 2
        assert r2.remaining == 1
        assert r3.remaining == 0

    def test_result_fields_present(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.limit == 5
        assert result.remaining is not None
        assert result.retry_after is None

    def test_different_keys_are_independent(self):
        limiter = make_limiter(limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:A")
            result_a = limiter.is_allowed("user:A")
            result_b = limiter.is_allowed("user:B")
        assert result_a.allowed is False
        assert result_b.allowed is True


class TestLeakyBucketDrain:
    def test_full_drain_allows_burst_again(self):
        """Fill bucket, wait for full drain, burst again."""
        limiter = make_limiter(limit=5, window=10)  # leak_rate=0.5/s
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
            assert limiter.is_allowed("user:1").allowed is False
        # +10s → level drains by 5 (full capacity) → bucket empty again
        with patch("time.time", return_value=1010.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True

    def test_partial_drain(self):
        """
        Fill bucket to capacity=5, wait 4s.
        leak_rate=0.5/s → 4s * 0.5 = 2 drained → level=3 → 2 slots free.
        """
        limiter = make_limiter(limit=5, window=10)
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
        with patch("time.time", return_value=1004.0):  # drains 2 slots
            r1 = limiter.is_allowed("user:1")
            r2 = limiter.is_allowed("user:1")
            r3 = limiter.is_allowed("user:1")
        assert r1.allowed is True
        assert r2.allowed is True
        assert r3.allowed is False

    def test_level_floored_at_zero(self):
        """Waiting much longer than needed should not make level go negative."""
        limiter = make_limiter(limit=3, window=10)
        with patch("time.time", return_value=1000.0):
            limiter.is_allowed("user:1")  # level=1
        # Wait 1000s — drains way more than 1, but level floors at 0
        with patch("time.time", return_value=2000.0):
            results = [limiter.is_allowed("user:1") for _ in range(3)]
            over = limiter.is_allowed("user:1")
        assert all(r.allowed for r in results)
        assert over.allowed is False

    def test_no_drain_before_time_passes(self):
        """At the same timestamp, no draining happens."""
        limiter = make_limiter(limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False


class TestLeakyBucketRetryAfter:
    def test_retry_after_set_on_denial(self):
        limiter = make_limiter(limit=1, window=10)  # leak_rate=0.1/s
        with patch("time.time", return_value=1000.0):
            limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.retry_after is not None
        assert result.retry_after > 0

    def test_retry_after_is_none_on_allow(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.retry_after is None

    def test_retry_after_reflects_drain_time(self):
        """
        Fill bucket (capacity=5), one more request denied.
        level=5, need to drain to 4 so level+1 <= 5 → need to drain 1 slot.
        leak_rate=0.5/s → retry_after = (5+1-5) / 0.5 = 2.0s
        """
        limiter = make_limiter(limit=5, window=10)  # leak_rate=0.5/s
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert abs(result.retry_after - 2.0) < 0.01
