"""Plain data objects shared by every layer.

The rest of the code never touches raw TMDB JSON: the two ``from_api``
constructors below are the only place that knows the wire format.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Mapping


@dataclass(frozen=True)
class Movie:
    """The fields TMDB returns for a movie in any list or detail response."""

    id: int
    title: str
    original_title: str
    original_language: str
    release_date: str
    vote_count: int
    vote_average: float
    genre_ids: tuple[int, ...] = ()

    @property
    def release_year(self) -> str:
        return self.release_date[:4]

    @classmethod
    def from_api(cls, data: Mapping[str, Any]) -> "Movie":
        # List responses carry "genre_ids"; detail responses carry "genres".
        genre_ids = data.get("genre_ids")
        if genre_ids is None:
            genre_ids = [genre["id"] for genre in data.get("genres", [])]
        title = data.get("title") or data.get("original_title") or ""
        return cls(
            id=int(data["id"]),
            title=title,
            original_title=data.get("original_title") or title,
            original_language=(data.get("original_language") or "").lower(),
            release_date=data.get("release_date") or "",
            vote_count=int(data.get("vote_count") or 0),
            vote_average=float(data.get("vote_average") or 0.0),
            genre_ids=tuple(genre_ids),
        )


@dataclass(frozen=True)
class MovieProfile:
    """A movie plus the attributes the similarity measure compares.

    Each attribute maps a TMDB id to its display name, so comparisons use
    ids (exact) and the output can still show human-readable evidence.
    """

    movie: Movie
    genres: Mapping[int, str]
    keywords: Mapping[int, str]
    directors: Mapping[int, str]
    cast: Mapping[int, str]
    collection_id: int | None = None
    collection_name: str | None = None
    companies: Mapping[int, str] = field(default_factory=dict)  # production companies

    @property
    def id(self) -> int:
        return self.movie.id

    @classmethod
    def from_api(
        cls,
        data: Mapping[str, Any],
        cast_size: int,
        ignored_keywords: Collection[str] = (),
    ) -> "MovieProfile":
        """Build a profile from /movie/{id}?append_to_response=keywords,credits.

        ``ignored_keywords`` holds lower-case keyword names to leave out
        (see data/ignored_keywords.json).
        """
        credits = data.get("credits") or {}
        billed = sorted(credits.get("cast", []), key=lambda c: c.get("order", 10**6))
        collection = data.get("belongs_to_collection") or {}
        return cls(
            movie=Movie.from_api(data),
            genres={g["id"]: g["name"] for g in data.get("genres", [])},
            keywords={
                k["id"]: k["name"]
                for k in (data.get("keywords") or {}).get("keywords", [])
                if k["name"].lower() not in ignored_keywords
            },
            directors={
                c["id"]: c["name"]
                for c in credits.get("crew", [])
                if c.get("job") == "Director"
            },
            cast={c["id"]: c["name"] for c in billed[:cast_size]},
            collection_id=collection.get("id"),
            collection_name=collection.get("name"),
            companies={c["id"]: c["name"] for c in data.get("production_companies", [])},
        )
