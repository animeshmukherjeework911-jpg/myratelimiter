# Stage 10 — Load Testing with Locust

**File:** `locust_tests/locustfile.py`
**Requires:** server running + all algorithms implemented

## Run

```bash
# Terminal 1: start the server
cd myratelimiter/server
uvicorn app:app --reload --port 8000

# Terminal 2: start locust
locust -f locust_tests/locustfile.py --host=http://localhost:8000
```

Open **http://localhost:8089** → set users + spawn rate → Start.

## Four user classes to try

| Class | Behavior | What to observe |
|-------|----------|-----------------|
| `NormalUser` | 1 req/1–3s, unique keys | 0% failure rate |
| `AggressiveUser` | 20 req/s, unique key | 429s spike quickly, then dominate |
| `SharedKeyUser` | Multiple users, same key | Race condition visible with MemoryStore |
| `BurstUser` | 20 req burst, then long wait | Token bucket: burst passes; fixed window: burst may split |

## What good behavior looks like

- **Below limit:** 0% failures, latency < 10ms overhead from rate limiter.
- **At limit:** failures appear exactly when the limit is reached.
- **Over limit:** failure rate stabilizes at `(actual_rate - limit) / actual_rate`.

## Experiment: compare algorithms

Change the algorithm in `server/app.py`, restart, and run the same Locust scenario.
Observe how `AggressiveUser` behaves differently against:
- FixedWindow vs SlidingWindowLog: boundary burst visible in FixedWindow
- TokenBucket vs FixedWindow: token bucket allows more initial burst

## Run headlessly (for scripted comparison)

```bash
locust -f locust_tests/locustfile.py --host=http://localhost:8000 \
  --users 50 --spawn-rate 10 --run-time 30s --headless \
  --only-summary
```

## Done when

You can articulate why each algorithm produces a different failure pattern under `AggressiveUser`.
