"""
Unit tests for TokenBucketLimiter.
Focus: burst behavior, steady-state refill, retry_after.

Setup: limit=capacity, refill_rate = limit / window_seconds
  e.g. limit=5, window=10 → refill_rate = 0.5 tokens/sec
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import pytest
from unittest.mock import patch
from storage.memory_store import MemoryStore
from algorithms.token_bucket import TokenBucketLimiter


def make_limiter(limit=5, window=10):
    # refill_rate = 0.5 tokens/sec
    return TokenBucketLimiter(storage=MemoryStore(), limit=limit, window_seconds=window)


class TestTokenBucketBasic:
    def test_first_request_allowed(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True
        assert result.remaining == 4

    def test_burst_up_to_capacity(self):
        """All requests up to capacity should be allowed at once."""
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            results = [limiter.is_allowed("user:1") for _ in range(5)]
        assert all(r.allowed for r in results)

    def test_denied_when_bucket_empty(self):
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


class TestTokenBucketRefill:
    def test_full_refill_allows_burst_again(self):
        """Drain bucket, wait long enough for full refill, burst again."""
        limiter = make_limiter(limit=5, window=10)  # refill_rate=0.5/s
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
            assert limiter.is_allowed("user:1").allowed is False
        # +10s = +5 tokens → full bucket
        with patch("time.time", return_value=1010.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True

    def test_partial_refill(self):
        """
        Drain bucket, wait 4s.
        refill_rate=0.5/s → 4s * 0.5 = 2 new tokens → exactly 2 allowed.
        """
        limiter = make_limiter(limit=5, window=10)
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
        with patch("time.time", return_value=1004.0):  # +2 tokens
            r1 = limiter.is_allowed("user:1")
            r2 = limiter.is_allowed("user:1")
            r3 = limiter.is_allowed("user:1")
        assert r1.allowed is True
        assert r2.allowed is True
        assert r3.allowed is False

    def test_tokens_capped_at_capacity(self):
        """Waiting much longer than needed should not exceed capacity."""
        limiter = make_limiter(limit=3, window=10)
        with patch("time.time", return_value=1000.0):
            limiter.is_allowed("user:1")  # 1 token used, 2 left
        # Wait 1000s — would give 50 tokens but capped at 3
        with patch("time.time", return_value=2000.0):
            results = [limiter.is_allowed("user:1") for _ in range(3)]
            over = limiter.is_allowed("user:1")
        assert all(r.allowed for r in results)
        assert over.allowed is False

    def test_no_refill_before_time_passes(self):
        """At the same timestamp, no refill happens."""
        limiter = make_limiter(limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False


class TestTokenBucketRetryAfter:
    def test_retry_after_set_on_denial(self):
        limiter = make_limiter(limit=1, window=10)  # refill_rate=0.1/s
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

    def test_retry_after_reflects_refill_time(self):
        """
        With refill_rate=0.5/s, an empty bucket needs 1/0.5 = 2s for 1 token.
        retry_after should be ~2s.
        """
        limiter = make_limiter(limit=5, window=10)  # refill_rate=0.5/s
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert abs(result.retry_after - 2.0) < 0.01
