"""Shows why "best" cannot simply mean "highest average rating".

Run:  python -m eval.best_comparison 2021

Prints, side by side, the year's top movies by raw TMDB rating and by the
application's definition. Not part of the application.
"""

from __future__ import annotations

import sys

from movie_picks.bootstrap import build_application
from movie_picks.config import Settings
from movie_picks.pipeline import find_best
from movie_picks.ranking import BayesianRating


def main() -> None:
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2021
    settings = Settings()
    app = build_application(settings)

    naive = app.api.discover(
        {"primary_release_year": year, "sort_by": "vote_average.desc"}
    ).movies[: settings.top_n]
    strategy = BayesianRating(settings.prior_quantile, settings.min_prior_votes)
    ours, _ = find_best(year, app.api, strategy, settings)

    print(f"| # | Highest raw rating ({year}) | rating | votes "
          f"| This application | rating | votes |")
    print("|---|---|---|---|---|---|---|")
    for position, (plain, entry) in enumerate(zip(naive, ours), start=1):
        movie = entry.movie
        print(f"| {position} | {plain.title} | {plain.vote_average:.1f} | {plain.vote_count:,} "
              f"| {movie.title} | {movie.vote_average:.1f} | {movie.vote_count:,} |")
    app.close()


if __name__ == "__main__":
    main()
