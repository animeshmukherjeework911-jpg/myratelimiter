# Stage 1 — Setup

**Goal:** get the project running, understand the structure.

## Steps

```bash
cd myratelimiter
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Start Redis (needed for Stage 8 only, skip for now):
```bash
docker compose up -d
```

## Explore the codebase

Read these files in order — do not implement yet, just understand the contracts:

1. `storage/base.py`       — StorageBackend interface (what you'll implement in Stage 2)
2. `algorithms/base.py`    — RateLimiter + RateLimitResult (what every algorithm returns)
3. `server/app.py`         — how the FastAPI app is wired together

## Questions to answer before moving on

- What does `RateLimitResult.remaining` mean when the request is denied?
- Why does `StorageBackend` have both `incr` and `zadd`? Which algorithms need which?
- What is the `key` argument to `is_allowed`? What values could it take in production?

## Done when

You can describe what each file's role is without looking at it.
