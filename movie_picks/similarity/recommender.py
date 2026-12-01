"""Stage 2 of similarity: rank fully profiled candidates and pick the winners."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Collection, Iterable, Sequence

from ..models import MovieProfile
from .scoring import Similarity, SimilarityScorer

_NAMES_IN_EXPLANATION = 3


@dataclass(frozen=True)
class Recommendation:
    source: MovieProfile
    rank: int                # 1 = most similar to the source
    movie: MovieProfile
    similarity: Similarity
    confidence: str = ""     # how much evidence backs the pick, e.g. "low"

    @property
    def same_collection(self) -> bool:
        return (
            self.source.collection_id is not None
            and self.source.collection_id == self.movie.collection_id
        )

    def explanation(self) -> str:
        """One human-readable line saying why this movie was picked."""
        parts = []
        if self.same_collection:
            parts.append(f"same franchise ({self.source.collection_name})")
        contributions = self.similarity.contributions
        # Strongest reason first.
        for name in sorted(contributions, key=lambda n: -contributions[n]):
            shared = self.similarity.shared[name]
            if shared:
                parts.append(f"{name}: {', '.join(shared[:_NAMES_IN_EXPLANATION])}")
        return "; ".join(parts)


class Recommender:
    def __init__(
        self,
        scorer: SimilarityScorer,
        per_movie: int,
        max_per_collection: int,
        confidence_levels: Sequence[tuple[str, float]] = (),
    ) -> None:
        self._scorer = scorer
        self._per_movie = per_movie
        self._max_per_collection = max_per_collection
        self._confidence_levels = tuple(confidence_levels)

    def rank(
        self, source: MovieProfile, candidates: Iterable[MovieProfile]
    ) -> list[tuple[MovieProfile, Similarity]]:
        """Score every candidate against ``source``; best first, no filtering."""
        scored = [
            (candidate, self._scorer.score_profiles(source, candidate))
            for candidate in candidates
            if candidate.id != source.id
        ]
        # Ties are broken deterministically so two runs always agree.
        scored.sort(key=lambda row: (-row[1].score, -row[0].movie.vote_count, row[0].id))
        return scored

    def recommend(
        self,
        source: MovieProfile,
        candidates: Iterable[MovieProfile],
        excluded_ids: Collection[int] = (),
    ) -> list[Recommendation]:
        """Pick the top ``per_movie`` candidates, keeping the list varied.

        Walking down the ranking greedily, a candidate is skipped when its
        franchise already holds ``max_per_collection`` slots. Without this,
        the three most similar movies to a franchise film are simply its
        sequels: correct, but not informative.
        """
        picked: list[Recommendation] = []
        per_collection: Counter[int] = Counter()
        for candidate, similarity in self.rank(source, candidates):
            if len(picked) == self._per_movie:
                break
            if candidate.id in excluded_ids:
                continue
            collection = candidate.collection_id
            if collection is not None:
                if per_collection[collection] >= self._max_per_collection:
                    continue
                per_collection[collection] += 1
            picked.append(Recommendation(
                source, len(picked) + 1, candidate, similarity,
                self._confidence(similarity.score),
            ))
        return picked

    def _confidence(self, score: float) -> str:
        for label, minimum in self._confidence_levels:
            if score >= minimum:
                return label
        return "low"
