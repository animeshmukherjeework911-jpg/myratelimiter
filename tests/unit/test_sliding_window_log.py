"""
Unit tests for SlidingWindowLogLimiter.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import pytest
from unittest.mock import patch
from storage.memory_store import MemoryStore
from algorithms.sliding_window_log import SlidingWindowLogLimiter


def make_limiter(limit=5, window=60):
    return SlidingWindowLogLimiter(storage=MemoryStore(), limit=limit, window_seconds=window)


class TestSlidingWindowLog:
    def test_allows_up_to_limit(self):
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

    def test_old_requests_slide_out(self):
        limiter = make_limiter(limit=3, window=60)
        with patch("time.time", return_value=1000.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
        # 61s later — all previous requests are outside the window
        with patch("time.time", return_value=1061.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True

    def test_no_boundary_burst(self):
        """
        Unlike fixed window, sliding window log should prevent boundary burst.
        """
        limiter = make_limiter(limit=3, window=60)
        # 3 requests near end of notional "minute 1"
        with patch("time.time", return_value=59.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
        # Try at t=60 — those 3 requests are still inside the 60s window
        with patch("time.time", return_value=60.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is False, "sliding window should block the boundary burst"
