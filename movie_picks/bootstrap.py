"""Builds the live object graph from ``Settings`` (the composition root).

Kept apart from the CLI so that other entry points (the evaluation scripts)
construct the application in exactly the same way.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, load_api_key, load_word_lists
from .tmdb.api import TmdbApi
from .tmdb.cache import ResponseCache
from .tmdb.client import TmdbClient


@dataclass
class Application:
    api: TmdbApi
    client: TmdbClient
    cache: ResponseCache | None

    def close(self) -> None:
        if self.cache is not None:
            self.cache.close()


def build_application(
    settings: Settings, *, use_cache: bool = True, clear_cache: bool = False
) -> Application:
    cache = None
    if use_cache:
        cache = ResponseCache(settings.cache_file, settings.cache_ttl_hours * 3600)
        if clear_cache:
            cache.clear()
    client = TmdbClient(
        load_api_key(),
        cache=cache,
        max_workers=settings.max_workers,
        requests_per_second=settings.requests_per_second,
        timeout_seconds=settings.request_timeout_seconds,
        max_retries=settings.max_retries,
    )
    ignored_keywords = [
        word
        for words in load_word_lists(settings.ignored_keywords_file).values()
        for word in words
    ]
    api = TmdbApi(client, settings.language, settings.cast_size, ignored_keywords)
    return Application(api, client, cache)
