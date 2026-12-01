"""HTTP transport for TMDB: concurrency, rate limiting, retries and caching.

This class knows nothing about movies. It turns (path, params) into JSON and
is the only place that performs network I/O, which keeps every other module
testable without a network.
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import requests
from requests.adapters import HTTPAdapter

from .cache import ResponseCache

BASE_URL = "https://api.themoviedb.org/3"
Request = tuple[str, Mapping[str, Any]]


class TmdbError(RuntimeError):
    """A request that could not be completed (bad key, bad input, outage)."""


@dataclass
class ClientStats:
    network_requests: int = 0
    cache_hits: int = 0
    retries: int = 0


class RateLimiter:
    """Spaces requests evenly so all threads together stay under a rate."""

    def __init__(self, requests_per_second: float) -> None:
        self._interval = 1.0 / requests_per_second
        self._lock = threading.Lock()
        self._next_slot = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self._interval
        if slot > now:
            time.sleep(slot - now)


class TmdbClient:
    def __init__(
        self,
        api_key: str,
        *,
        cache: ResponseCache | None = None,
        session: requests.Session | None = None,
        max_workers: int = 16,
        requests_per_second: float = 48.0,
        timeout_seconds: float = 15.0,
        max_retries: int = 4,
    ) -> None:
        self._api_key = api_key
        self._cache = cache
        self._max_workers = max_workers
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._limiter = RateLimiter(requests_per_second)
        self._stats_lock = threading.Lock()
        self.stats = ClientStats()
        if session is None:
            # One pooled session: connections are reused across threads
            # instead of paying a TLS handshake per request.
            session = requests.Session()
            session.mount("https://", HTTPAdapter(pool_maxsize=max_workers))
        self._session = session

    # -- public API ---------------------------------------------------------

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        params = dict(params or {})
        key = self._cache_key(path, params)
        if self._cache is not None:
            cached = self._cache.get(key)
            if cached is not None:
                self._count("cache_hits")
                return cached
        body = self._fetch(path, params)
        if self._cache is not None:
            self._cache.put(key, body)
        return body

    def get_many(self, requests_: Sequence[Request]) -> list[Any]:
        """Run many GETs concurrently; results keep the order of the input.

        Identical requests in one batch are sent once. Movies of the same
        year share genres and keywords, so their searches overlap.
        """
        if not requests_:
            return []
        keys = [self._cache_key(path, params) for path, params in requests_]
        unique = dict(zip(keys, requests_))  # one request per distinct key
        workers = min(self._max_workers, len(unique))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            bodies = pool.map(lambda request: self.get(*request), unique.values())
            by_key = dict(zip(unique, bodies))
        return [by_key[key] for key in keys]

    # -- internals ----------------------------------------------------------

    @staticmethod
    def _cache_key(path: str, params: Mapping[str, Any]) -> str:
        # The API key is added later, so it never becomes part of a cache key.
        return path + "?" + json.dumps(params, sort_keys=True, default=str)

    def _count(self, counter: str) -> None:
        with self._stats_lock:
            setattr(self.stats, counter, getattr(self.stats, counter) + 1)

    def _fetch(self, path: str, params: Mapping[str, Any]) -> Any:
        query = {**params, "api_key": self._api_key}
        for attempt in range(self._max_retries + 1):
            self._limiter.wait()
            self._count("network_requests")
            try:
                response = self._session.get(
                    BASE_URL + path, params=query, timeout=self._timeout
                )
            except requests.RequestException as error:
                # Report the error type only: the message contains the URL,
                # and the URL contains the API key.
                failure = f"network error ({type(error).__name__})"
            else:
                if response.status_code == 200:
                    return response.json()
                if response.status_code == 401:
                    raise TmdbError("TMDB rejected the API key (HTTP 401).")
                if response.status_code == 429:
                    failure = "rate limited (HTTP 429)"
                    time.sleep(float(response.headers.get("Retry-After", 1)))
                elif response.status_code >= 500:
                    failure = f"server error (HTTP {response.status_code})"
                else:
                    raise TmdbError(f"GET {path} failed: HTTP {response.status_code}")
            if attempt < self._max_retries:
                self._count("retries")
                time.sleep(0.5 * 2**attempt)  # exponential backoff
        raise TmdbError(f"GET {path} failed after retries: {failure}")
