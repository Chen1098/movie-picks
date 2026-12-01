"""Typed access to the TMDB endpoints this application uses.

Sits between the transport (``TmdbClient``) and the domain logic: it knows
which endpoints exist and converts their JSON into ``models`` objects.

Deliberately absent: /movie/{id}/similar and /movie/{id}/recommendations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Iterable, Mapping, Protocol, Sequence

from ..models import Movie, MovieProfile

PAGE_SIZE = 20  # fixed by TMDB


class JsonClient(Protocol):
    """What this layer needs from a transport; lets tests plug in a fake."""

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any: ...

    def get_many(self, requests_: Sequence[tuple[str, Mapping[str, Any]]]) -> list[Any]: ...


@dataclass(frozen=True)
class DiscoverResult:
    movies: tuple[Movie, ...]
    total_results: int  # how many movies match the filters across all pages


class TmdbApi:
    def __init__(
        self,
        client: JsonClient,
        language: str,
        cast_size: int,
        ignored_keywords: Collection[str] = (),
    ) -> None:
        self._client = client
        self._language = language
        self._cast_size = cast_size
        self._ignored_keywords = frozenset(name.lower() for name in ignored_keywords)

    def discover(self, filters: Mapping[str, Any], pages: int = 1) -> DiscoverResult:
        return self.discover_many([(filters, pages)])[0]

    def discover_many(
        self, queries: Sequence[tuple[Mapping[str, Any], int]]
    ) -> list[DiscoverResult]:
        """Run several /discover/movie searches concurrently.

        Each query is (filters, pages). Every page of every query goes out in
        one concurrent batch; asking for a page past the end is harmless
        (TMDB returns an empty page).
        """
        requests_ = [
            ("/discover/movie", self._discover_params(filters, page))
            for filters, pages in queries
            for page in range(1, pages + 1)
        ]
        responses = iter(self._client.get_many(requests_))
        results = []
        for _, pages in queries:
            bodies = [next(responses) for _ in range(pages)]
            movies = tuple(
                Movie.from_api(item) for body in bodies for item in body.get("results", [])
            )
            results.append(DiscoverResult(movies, int(bodies[0].get("total_results", 0))))
        return results

    def profiles(self, movie_ids: Iterable[int]) -> dict[int, MovieProfile]:
        """Fetch genres, keywords, cast, crew and companies: one request per movie."""
        ids = list(dict.fromkeys(movie_ids))  # de-duplicate, keep order
        params = {"language": self._language, "append_to_response": "keywords,credits"}
        bodies = self._client.get_many([(f"/movie/{movie_id}", params) for movie_id in ids])
        return {
            movie_id: MovieProfile.from_api(body, self._cast_size, self._ignored_keywords)
            for movie_id, body in zip(ids, bodies)
        }

    def collection_movies(self, collection_id: int) -> tuple[Movie, ...]:
        """Movies of a franchise. Used by the offline evaluation only."""
        body = self._client.get(f"/collection/{collection_id}", {"language": self._language})
        return tuple(Movie.from_api(part) for part in body.get("parts", []))

    def _discover_params(self, filters: Mapping[str, Any], page: int) -> dict[str, Any]:
        return {
            "language": self._language,
            "include_adult": "false",
            "include_video": "false",
            **filters,
            "page": page,
        }
