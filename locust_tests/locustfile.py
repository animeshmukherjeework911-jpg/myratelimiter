"""
Locust load test for myratelimiter.

Run:
  cd myratelimiter
  locust -f locust_tests/locustfile.py --host=http://localhost:8000

Then open http://localhost:8089 and configure:
  - Number of users
  - Spawn rate (users/sec)

What to observe:
  - At low load: 0% failures, low latency
  - As you exceed limit: 429 rate spikes (tracked as failures by Locust)
  - Retry-After header tells you when to back off

User classes below simulate different real-world traffic patterns.
"""

from locust import HttpUser, task, between, constant
import random
import string


def random_api_key(prefix: str = "") -> str:
    suffix = "".join(random.choices(string.ascii_lowercase, k=6))
    return f"{prefix}{suffix}"


class NormalUser(HttpUser):
    """
    Simulates a well-behaved client: low, steady request rate.
    Each NormalUser has a unique API key, so they don't share rate limit buckets.
    Expected behavior: 0% errors.
    """
    wait_time = between(1, 3)  # 1-3 seconds between requests

    def on_start(self):
        self.api_key = random_api_key("normal-")

    @task(3)
    def hit_fast_endpoint(self):
        self.client.get("/fast", headers={"X-API-Key": self.api_key})

    @task(1)
    def hit_slow_endpoint(self):
        self.client.get("/slow", headers={"X-API-Key": self.api_key})


class AggressiveUser(HttpUser):
    """
    Simulates a greedy client hammering the API with no back-off.
    Expected behavior: ~90%+ requests should hit 429 once limit is reached.
    Use this to verify your algorithm is actually blocking at the right threshold.
    """
    wait_time = constant(0.05)  # 20 requests/sec per user

    def on_start(self):
        self.api_key = random_api_key("aggressive-")

    @task
    def spam(self):
        with self.client.get(
            "/fast",
            headers={"X-API-Key": self.api_key},
            catch_response=True
        ) as resp:
            if resp.status_code == 429:
                resp.success()  # 429 is expected; don't count as failure


class SharedKeyUser(HttpUser):
    """
    Multiple users all sharing the same API key.
    Tests that concurrent requests to the same key are handled correctly.
    This is the race-condition test — use RedisStore + Lua script (Stage 6) to fix it.
    """
    wait_time = between(0.1, 0.5)

    @task
    def hit_shared(self):
        with self.client.get(
            "/fast",
            headers={"X-API-Key": "shared-global-key"},
            catch_response=True
        ) as resp:
            if resp.status_code == 429:
                resp.success()


class BurstUser(HttpUser):
    """
    Simulates a client that fires a burst of requests, then goes quiet.
    Good for testing token bucket behavior: burst is allowed, steady state enforced.
    """
    wait_time = between(5, 10)  # long wait between bursts

    def on_start(self):
        self.api_key = random_api_key("burst-")

    @task
    def send_burst(self):
        burst_size = 20
        for _ in range(burst_size):
            with self.client.get(
                "/fast",
                headers={"X-API-Key": self.api_key},
                catch_response=True
            ) as resp:
                if resp.status_code == 429:
                    resp.success()
