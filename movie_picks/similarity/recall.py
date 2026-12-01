"""Stage 1 of similarity: find plausible candidates without scanning TMDB.

Reading one movie's keywords costs one request, so comparing against the
whole catalogue is out of the question. Instead TMDB's search does the first
cut on its servers: for every attribute of the source movie we ask
/discover/movie for other movies that have it.

Each search also reports how many movies match in total. That count is the
attribute's document frequency, so the rarity weights come for free.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from ..config import Settings
from ..models import Movie, MovieProfile
from ..tmdb.api import TmdbApi
from .features import FEATURE_TYPES, FeatureKey, FeatureType
from .scoring import SimilarityScorer


@dataclass(frozen=True)
class RecallQuery:
    filters: Mapping[str, Any]
    feature: FeatureKey | None = None  # the attribute searched for, if a single one
    pages: int = 1


@dataclass
class Candidate:
    movie: Movie
    # Source attributes this movie is known to share: {type name: ids}.
    known_shared: dict[str, set[int]] = field(default_factory=dict)


@dataclass
class RecallOutcome:
    candidates: dict[int, dict[int, Candidate]]   # source id -> candidate id -> candidate
    movie_counts: dict[FeatureKey, int]           # attribute -> movies that have it
    population_size: int                          # movies passing the candidate filters


def candidate_filters(settings: Settings) -> dict[str, Any]:
    """What qualifies a movie as a recommendation at all."""
    return {
        "vote_count.gte": settings.candidate_min_votes,
        "with_runtime.gte": settings.min_runtime_minutes,
        "sort_by": "vote_count.desc",
    }


def build_queries(
    source: MovieProfile, feature_types: Sequence[FeatureType], settings: Settings
) -> list[RecallQuery]:
    # One search per attribute rather than one OR-search per type: results are
    # sorted by popularity, so a combined search would be flooded by the most
    # common attribute and the rare, telling ones would never surface.
    queries = [
        RecallQuery({feature_type.discover_filter: item_id}, (feature_type.name, item_id))
        for feature_type in feature_types
        for item_id in feature_type.extract(source)
    ]
    # Safety net for movies with few keywords: movies with the same genre mix.
    if source.genres:
        all_genres = ",".join(str(genre_id) for genre_id in sorted(source.genres))  # comma = AND
        queries.append(RecallQuery({"with_genres": all_genres}, None, settings.genre_recall_pages))
    return queries


class CandidateFinder:
    def __init__(
        self,
        api: TmdbApi,
        settings: Settings,
        feature_types: Sequence[FeatureType] = FEATURE_TYPES,
    ) -> None:
        self._api = api
        self._settings = settings
        self._feature_types = feature_types

    def recall(self, sources: Sequence[MovieProfile]) -> RecallOutcome:
        """Run every search for every source movie in one concurrent batch."""
        common = candidate_filters(self._settings)
        plan = [
            (source, query)
            for source in sources
            for query in build_queries(source, self._feature_types, self._settings)
        ]
        # The first query has no attribute filter: it measures the population.
        searches = [(common, 1)] + [({**common, **q.filters}, q.pages) for _, q in plan]
        population, *results = self._api.discover_many(searches)

        outcome = RecallOutcome({s.id: {} for s in sources}, {}, population.total_results)
        for (source, query), result in zip(plan, results):
            if query.feature is not None:
                outcome.movie_counts[query.feature] = result.total_results
            found = outcome.candidates[source.id]
            for movie in result.movies:
                if movie.id == source.id:
                    continue
                candidate = found.setdefault(movie.id, Candidate(movie))
                if query.feature is not None:
                    type_name, item_id = query.feature
                    candidate.known_shared.setdefault(type_name, set()).add(item_id)
        return outcome


def shortlist(
    source: MovieProfile,
    candidates: Mapping[int, Candidate],
    scorer: SimilarityScorer,
    size: int,
) -> list[int]:
    """Keep the ``size`` most promising candidate ids, before any detail request.

    Uses the real scoring formula on what recall already revealed: the
    searches a candidate appeared in, plus the genre ids every search result
    carries. That is an estimate of the candidate's true score (the searches
    match any cast or crew role, the final score only leads and directors),
    so only the candidates that can plausibly win cost a detail request.
    """
    def estimate(candidate: Candidate) -> float:
        known = {**candidate.known_shared, "genres": set(candidate.movie.genre_ids)}
        return scorer.score(source, known).score

    ranked = sorted(
        candidates.values(),
        key=lambda c: (-estimate(c), -c.movie.vote_count, c.movie.id),
    )
    return [candidate.movie.id for candidate in ranked[:size]]
