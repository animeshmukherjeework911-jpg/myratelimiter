"""
Integration tests: real FastAPI app + middleware + MemoryStore.
No mocked time — tests real behavior end-to-end over HTTP.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

import pytest
from fastapi.testclient import TestClient
from fastapi import FastAPI
from algorithms.fixed_window import FixedWindowLimiter
from storage.memory_store import MemoryStore
from middleware.rate_limit_middleware import RateLimitMiddleware


def build_app(limit: int, window: int = 60) -> FastAPI:
    app = FastAPI()
    limiter = FixedWindowLimiter(storage=MemoryStore(), limit=limit, window_seconds=window)
    app.add_middleware(RateLimitMiddleware, limiter=limiter)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    return app


class TestRateLimitHeaders:
    def test_rate_limit_headers_present(self):
        client = TestClient(build_app(limit=5))
        resp = client.get("/ping", headers={"X-API-Key": "test-key"})
        assert resp.status_code == 200
        assert "X-RateLimit-Limit" in resp.headers
        assert "X-RateLimit-Remaining" in resp.headers
        assert resp.headers["X-RateLimit-Limit"] == "5"

    def test_remaining_decrements(self):
        client = TestClient(build_app(limit=5))
        for expected_remaining in [4, 3, 2, 1, 0]:
            resp = client.get("/ping", headers={"X-API-Key": "test-key"})
            assert int(resp.headers["X-RateLimit-Remaining"]) == expected_remaining


class TestRateLimitEnforcement:
    def test_429_after_limit_exceeded(self):
        client = TestClient(build_app(limit=3))
        for _ in range(3):
            client.get("/ping", headers={"X-API-Key": "limited-key"})
        resp = client.get("/ping", headers={"X-API-Key": "limited-key"})
        assert resp.status_code == 429
        assert resp.json()["error"] == "rate_limit_exceeded"
        assert "Retry-After" in resp.headers

    def test_different_api_keys_independent(self):
        client = TestClient(build_app(limit=2))
        for _ in range(2):
            client.get("/ping", headers={"X-API-Key": "key-A"})
        resp_a = client.get("/ping", headers={"X-API-Key": "key-A"})
        resp_b = client.get("/ping", headers={"X-API-Key": "key-B"})
        assert resp_a.status_code == 429
        assert resp_b.status_code == 200

    def test_ip_fallback_when_no_api_key(self):
        client = TestClient(build_app(limit=2))
        for _ in range(2):
            client.get("/ping")
        resp = client.get("/ping")
        assert resp.status_code == 429
