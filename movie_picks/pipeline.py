"""The application's use case, end to end, free of I/O details.

    year -> pool of that year's movies -> top N "best"
         -> similar movies for each of them

It depends only on abstractions (``TmdbApi``, ``RankingStrategy``), so the
same function runs against the live API, a cache, or the in-memory fake the
tests use.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any

from .config import Settings
from .ranking import (
    RankedMovie,
    RankingStrategy,
    best_possible_outsider_score,
    eligible_movies,
)
from .similarity.recommender import Recommendation
from .similarity.service import find_similar
from .tmdb.api import PAGE_SIZE, TmdbApi


@dataclass(frozen=True)
class RunResult:
    year: int
    top_movies: tuple[RankedMovie, ...]
    recommendations: tuple[Recommendation, ...]
    feature_names: tuple[str, ...]
    ranking_info: dict[str, Any]     # how the "best" list was derived
    timings: dict[str, float]        # seconds per stage


def find_best(
    year: int, api: TmdbApi, strategy: RankingStrategy, settings: Settings
) -> tuple[tuple[RankedMovie, ...], dict[str, Any]]:
    """Rank the year's most-voted movies and keep the top N."""
    pages = math.ceil(settings.pool_size / PAGE_SIZE)
    found = api.discover(
        {
            "primary_release_year": year,
            "with_runtime.gte": settings.min_runtime_minutes,
            "sort_by": "vote_count.desc",
        },
        pages,
    )
    pool = found.movies[: settings.pool_size]
    eligible = eligible_movies(pool, settings.min_votes, settings.top_n)
    result = strategy.rank(eligible)
    top = result.ranked[: settings.top_n]

    info: dict[str, Any] = {
        "strategy": strategy.name,
        "movies_released_that_year": found.total_results,
        "pool_size": len(pool),
        "eligible_movies": len(eligible),
        "min_votes": settings.min_votes,
        **result.parameters,
    }
    # Could a movie outside the pool have outscored our last pick? Check it,
    # using the C and m this pool produced. (Only a question when the pool was
    # cut off while still above min_votes.) This does not say a larger pool
    # gives the same list: C and m are computed from the pool, so pool_size
    # is part of the definition of "best", not only a performance limit.
    fewest_votes = min((movie.vote_count for movie in pool), default=0)
    truncated = found.total_results > len(pool) and fewest_votes >= settings.min_votes
    if truncated and top and "prior_votes_m" in result.parameters:
        bound = best_possible_outsider_score(
            fewest_votes,
            result.parameters["mean_rating_C"],
            result.parameters["prior_votes_m"],
        )
        info["best_possible_outsider_score"] = round(bound, 4)
        info["lowest_selected_score"] = round(top[-1].score, 4)
        info["no_outsider_can_outscore_the_list"] = bound < top[-1].score
    return top, info


def run(year: int, api: TmdbApi, strategy: RankingStrategy, settings: Settings) -> RunResult:
    started = time.perf_counter()
    top, ranking_info = find_best(year, api, strategy, settings)
    ranked_at = time.perf_counter()

    top_ids = [entry.movie.id for entry in top]
    source_profiles = api.profiles(top_ids)
    recommendations, feature_names = find_similar(
        [source_profiles[movie_id] for movie_id in top_ids],
        api,
        settings,
        excluded_ids=top_ids,  # a "best" movie is never recommended as "similar"
    )
    finished = time.perf_counter()

    return RunResult(
        year=year,
        top_movies=top,
        recommendations=tuple(recommendations),
        feature_names=tuple(feature_names),
        ranking_info=ranking_info,
        timings={
            "best_movies_seconds": round(ranked_at - started, 2),
            "similar_movies_seconds": round(finished - ranked_at, 2),
            "total_seconds": round(finished - started, 2),
        },
    )
