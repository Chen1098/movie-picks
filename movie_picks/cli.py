"""Command line entry point: parses arguments and wires the pieces together."""

from __future__ import annotations

import argparse
import dataclasses
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Sequence

from .bootstrap import build_application
from .config import Settings
from .output import write_manifest, write_similar_movies_csv, write_top_movies_csv
from .pipeline import run
from .ranking import BayesianRating
from .titles import ArticleStripper, build_sort_orders
from .tmdb.client import TmdbError

FIRST_FILM_YEAR = 1888


def _year(text: str) -> int:
    try:
        year = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a year") from None
    if not FIRST_FILM_YEAR <= year <= date.today().year:
        raise argparse.ArgumentTypeError(
            f"year must be between {FIRST_FILM_YEAR} and {date.today().year}"
        )
    return year


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def build_parser() -> argparse.ArgumentParser:
    defaults = Settings()
    parser = argparse.ArgumentParser(
        prog="python -m movie_picks",
        description="Top movies of a year and similar movies for each, from TMDB, as CSV.",
    )
    parser.add_argument("year", type=_year, help="release year, e.g. 2021")
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--top-n", type=_positive_int, default=defaults.top_n)
    parser.add_argument("--similar-per-movie", type=_positive_int, default=defaults.similar_per_movie)
    parser.add_argument(
        "--max-per-franchise", type=_positive_int, default=defaults.max_per_collection,
        help="cap on similar movies from one franchise per source movie",
    )
    parser.add_argument("--no-cache", action="store_true", help="do not read or write the cache")
    parser.add_argument("--refresh", action="store_true", help="clear the cache before running")
    return parser


def make_console_safe() -> None:
    """Never let a movie title crash the console summary.

    A redirected or legacy console stream may use an encoding (cp1252, ASCII)
    that lacks a character in a title. Such characters are printed as '?'
    instead of raising. The CSV files are always written as UTF-8.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    make_console_safe()
    args = build_parser().parse_args(argv)
    settings = Settings(
        top_n=args.top_n,
        similar_per_movie=args.similar_per_movie,
        max_per_collection=args.max_per_franchise,
    )

    app = build_application(
        settings, use_cache=not args.no_cache, clear_cache=args.refresh
    )
    client = app.client
    strategy = BayesianRating(settings.prior_quantile, settings.min_prior_votes)

    try:
        result = run(args.year, app.api, strategy, settings)
    except TmdbError as error:
        print(f"error: {error}")
        return 1
    finally:
        app.close()

    stripper = ArticleStripper.from_file(settings.articles_file)
    sort_orders = build_sort_orders(stripper, settings.base_language)
    top_path = args.output_dir / f"top_movies_{args.year}.csv"
    similar_path = args.output_dir / f"similar_movies_{args.year}.csv"
    manifest_path = args.output_dir / f"run_manifest_{args.year}.json"

    write_top_movies_csv(top_path, result.top_movies, sort_orders)
    write_similar_movies_csv(
        similar_path, result.top_movies, result.recommendations, result.feature_names
    )
    write_manifest(manifest_path, {
        "year": args.year,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "outputs": [top_path.name, similar_path.name],
        "best_ranking": result.ranking_info,
        "sort_orders": {order.name: order.description for order in sort_orders},
        # Paths are recorded by file name only, so the manifest is portable.
        "settings": {
            name: value.name if isinstance(value, Path) else value
            for name, value in dataclasses.asdict(settings).items()
        },
        "api_usage": dataclasses.asdict(client.stats),
        "timings": result.timings,
    })

    if len(result.top_movies) < settings.top_n:
        print(f"warning: only {len(result.top_movies)} movies found for {args.year}")
    print(f"Top {len(result.top_movies)} movies of {args.year}:")
    for entry in result.top_movies:
        movie = entry.movie
        print(f"  {entry.rank:>2}. {movie.title}  "
              f"(score {entry.score:.2f}, rating {movie.vote_average:.1f}, "
              f"{movie.vote_count:,} votes)")
    print(f"Similar movies found: {len(result.recommendations)}")
    print(f"API requests: {client.stats.network_requests} sent, "
          f"{client.stats.cache_hits} served from cache, "
          f"{client.stats.retries} retried, in {result.timings['total_seconds']}s")
    print(f"Wrote {top_path}, {similar_path}, {manifest_path}")
    return 0
