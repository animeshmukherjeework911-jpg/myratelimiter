from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
from storage.base import StorageBackend


@dataclass
class RateLimitResult:
    allowed: bool
    limit: int           # max requests allowed in window
    remaining: int       # requests left in current window
    retry_after: Optional[float] = None  # seconds to wait if denied


class RateLimiter(ABC):
    """
    Base class for all rate limiter algorithms.

    Each algorithm answers one question: should this request be allowed?
    The identifier (key) is typically: user_id, api_key, or IP address.
    """

    def __init__(self, storage: StorageBackend, limit: int, window_seconds: int):
        self.storage = storage
        self.limit = limit
        self.window_seconds = window_seconds

    @abstractmethod
    def is_allowed(self, key: str) -> RateLimitResult:
        """
        Check if a request from `key` should be allowed.
        Must be implemented by each algorithm.
        """
        ...
