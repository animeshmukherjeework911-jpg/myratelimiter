"""
Traffic pattern generators.
Each returns a list of (timestamp, key) tuples representing incoming requests.
"""

from dataclasses import dataclass


@dataclass
class Request:
    t: float      # arrival time in seconds
    key: str = "user:1"


def steady(rate_per_sec: float, duration_sec: int, key: str = "user:1") -> list[Request]:
    """Constant arrival rate. rate_per_sec requests every second."""
    interval = 1.0 / rate_per_sec
    t = 0.0
    reqs = []
    while t < duration_sec:
        reqs.append(Request(t=t, key=key))
        t += interval
    return reqs


def burst_at_boundary(limit: int, window: int, key: str = "user:1") -> list[Request]:
    """
    Sends `limit` requests just before a window boundary and `limit` just after.
    Designed to expose the fixed-window boundary burst flaw.
    """
    reqs = []
    just_before = window - 0.1
    just_after = window + 0.1
    for i in range(limit):
        reqs.append(Request(t=just_before + i * 0.001, key=key))
    for i in range(limit):
        reqs.append(Request(t=just_after + i * 0.001, key=key))
    return reqs


def spike(
    normal_rate: float,
    spike_rate: float,
    spike_start: float,
    spike_end: float,
    duration: int,
    key: str = "user:1",
) -> list[Request]:
    """Normal rate with a sudden spike in [spike_start, spike_end]."""
    reqs = []
    t = 0.0
    while t < duration:
        rate = spike_rate if spike_start <= t <= spike_end else normal_rate
        reqs.append(Request(t=t, key=key))
        t += 1.0 / rate
    return reqs


def multi_user(rate_per_sec: float, duration_sec: int, n_users: int) -> list[Request]:
    """Multiple independent users each sending at rate_per_sec."""
    reqs = []
    for i in range(n_users):
        user_reqs = steady(rate_per_sec, duration_sec, key=f"user:{i}")
        offset = i * (1.0 / (rate_per_sec * n_users))
        for r in user_reqs:
            reqs.append(Request(t=r.t + offset, key=r.key))
    reqs.sort(key=lambda r: r.t)
    return reqs
