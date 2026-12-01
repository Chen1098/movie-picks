"""Compares this program's picks with TMDB's own lists, after the fact.

Run:  python -m eval.tmdb_agreement

The application never calls /movie/{id}/recommendations or /movie/{id}/similar
(the brief rules them out, and a test asserts it). This script calls them only
to grade the finished result against an independent reference:

* /recommendations reflects what TMDB users do, so it is the reference.
* /similar is TMDB's own content-based list, graded against the same
  reference for scale.
* A popularity baseline, the most-voted movies with the same genres, shows
  what the reference gives away for free: it rewards well-known movies, so a
  method has to beat this to show it found anything.

The second table repeats the measurement with other settings. It is a
robustness check, not a tuning loop: 40 source movies are too few to choose
five weights from, and the reference rewards popularity, not similarity.

Not part of the application: nothing under movie_picks/ imports this.
"""

from __future__ import annotations

import dataclasses

from movie_picks.bootstrap import Application, build_application
from movie_picks.config import Settings
from movie_picks.pipeline import run
from movie_picks.ranking import BayesianRating
from movie_picks.similarity.recall import candidate_filters

YEARS = (2019, 2021, 2023, 2024)
REFERENCE_PAGES = 2   # TMDB's top 40 recommendations
SIMILAR_PAGES = 5     # enough of /similar to still have 3 after the vote floor
TOP_K = 3


def variants(base: Settings) -> dict[str, Settings]:
    weights = dict(base.feature_weights)
    result = {
        "as shipped": base,
        "all kinds weighted equally": dataclasses.replace(
            base, feature_weights=dict.fromkeys(weights, 1.0)
        ),
        "franchise rule off": dataclasses.replace(base, max_per_collection=10**6),
    }
    for name in weights:
        result[f"without {name}"] = dataclasses.replace(
            base, feature_weights={**weights, name: 0.0}
        )
    return result


class Grader:
    def __init__(self, app: Application, settings: Settings) -> None:
        self._app = app
        self._settings = settings
        self._strategy = BayesianRating(settings.prior_quantile, settings.min_prior_votes)
        self._reference: dict[int, set[int]] = {}

    def tmdb_list(self, movie_id: int, endpoint: str, pages: int) -> list[dict]:
        responses = self._app.client.get_many([
            (f"/movie/{movie_id}/{endpoint}", {"language": self._settings.language, "page": page})
            for page in range(1, pages + 1)
        ])
        return [movie for response in responses for movie in response.get("results", [])]

    def reference(self, movie_id: int) -> set[int]:
        if movie_id not in self._reference:
            listed = self.tmdb_list(movie_id, "recommendations", REFERENCE_PAGES)
            self._reference[movie_id] = {movie["id"] for movie in listed}
        return self._reference[movie_id]

    def program(self, settings: Settings) -> tuple[int, int, int]:
        """(picks in the reference, picks, source movies with at least one)."""
        hits = total = 0
        sources_with_hit: set[int] = set()
        for year in YEARS:
            for rec in run(year, self._app.api, self._strategy, settings).recommendations:
                total += 1
                if rec.movie.id in self.reference(rec.source.id):
                    hits += 1
                    sources_with_hit.add(rec.source.id)
        return hits, total, len(sources_with_hit)

    def tmdb_similar(self, min_votes: int) -> tuple[int, int]:
        """Grade the top of TMDB's /similar list the same way."""
        hits = total = 0
        for year in YEARS:
            top = run(year, self._app.api, self._strategy, self._settings).top_movies
            top_ids = {entry.movie.id for entry in top}
            for entry in top:
                listed = [
                    movie["id"]
                    for movie in self.tmdb_list(entry.movie.id, "similar", SIMILAR_PAGES)
                    if movie.get("vote_count", 0) >= min_votes and movie["id"] not in top_ids
                ][:TOP_K]
                total += len(listed)
                hits += sum(movie_id in self.reference(entry.movie.id) for movie_id in listed)
        return hits, total

    def popularity_baseline(self) -> tuple[int, int]:
        """Grade the most-voted movies that have all of the source's genres."""
        api, settings = self._app.api, self._settings
        hits = total = 0
        for year in YEARS:
            top = run(year, api, self._strategy, settings).top_movies
            top_ids = [entry.movie.id for entry in top]
            profiles = api.profiles(top_ids)
            searches = [
                ({**candidate_filters(settings),
                  "with_genres": ",".join(str(g) for g in sorted(profiles[i].genres))}, 2)
                for i in top_ids
            ]
            for movie_id, found in zip(top_ids, api.discover_many(searches)):
                picks = [m.id for m in found.movies if m.id not in top_ids][:TOP_K]
                total += len(picks)
                hits += sum(pick in self.reference(movie_id) for pick in picks)
        return hits, total


def share(hits: int, total: int) -> str:
    return f"{hits}/{total} ({hits / total:.0%})" if total else "n/a"


def main() -> None:
    base = Settings()
    app = build_application(base)
    grader = Grader(app, base)

    print(f"Top {base.top_n} movies of {YEARS}; "
          f"reference = TMDB's top {REFERENCE_PAGES * 20} recommendations\n")
    print(f"{'top ' + str(TOP_K) + ' picks from':42} in the reference")
    print("-" * 60)
    hits, total, _ = grader.program(base)
    print(f"{'this program':42} {share(hits, total)}")
    print(f"{'most-voted movies with the same genres':42} {share(*grader.popularity_baseline())}")
    print(f"{'TMDB /similar':42} {share(*grader.tmdb_similar(min_votes=0))}")
    floor = base.candidate_min_votes
    print(f"{f'TMDB /similar, {floor}+ votes only':42} {share(*grader.tmdb_similar(floor))}")

    print(f"\n{'setting':30} {'in the reference':>18} {'sources with a hit':>20}")
    print("-" * 70)
    for name, settings in variants(base).items():
        hits, total, sources = grader.program(settings)
        print(f"{name:30} {share(hits, total):>18} {sources:>20}")
    app.close()


if __name__ == "__main__":
    main()
