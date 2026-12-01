"""Ties the similarity stages together: recall -> shortlist -> profile -> pick."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Sequence

from ..config import Settings
from ..models import MovieProfile
from ..tmdb.api import TmdbApi
from .features import FEATURE_TYPES
from .rarity import FeatureRarity
from .recall import CandidateFinder, shortlist
from .recommender import Recommendation, Recommender
from .scoring import SimilarityScorer


@dataclass(frozen=True)
class GatheredCandidates:
    """Everything needed to rank candidates for a set of source movies."""

    scorer: SimilarityScorer
    shortlists: dict[int, list[int]]        # source id -> shortlisted candidate ids
    profiles: dict[int, MovieProfile]       # candidate id -> full profile

    def candidates_for(self, source: MovieProfile) -> list[MovieProfile]:
        return [self.profiles[movie_id] for movie_id in self.shortlists[source.id]]


def gather_candidates(
    sources: Sequence[MovieProfile], api: TmdbApi, settings: Settings
) -> GatheredCandidates:
    """Stage 1 (search + shortlist) and the profile fetch, for all sources at once.

    Work is batched across sources, so the network activity here is two
    concurrent bursts (searches, then profiles) instead of ten sequential
    rounds.
    """
    outcome = CandidateFinder(api, settings).recall(sources)
    rarity = FeatureRarity(outcome.population_size, outcome.movie_counts)
    scorer = SimilarityScorer(FEATURE_TYPES, settings.feature_weights, rarity)
    shortlists = {
        source.id: shortlist(
            source, outcome.candidates[source.id], scorer, settings.shortlist_size
        )
        for source in sources
    }
    # A candidate shortlisted for several sources is fetched only once.
    profiles = api.profiles(mid for ids in shortlists.values() for mid in ids)
    return GatheredCandidates(scorer, shortlists, profiles)


def find_similar(
    sources: Sequence[MovieProfile],
    api: TmdbApi,
    settings: Settings,
    excluded_ids: Collection[int] = (),
) -> tuple[list[Recommendation], list[str]]:
    """Return recommendations for each source (in order) and the feature names."""
    gathered = gather_candidates(sources, api, settings)
    recommender = Recommender(
        gathered.scorer,
        settings.similar_per_movie,
        settings.max_per_collection,
        settings.confidence_levels,
    )
    recommendations: list[Recommendation] = []
    taken = set(excluded_ids)
    for source in sources:
        picks = recommender.recommend(source, gathered.candidates_for(source), taken)
        if settings.unique_across_sources:
            taken.update(pick.movie.id for pick in picks)
        recommendations.extend(picks)
    return recommendations, gathered.scorer.feature_names
