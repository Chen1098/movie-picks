"""An in-memory stand-in for TMDB, so tests need no network and no API key.

``FakeTmdbClient`` implements the same two methods as the real transport
(``get`` / ``get_many``) and answers the endpoints the application uses from
a small hand-written catalogue.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from movie_picks.tmdb.api import PAGE_SIZE

GENRES = {1: "Science Fiction", 2: "Drama", 3: "Comedy", 4: "Animation"}
KEYWORDS = {
    10: "desert", 11: "prophecy", 12: "space opera", 13: "robot",
    14: "based on novel or book", 15: "wedding", 16: "talking animal",
}
COMPANIES = {300: "Sandworm Pictures", 301: "Toon Studio"}
PEOPLE = {100: "Dana Director", 101: "Other Director", 200: "Ava Actor", 201: "Ben Actor"}


@dataclass
class FakeMovie:
    id: int
    title: str
    year: int
    votes: int
    rating: float
    genres: Sequence[int] = ()
    keywords: Sequence[int] = ()
    directors: Sequence[int] = ()
    cast: Sequence[int] = ()
    collection: int | None = None
    companies: Sequence[int] = ()
    runtime: int = 120
    original_title: str | None = None
    original_language: str = "en"

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "original_title": self.original_title or self.title,
            "original_language": self.original_language,
            "release_date": f"{self.year}-06-01",
            "vote_count": self.votes,
            "vote_average": self.rating,
            "genre_ids": list(self.genres),
        }

    def details(self) -> dict[str, Any]:
        body = self.summary()
        del body["genre_ids"]
        body["genres"] = [{"id": g, "name": GENRES[g]} for g in self.genres]
        body["keywords"] = {"keywords": [{"id": k, "name": KEYWORDS[k]} for k in self.keywords]}
        body["credits"] = {
            "cast": [{"id": p, "name": PEOPLE[p], "order": i} for i, p in enumerate(self.cast)],
            "crew": [{"id": p, "name": PEOPLE[p], "job": "Director"} for p in self.directors],
        }
        body["production_companies"] = [
            {"id": c, "name": COMPANIES[c]} for c in self.companies
        ]
        body["belongs_to_collection"] = (
            {"id": self.collection, "name": f"Collection {self.collection}"}
            if self.collection else None
        )
        return body


@dataclass
class FakeTmdbClient:
    movies: Sequence[FakeMovie]
    calls: list[tuple[str, dict]] = field(default_factory=list)

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        params = dict(params or {})
        self.calls.append((path, params))
        if path == "/discover/movie":
            return self._discover(params)
        if path.startswith("/movie/"):
            movie_id = int(path.rsplit("/", 1)[1])
            return next(m for m in self.movies if m.id == movie_id).details()
        raise AssertionError(f"unexpected endpoint {path}")

    def get_many(self, requests_: Sequence[tuple[str, Mapping[str, Any]]]) -> list[Any]:
        return [self.get(path, params) for path, params in requests_]

    def _discover(self, params: Mapping[str, Any]) -> dict[str, Any]:
        def matches(movie: FakeMovie) -> bool:
            if "primary_release_year" in params and movie.year != params["primary_release_year"]:
                return False
            if movie.votes < params.get("vote_count.gte", 0):
                return False
            if movie.runtime < params.get("with_runtime.gte", 0):
                return False
            if "with_keywords" in params and params["with_keywords"] not in movie.keywords:
                return False
            if "with_crew" in params and params["with_crew"] not in movie.directors:
                return False
            if "with_cast" in params and params["with_cast"] not in movie.cast:
                return False
            if "with_companies" in params and params["with_companies"] not in movie.companies:
                return False
            if "with_genres" in params:
                wanted = {int(g) for g in str(params["with_genres"]).split(",")}
                if not wanted <= set(movie.genres):
                    return False
            return True

        assert params.get("sort_by") == "vote_count.desc", "the app always sorts by votes"
        found = sorted((m for m in self.movies if matches(m)), key=lambda m: (-m.votes, m.id))
        start = (params.get("page", 1) - 1) * PAGE_SIZE
        return {
            "results": [m.summary() for m in found[start:start + PAGE_SIZE]],
            "total_results": len(found),
        }
