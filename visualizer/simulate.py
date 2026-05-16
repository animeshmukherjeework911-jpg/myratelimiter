"""
Simulation engine: replay a traffic pattern against a rate limiter algorithm
with a controllable fake clock. Returns per-request outcomes for plotting.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dataclasses import dataclass
from unittest.mock import patch
from visualizer.traffic import Request


@dataclass
class Outcome:
    t: float
    key: str
    allowed: bool
    remaining: int


def simulate(limiter_cls, limiter_kwargs: dict, requests: list[Request]) -> list[Outcome]:
    """
    Replay `requests` against a fresh instance of `limiter_cls`.
    Uses a fake clock so time.time() returns each request's arrival time.

    Returns Outcome per request, or None entries if the algorithm isn't implemented yet.
    """
    from storage.memory_store import MemoryStore

    try:
        storage = MemoryStore()
        limiter = limiter_cls(storage=storage, **limiter_kwargs)
    except NotImplementedError:
        return []

    outcomes = []
    for req in requests:
        try:
            with patch("time.time", return_value=req.t):
                result = limiter.is_allowed(req.key)
            outcomes.append(Outcome(
                t=req.t,
                key=req.key,
                allowed=result.allowed,
                remaining=result.remaining,
            ))
        except NotImplementedError:
            return []

    return outcomes


def bucket_by_second(outcomes: list[Outcome], duration: int) -> tuple[list[int], list[int]]:
    """
    Aggregate outcomes into per-second allowed/denied counts for bar charts.
    Returns (allowed_per_sec, denied_per_sec) each of length `duration`.
    """
    allowed = [0] * duration
    denied = [0] * duration
    for o in outcomes:
        sec = min(int(o.t), duration - 1)
        if o.allowed:
            allowed[sec] += 1
        else:
            denied[sec] += 1
    return allowed, denied
