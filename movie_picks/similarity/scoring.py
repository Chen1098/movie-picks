"""The similarity measure itself.

Think of a movie's attributes (each keyword, genre, director, lead actor, company) as
its fingerprint. Every attribute has a weight:

    weight = rarity of the attribute  x  trust in that type of attribute

and the similarity of a candidate to a source movie is the share of the
source's fingerprint that the candidate also has:

    similarity = weight of the source's attributes found on the candidate
                 ----------------------------------------------------------
                 weight of all of the source's attributes

The result is between 0 and 1 and splits exactly into one contribution per
feature type, which is what the output file reports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Mapping, Sequence

from ..models import MovieProfile
from .features import FeatureType
from .rarity import FeatureRarity


@dataclass(frozen=True)
class Similarity:
    score: float                             # 0 = nothing shared, 1 = everything
    contributions: Mapping[str, float]       # per feature type; sums to ``score``
    shared: Mapping[str, tuple[str, ...]]    # shared attribute names, rarest first


class SimilarityScorer:
    def __init__(
        self,
        feature_types: Sequence[FeatureType],
        type_weights: Mapping[str, float],
        rarity: FeatureRarity,
    ) -> None:
        missing = [t.name for t in feature_types if t.name not in type_weights]
        if missing:
            raise ValueError(f"No weight configured for feature type(s): {missing}")
        self._feature_types = tuple(feature_types)
        self._type_weights = dict(type_weights)
        self._rarity = rarity

    @property
    def feature_names(self) -> list[str]:
        return [feature_type.name for feature_type in self._feature_types]

    def score(
        self, source: MovieProfile, candidate_features: Mapping[str, Collection[int]]
    ) -> Similarity:
        """Compare ``source`` with a candidate given as {type name: feature ids}.

        Taking plain ids (not a profile) lets the same formula serve two
        callers: the final scoring, which knows a candidate's full profile,
        and the shortlisting step, which only knows part of it.
        """
        shared_weight: dict[str, float] = {}
        shared_names: dict[str, tuple[str, ...]] = {}
        total_weight = 0.0
        for feature_type in self._feature_types:
            name = feature_type.name
            source_items = feature_type.extract(source)
            weights = {
                item_id: self._type_weights[name] * self._rarity.weight((name, item_id))
                for item_id in source_items
            }
            total_weight += sum(weights.values())
            shared_ids = source_items.keys() & set(candidate_features.get(name, ()))
            shared_weight[name] = sum(weights[item_id] for item_id in shared_ids)
            # Rarest first; the name as tie-break keeps the output stable.
            ordered = sorted(shared_ids, key=lambda i: (-weights[i], source_items[i]))
            shared_names[name] = tuple(source_items[i] for i in ordered)

        if total_weight == 0:
            return Similarity(0.0, {name: 0.0 for name in shared_weight}, shared_names)
        contributions = {name: w / total_weight for name, w in shared_weight.items()}
        return Similarity(sum(contributions.values()), contributions, shared_names)

    def score_profiles(self, source: MovieProfile, candidate: MovieProfile) -> Similarity:
        return self.score(
            source, {t.name: t.extract(candidate).keys() for t in self._feature_types}
        )
