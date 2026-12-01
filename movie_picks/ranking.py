"""What "best" means.

A ranking strategy turns a pool of movies into an ordered list with a score.
``BayesianRating`` is the default; a new definition of "best" is a new class
with the same ``rank`` method, and nothing else has to change.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import fmean, quantiles
from typing import Any, Mapping, Protocol, Sequence

from .models import Movie


@dataclass(frozen=True)
class RankedMovie:
    movie: Movie
    score: float
    rank: int  # 1 = best


@dataclass(frozen=True)
class RankingResult:
    ranked: tuple[RankedMovie, ...]
    # Parameters the strategy derived from the data, recorded for the audit trail.
    parameters: Mapping[str, Any] = field(default_factory=dict)


class RankingStrategy(Protocol):
    name: str

    def rank(self, pool: Sequence[Movie]) -> RankingResult: ...


def eligible_movies(pool: Sequence[Movie], min_votes: int, at_least: int) -> list[Movie]:
    """Movies with enough votes for their rating to mean something.

    If a (very old) year has fewer than ``at_least`` such movies, fall back to
    its ``at_least`` most-voted movies: better the ten most-watched films of
    1920 than a film rated 10.0 by two people.
    """
    eligible = [movie for movie in pool if movie.vote_count >= min_votes]
    if len(eligible) >= at_least:
        return eligible
    return sorted(pool, key=lambda m: (-m.vote_count, m.title, m.id))[:at_least]


def _ordered(scored: list[tuple[float, Movie]]) -> tuple[RankedMovie, ...]:
    # Ties are broken deterministically so two runs always agree.
    scored.sort(key=lambda pair: (-pair[0], -pair[1].vote_count, pair[1].title, pair[1].id))
    return tuple(
        RankedMovie(movie, score, rank) for rank, (score, movie) in enumerate(scored, start=1)
    )


class BayesianRating:
    """Rating shrunk toward the average when a movie has few votes.

        score = v / (v + m) * R  +  m / (v + m) * C

    R = the movie's average rating      v = its number of votes
    C = the mean rating of the pool     m = the prior weight, in votes

    A movie with 8 votes of 10.0 scores close to C; a movie with 20,000 votes
    scores close to its own rating. ``m`` is a quantile of the pool's vote
    counts, so it adapts to the year: a 1994 film is compared with what
    counts as "many votes" for 1994, not for 2024. It never drops below
    ``min_prior_votes``, because an average of a few dozen votes is not
    reliable in any year.
    """

    name = "bayesian_rating"

    def __init__(self, prior_quantile: float = 0.75, min_prior_votes: float = 0.0) -> None:
        if not 0 < prior_quantile < 1:
            raise ValueError("prior_quantile must be between 0 and 1")
        self._prior_quantile = prior_quantile
        self._min_prior_votes = min_prior_votes

    def rank(self, pool: Sequence[Movie]) -> RankingResult:
        if not pool:
            return RankingResult(())
        mean_rating = fmean(movie.vote_average for movie in pool)
        prior_votes = self._prior_votes([movie.vote_count for movie in pool])
        scored = [(self.score(m.vote_average, m.vote_count, mean_rating, prior_votes), m) for m in pool]
        return RankingResult(
            _ordered(scored),
            {
                "mean_rating_C": round(mean_rating, 4),
                "prior_votes_m": round(prior_votes, 1),
                "prior_quantile": self._prior_quantile,
                "min_prior_votes": self._min_prior_votes,
            },
        )

    @staticmethod
    def score(rating: float, votes: float, mean_rating: float, prior_votes: float) -> float:
        if votes + prior_votes == 0:
            return mean_rating
        return (votes * rating + prior_votes * mean_rating) / (votes + prior_votes)

    def _prior_votes(self, vote_counts: list[int]) -> float:
        if len(vote_counts) < 2:
            typical = float(vote_counts[0])
        else:
            percentiles = quantiles(vote_counts, n=100, method="inclusive")
            typical = percentiles[round(self._prior_quantile * 100) - 1]
        return max(typical, self._min_prior_votes)


class RawAverage:
    """Naive baseline: sort by average rating alone. Kept for comparison."""

    name = "raw_average"

    def rank(self, pool: Sequence[Movie]) -> RankingResult:
        return RankingResult(_ordered([(movie.vote_average, movie) for movie in pool]))


def best_possible_outsider_score(
    lowest_votes_in_pool: int, mean_rating: float, prior_votes: float
) -> float:
    """Upper bound on the score of any movie that was left out of the pool.

    The pool holds the most-voted movies of the year, so an outsider has at
    most ``lowest_votes_in_pool`` votes and at most a perfect 10 rating. If
    even that hypothetical movie scores below our last pick, no movie was
    left out that would have made the list under the same C and m.

    C and m themselves come from the pool, so this is not a claim about what
    a different pool size would produce.
    """
    return BayesianRating.score(10.0, lowest_votes_in_pool, mean_rating, prior_votes)
