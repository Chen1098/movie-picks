"""The kinds of attributes two movies can share.

Each feature type says where the attribute lives on a profile and which
/discover/movie filter finds other movies that have it.

To add a type (say, original language): expose it on ``MovieProfile``,
add one line here and give it a weight in ``Settings.feature_weights``.
Candidate search, scoring, the CSV columns and the written explanation all
iterate over this list, so nothing else changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

from ..models import MovieProfile

# A single attribute, e.g. ("keywords", 6074) for the keyword "spice".
FeatureKey = tuple[str, int]


@dataclass(frozen=True)
class FeatureType:
    name: str
    extract: Callable[[MovieProfile], Mapping[int, str]]  # id -> display name
    discover_filter: str


FEATURE_TYPES: tuple[FeatureType, ...] = (
    FeatureType("keywords", lambda profile: profile.keywords, "with_keywords"),
    FeatureType("genres", lambda profile: profile.genres, "with_genres"),
    FeatureType("director", lambda profile: profile.directors, "with_crew"),
    FeatureType("cast", lambda profile: profile.cast, "with_cast"),
    FeatureType("companies", lambda profile: profile.companies, "with_companies"),
)
