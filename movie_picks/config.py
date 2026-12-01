"""Every tunable of the application lives here, in one immutable object.

Nothing else in the package hard-codes a threshold or a weight, so changing
behaviour means editing (or overriding) a field of ``Settings``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_ARTICLES_FILE = PACKAGE_DIR / "data" / "articles.json"
DEFAULT_IGNORED_KEYWORDS_FILE = PACKAGE_DIR / "data" / "ignored_keywords.json"
API_KEY_ENV_VAR = "TMDB_API_KEY"


@dataclass(frozen=True)
class Settings:
    # --- General -----------------------------------------------------------
    language: str = "en-US"          # language TMDB returns titles in
    top_n: int = 10                  # how many "best" movies to keep
    similar_per_movie: int = 3       # similar movies per "best" movie
    min_runtime_minutes: int = 40    # feature films only (the Academy's threshold)

    # --- "Best" ranking ----------------------------------------------------
    pool_size: int = 300             # the N most-voted movies of the year compete
    min_votes: int = 50              # fewer votes than this: not eligible at all
    prior_quantile: float = 0.75     # vote-count quantile used as the prior weight m
    min_prior_votes: float = 300.0   # ...but m is never smaller than this

    # --- Similarity --------------------------------------------------------
    candidate_min_votes: int = 200   # ignore obscure movies as recommendations
    cast_size: int = 5               # top-billed actors that describe a movie
    genre_recall_pages: int = 2      # pages of same-genre-mix movies to recall
    shortlist_size: int = 40         # candidates per movie that get a full profile
    max_per_collection: int = 1      # cap on movies from one franchise per source
    unique_across_sources: bool = True  # never recommend the same movie twice
    # Labels for the ``confidence`` column: the first level whose minimum
    # score is reached; anything lower is "low".
    confidence_levels: tuple[tuple[str, float], ...] = (("high", 0.30), ("medium", 0.15))
    # Trust in each type of attribute. Rarity is handled separately (IDF),
    # so these only say how much a type tells us about what a movie is like.
    feature_weights: Mapping[str, float] = field(
        default_factory=lambda: {
            "keywords": 1.0,   # baseline: what the movie is about
            "genres": 2.0,     # curated and always present, but coarse (low rarity)
            "director": 0.5,   # who made it says less than what it is about
            "cast": 0.5,
            "companies": 0.25,  # a studio has a house style (Pixar, Ghibli, A24)
        }
    )

    # --- HTTP --------------------------------------------------------------
    max_workers: int = 16
    requests_per_second: float = 48.0  # TMDB allows roughly 50; 429s are retried
    request_timeout_seconds: float = 15.0
    max_retries: int = 4
    cache_ttl_hours: float = 24.0

    # --- Files -------------------------------------------------------------
    articles_file: Path = DEFAULT_ARTICLES_FILE
    ignored_keywords_file: Path = DEFAULT_IGNORED_KEYWORDS_FILE
    cache_file: Path = Path(".cache") / "tmdb.sqlite"

    @property
    def base_language(self) -> str:
        """ISO 639-1 code of the title language, e.g. 'en' for 'en-US'."""
        return self.language.split("-")[0].lower()


def load_word_lists(path: Path) -> dict[str, list[str]]:
    """Read a JSON data file of named word lists; keys starting with '_' are notes."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {name: words for name, words in data.items() if not name.startswith("_")}


def load_api_key(env_file: Path = Path(".env")) -> str:
    """Return the TMDB key from the environment, falling back to a .env file.

    The key is read at runtime only; it is never written to source, logs,
    cache keys or output files.
    """
    key = os.environ.get(API_KEY_ENV_VAR, "").strip()
    if not key and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == API_KEY_ENV_VAR:
                key = value.strip().strip("\"'")
                break
    if not key:
        raise SystemExit(
            f"{API_KEY_ENV_VAR} is not set. Export it or put it in a .env file "
            "(see .env.example)."
        )
    return key
