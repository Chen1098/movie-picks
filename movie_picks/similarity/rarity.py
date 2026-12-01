"""How rare each attribute is, which decides how much sharing it counts.

Sharing the keyword "giant worm" (a handful of movies) says far more than
sharing the genre "Drama" (thousands). Inverse document frequency captures
exactly that:

    weight(feature) = log((N + 1) / (number of movies that have the feature + 1))

N is the number of "established" movies (those passing the candidate
filters), the same population recommendations are drawn from.
"""

from __future__ import annotations

import math
from typing import Mapping

from .features import FeatureKey


class FeatureRarity:
    def __init__(self, population_size: int, movie_counts: Mapping[FeatureKey, int]) -> None:
        self._population_size = max(population_size, 1)
        self._movie_counts = dict(movie_counts)

    def weight(self, feature: FeatureKey) -> float:
        # A feature we have no count for is treated as unique to one movie.
        count = min(self._movie_counts.get(feature, 1), self._population_size)
        # +1 smoothing keeps the weight finite and never negative.
        return math.log((self._population_size + 1) / (count + 1))
