"""
Unit tests for FixedWindowLimiter.
Uses unittest.mock to freeze time — no real clock dependency.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import pytest
from unittest.mock import patch
from storage.memory_store import MemoryStore
from algorithms.fixed_window import FixedWindowLimiter


def make_limiter(limit=5, window=60):
    return FixedWindowLimiter(storage=MemoryStore(), limit=limit, window_seconds=window)


class TestFixedWindowBasic:
    def test_first_request_allowed(self):
        limiter = make_limiter(limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True
        assert result.remaining == 4

    def test_requests_within_limit_all_allowed(self):
        limiter = make_limiter(limit=3)
        with patch("time.time", return_value=1000.0):
            results = [limiter.is_allowed("user:1") for _ in range(3)]
        assert all(r.allowed for r in results)
        assert results[-1].remaining == 0

    def test_request_over_limit_denied(self):
        limiter = make_limiter(limit=3)
        with patch("time.time", return_value=1000.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.remaining == 0

    def test_new_window_resets_counter(self):
        limiter = make_limiter(limit=3, window=60)
        # Fill up window 1
        with patch("time.time", return_value=1000.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
        # Move to next window
        with patch("time.time", return_value=1060.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True
        assert result.remaining == 2

    def test_different_keys_independent(self):
        limiter = make_limiter(limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:A")
            result_a = limiter.is_allowed("user:A")
            result_b = limiter.is_allowed("user:B")
        assert result_a.allowed is False
        assert result_b.allowed is True

    def test_retry_after_is_set_on_denial(self):
        limiter = make_limiter(limit=1, window=60)
        with patch("time.time", return_value=1010.0):  # 10s into window
            limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.retry_after is not None
        assert result.retry_after <= 60


class TestFixedWindowBoundaryBurst:
    """
    Demonstrates the boundary burst problem — not a bug, an inherent property.
    Document this behavior, don't try to fix it (that's what sliding window is for).
    """

    def test_boundary_burst_possible(self):
        """
        A user can send 2x the limit in a short span if they straddle a window boundary.
        """
        limiter = make_limiter(limit=5, window=60)

        # Send 5 requests at end of window 1 (t=59)
        with patch("time.time", return_value=59.0):
            results_before = [limiter.is_allowed("user:1") for _ in range(5)]

        # Send 5 more requests at start of window 2 (t=60)
        with patch("time.time", return_value=60.0):
            results_after = [limiter.is_allowed("user:1") for _ in range(5)]

        assert all(r.allowed for r in results_before), "all 5 in window 1 should pass"
        assert all(r.allowed for r in results_after), "all 5 in window 2 should also pass"
        # Total: 10 requests in 1 second span — 2x the per-minute limit
