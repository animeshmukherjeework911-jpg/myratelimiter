"""
Unit tests for SlidingWindowCounterLimiter.
Uses unittest.mock to freeze time — no real clock dependency.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import pytest
from unittest.mock import patch
from storage.memory_store import MemoryStore
from algorithms.sliding_window_counter import SlidingWindowCounterLimiter


def make_limiter(limit=5, window=60):
    return SlidingWindowCounterLimiter(storage=MemoryStore(), limit=limit, window_seconds=window)


class TestSlidingWindowCounterBasic:
    def test_first_request_allowed(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True
        assert result.remaining == 5  # estimated=0 before incr, remaining = limit - 0 = 5

    def test_requests_within_limit_all_allowed(self):
        limiter = make_limiter(limit=3)
        with patch("time.time", return_value=1000.0):
            results = [limiter.is_allowed("user:1") for _ in range(3)]
        assert all(r.allowed for r in results)

    def test_denies_over_limit(self):
        limiter = make_limiter(limit=3)
        with patch("time.time", return_value=1000.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.remaining == 0

    def test_different_keys_are_independent(self):
        limiter = make_limiter(limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:A")
            result_a = limiter.is_allowed("user:A")
            result_b = limiter.is_allowed("user:B")
        assert result_a.allowed is False
        assert result_b.allowed is True

    def test_result_fields_present(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.limit == 5
        assert result.remaining is not None
        assert result.retry_after is None

    def test_retry_after_set_on_denial(self):
        limiter = make_limiter(limit=1)
        with patch("time.time", return_value=1000.0):
            limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.retry_after is not None


class TestSlidingWindowCounterApproximation:
    def test_prev_window_contributes_fully_at_window_start(self):
        """
        At the very start of a new window (elapsed=0), prev_weight=1.0,
        so the full previous window count is factored in.
        """
        limiter = make_limiter(limit=10, window=60)
        # Fill previous window (window_id = 1000//60 = 16)
        with patch("time.time", return_value=1000.0):
            for _ in range(8):
                limiter.is_allowed("user:1")
        # Move to exact window boundary (window_id = 1020//60 = 17, elapsed = 1020%60 = 0)
        # prev_weight = (60-0)/60 = 1.0, estimated = 8*1.0 + 0 = 8 → allowed
        with patch("time.time", return_value=1020.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True

    def test_prev_window_contributes_partially_mid_window(self):
        """
        At 50% through the current window, prev_weight=0.5.
        If prev had limit requests, estimated = limit*0.5 + curr → may still allow.
        """
        limiter = make_limiter(limit=10, window=60)
        # Fill previous window (window_id=16, t=960-1019)
        with patch("time.time", return_value=1000.0):
            for _ in range(6):
                limiter.is_allowed("user:1")
        # Now at t=1050: window_id=17, elapsed=1050%60=30, prev_weight=0.5
        # estimated = 6*0.5 + 0 = 3 → well under limit=10
        with patch("time.time", return_value=1050.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True

    def test_no_boundary_burst(self):
        """
        Unlike fixed window, the counter should block boundary burst.
        prev window filled to limit → at new window start prev_weight=1.0
        so estimated = limit → denied.
        """
        limiter = make_limiter(limit=5, window=60)
        # Fill previous window completely (window_id=16, t=960-1019)
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
        # Move to exact window start (window_id=17, elapsed=0, prev_weight=1.0)
        # estimated = 5 * 1.0 + 0 = 5 = limit → denied
        with patch("time.time", return_value=1020.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is False, "prev window fully in scope — should be denied"
