"""
Integration tests for DistributedTokenBucketLimiter.
Requires a live Redis instance on localhost:6379.
Run: docker compose up -d

These tests mock time.time in Python — since `now` is passed as ARGV[1]
to the Lua script, the script honours the mocked value, making time-sensitive
tests fully deterministic without real sleeps.

Skip behaviour: if Redis is unreachable the whole module is skipped automatically.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import threading
import pytest
from unittest.mock import patch
import redis as redis_lib

from storage.redis_store import RedisStore
from algorithms.distributed_token_bucket import DistributedTokenBucketLimiter


# ---------------------------------------------------------------------------
# Skip the module if Redis is not running
# ---------------------------------------------------------------------------

def _redis_available() -> bool:
    try:
        redis_lib.Redis(host="localhost", port=6379).ping()
        return True
    except Exception:
        return False

if not _redis_available():
    pytest.skip("Redis not available on localhost:6379", allow_module_level=True)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def store():
    s = RedisStore(host="localhost", port=6379, db=15)  # db=15 keeps tests isolated
    yield s
    s._client.flushdb()  # clean up after every test


def make_limiter(store, limit=5, window=10):
    # refill_rate = 0.5 tokens/sec
    return DistributedTokenBucketLimiter(storage=store, limit=limit, window_seconds=window)


# ---------------------------------------------------------------------------
# Basic behaviour
# ---------------------------------------------------------------------------

class TestDistributedTokenBucketBasic:
    def test_first_request_allowed(self, store):
        limiter = make_limiter(store, limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True
        assert result.remaining == 4

    def test_burst_up_to_capacity(self, store):
        limiter = make_limiter(store, limit=5)
        with patch("time.time", return_value=1000.0):
            results = [limiter.is_allowed("user:1") for _ in range(5)]
        assert all(r.allowed for r in results)

    def test_denied_when_bucket_empty(self, store):
        limiter = make_limiter(store, limit=3)
        with patch("time.time", return_value=1000.0):
            for _ in range(3):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.remaining == 0

    def test_remaining_decrements(self, store):
        limiter = make_limiter(store, limit=3)
        with patch("time.time", return_value=1000.0):
            r1 = limiter.is_allowed("user:1")
            r2 = limiter.is_allowed("user:1")
            r3 = limiter.is_allowed("user:1")
        assert r1.remaining == 2
        assert r2.remaining == 1
        assert r3.remaining == 0

    def test_result_fields_present(self, store):
        limiter = make_limiter(store, limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.limit == 5
        assert result.remaining is not None
        assert result.retry_after is None

    def test_different_keys_are_independent(self, store):
        limiter = make_limiter(store, limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:A")
            result_a = limiter.is_allowed("user:A")
            result_b = limiter.is_allowed("user:B")
        assert result_a.allowed is False
        assert result_b.allowed is True


# ---------------------------------------------------------------------------
# Refill behaviour
# ---------------------------------------------------------------------------

class TestDistributedTokenBucketRefill:
    def test_full_refill_allows_burst_again(self, store):
        limiter = make_limiter(store, limit=5, window=10)  # refill_rate=0.5/s
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
            assert limiter.is_allowed("user:1").allowed is False
        # +10s → +5 tokens → full bucket
        with patch("time.time", return_value=1010.0):
            result = limiter.is_allowed("user:1")
        assert result.allowed is True

    def test_partial_refill(self, store):
        """
        Drain bucket (limit=5, refill=0.5/s).
        Wait 4s → +2 tokens → exactly 2 more requests allowed.
        """
        limiter = make_limiter(store, limit=5, window=10)
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
        with patch("time.time", return_value=1004.0):
            r1 = limiter.is_allowed("user:1")
            r2 = limiter.is_allowed("user:1")
            r3 = limiter.is_allowed("user:1")
        assert r1.allowed is True
        assert r2.allowed is True
        assert r3.allowed is False

    def test_tokens_capped_at_capacity(self, store):
        """Waiting far longer than needed should not exceed capacity."""
        limiter = make_limiter(store, limit=3, window=10)
        with patch("time.time", return_value=1000.0):
            limiter.is_allowed("user:1")  # 1 token used
        with patch("time.time", return_value=2000.0):  # 1000s later → capped at 3
            results = [limiter.is_allowed("user:1") for _ in range(3)]
            over = limiter.is_allowed("user:1")
        assert all(r.allowed for r in results)
        assert over.allowed is False

    def test_no_refill_at_same_timestamp(self, store):
        limiter = make_limiter(store, limit=2)
        with patch("time.time", return_value=1000.0):
            for _ in range(2):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False


# ---------------------------------------------------------------------------
# retry_after
# ---------------------------------------------------------------------------

class TestDistributedTokenBucketRetryAfter:
    def test_retry_after_set_on_denial(self, store):
        limiter = make_limiter(store, limit=1, window=10)  # refill_rate=0.1/s
        with patch("time.time", return_value=1000.0):
            limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert result.retry_after is not None
        assert result.retry_after > 0

    def test_retry_after_none_on_allow(self, store):
        limiter = make_limiter(store, limit=5)
        with patch("time.time", return_value=1000.0):
            result = limiter.is_allowed("user:1")
        assert result.retry_after is None

    def test_retry_after_reflects_refill_time(self, store):
        """
        limit=5, window=10 → refill_rate=0.5/s.
        Empty bucket needs 1/0.5 = 2s for one token → retry_after ≈ 2s.
        """
        limiter = make_limiter(store, limit=5, window=10)
        with patch("time.time", return_value=1000.0):
            for _ in range(5):
                limiter.is_allowed("user:1")
            result = limiter.is_allowed("user:1")
        assert result.allowed is False
        assert abs(result.retry_after - 2.0) < 0.01


# ---------------------------------------------------------------------------
# Concurrency correctness — the key proof that Lua atomicity works
# ---------------------------------------------------------------------------

class TestDistributedTokenBucketConcurrency:
    def test_no_over_admission_under_concurrent_requests(self, store):
        """
        Fire N threads simultaneously against a limit=10 bucket.
        Exactly 10 should be allowed, the rest denied, with no over-admission.
        """
        LIMIT = 10
        THREADS = 50
        limiter = make_limiter(store, limit=LIMIT, window=60)

        results = []
        lock = threading.Lock()

        def fire():
            r = limiter.is_allowed("shared-key")
            with lock:
                results.append(r.allowed)

        threads = [threading.Thread(target=fire) for _ in range(THREADS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        allowed_count = sum(results)
        assert allowed_count == LIMIT, (
            f"Expected exactly {LIMIT} allowed, got {allowed_count}"
        )
