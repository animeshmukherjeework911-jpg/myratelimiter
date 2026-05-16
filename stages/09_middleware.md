# Stage 9 — HTTP Middleware

**File:** `middleware/rate_limit_middleware.py`
**Tests:** `pytest tests/integration/test_middleware.py -v`

## What to implement

`RateLimitMiddleware.dispatch` is called for every HTTP request before it reaches a route.

```
Request → dispatch() → call_next(request) → route handler → Response
```

### dispatch

1. Extract a key from the request using `_extract_key`.
2. Call `self.limiter.is_allowed(key)` → `RateLimitResult`.
3. Build headers:
   ```
   X-RateLimit-Limit:      str(result.limit)
   X-RateLimit-Remaining:  str(result.remaining)
   Retry-After:            str(int(result.retry_after))   # only on denial
   ```
4. If denied: return `JSONResponse(status_code=429, content={...}, headers=headers)`.
5. If allowed: `response = await call_next(request)`, attach headers, return response.

### _extract_key

Priority:
1. `X-API-Key` header → `"apikey:<value>"`
2. Client IP         → `"ip:<host>"`   (`request.client.host`)

## 429 response body

```json
{"error": "rate_limit_exceeded", "retry_after": 42.0}
```

`retry_after` is `null` if the algorithm didn't provide one.

## Done when

All tests in `tests/integration/test_middleware.py` pass.
