"""After-the-fact check of the similarity measure against a known answer.

Run:  python -m eval.sequel_benchmark

"Similar" has no ground truth, with one exception: a movie's sequels and
prequels are similar to it by any reasonable definition. TMDB records them
as a "collection". This script takes popular franchise movies and asks: with
the franchise cap switched off, does our measure rank a franchise sibling
at the top?

It is a validation tool, not a training loop: the weights in ``Settings``
were chosen by reasoning and are only *checked* here, because tuning on
sequels would simply teach the measure to recognise sequels (same cast,
same director) rather than similar films in general. The ablation rows show
how much each feature type matters.

Not part of the application: nothing under movie_picks/ imports this.
"""

from __future__ import annotations

import dataclasses
from statistics import fmean

from movie_picks.bootstrap import build_application
from movie_picks.config import Settings
from movie_picks.similarity.recommender import Recommender
from movie_picks.similarity.service import gather_candidates

YEARS = (1999, 2004, 2008, 2012, 2016, 2019)
MOVIES_PER_YEAR = 20
TOP_K = 3


def weights(**overrides: float) -> dict[str, float]:
    return {**Settings().feature_weights, **overrides}


VARIANTS = {
    "default (as shipped)": weights(),
    "all types trusted equally": {name: 1.0 for name in weights()},
    "without keywords": weights(keywords=0),
    "without genres": weights(genres=0),
    "without director": weights(director=0),
    "without cast": weights(cast=0),
    "without companies": weights(companies=0),
    "keywords only": {**dict.fromkeys(weights(), 0.0), "keywords": 1.0},
    "genres only": {**dict.fromkeys(weights(), 0.0), "genres": 1.0},
}


def main() -> None:
    base = Settings()
    app = build_application(base)
    api = app.api

    # Popular movies that belong to a franchise, with their eligible siblings.
    popular = api.discover_many([
        ({"primary_release_year": year, "sort_by": "vote_count.desc",
          "with_runtime.gte": base.min_runtime_minutes}, 1)
        for year in YEARS
    ])
    ids = [m.id for result in popular for m in result.movies[:MOVIES_PER_YEAR]]
    profiles = api.profiles(ids)
    sources, siblings = [], {}
    for profile in profiles.values():
        if profile.collection_id is None:
            continue
        mates = {
            movie.id
            for movie in api.collection_movies(profile.collection_id)
            if movie.id != profile.id and movie.vote_count >= base.candidate_min_votes
        }
        if mates:
            sources.append(profile)
            siblings[profile.id] = mates

    print(f"{len(sources)} franchise movies from {YEARS}, top {TOP_K} checked\n")
    header = f"{'variant':28} {'in shortlist':>12} {'hit@' + str(TOP_K):>7} {'MRR':>6} {'mean rank':>10}"
    print(header)
    print("-" * len(header))
    for name, variant in VARIANTS.items():
        settings = dataclasses.replace(base, feature_weights=variant)
        gathered = gather_candidates(sources, api, settings)
        recommender = Recommender(gathered.scorer, TOP_K, max_per_collection=10**6)
        shortlisted, hits, reciprocal, ranks = [], [], [], []
        for source in sources:
            ranking = recommender.rank(source, gathered.candidates_for(source))
            positions = [
                position
                for position, (candidate, _) in enumerate(ranking, start=1)
                if candidate.id in siblings[source.id]
            ]
            shortlisted.append(bool(positions))
            first = positions[0] if positions else None
            hits.append(first is not None and first <= TOP_K)
            reciprocal.append(1 / first if first else 0.0)
            if first:
                ranks.append(first)
        print(f"{name:28} {fmean(shortlisted):>12.0%} {fmean(hits):>7.0%} "
              f"{fmean(reciprocal):>6.2f} {fmean(ranks) if ranks else float('nan'):>10.1f}")

    stats = app.client.stats
    print(f"\nAPI requests: {stats.network_requests} sent, {stats.cache_hits} from cache")
    app.close()


if __name__ == "__main__":
    main()
