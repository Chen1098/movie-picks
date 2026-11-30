"""Title handling: leading articles and the sort orders of the first CSV.

Two things are data rather than code so they can grow without edits here:
  * the article list   -> data/articles.json (add a word or a language)
  * the sort orders    -> the list built by ``build_sort_orders``
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .config import load_word_lists
from .models import Movie
from .ranking import RankedMovie

_APOSTROPHES = ("'", "’")  # straight and typographic


def normalize(text: str) -> str:
    """Comparison form of a title: case-insensitive and accent-insensitive.

    Without this, "Élite" would sort after "Zodiac" and "the" after "Zebra".
    """
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return without_accents.casefold().strip()


class ArticleStripper:
    """Removes one leading article from a title, per language."""

    def __init__(self, articles_by_language: Mapping[str, Sequence[str]]) -> None:
        self._articles = {
            language.lower(): tuple(article.lower() for article in articles)
            for language, articles in articles_by_language.items()
        }

    @classmethod
    def from_file(cls, path: Path) -> "ArticleStripper":
        return cls(load_word_lists(path))

    def strip(self, title: str, languages: Sequence[str]) -> str:
        """Return ``title`` without its leading article, if it has one.

        A title that consists only of an article ("A") is returned unchanged,
        and "A.I." is not mistaken for the article "A": an article must be
        followed by whitespace (or, for elisions such as "L'", by the word).
        """
        pattern = self._pattern(tuple(language.lower() for language in languages))
        if pattern is None:
            return title
        remainder = pattern.sub("", title, count=1).strip()
        return remainder or title

    @lru_cache(maxsize=None)
    def _pattern(self, languages: tuple[str, ...]) -> re.Pattern[str] | None:
        articles = {a for language in languages for a in self._articles.get(language, ())}
        if not articles:
            return None
        alternatives = []
        # Longest first, so "une" is tried before "un".
        for article in sorted(articles, key=len, reverse=True):
            if article.endswith(_APOSTROPHES):
                stem = re.escape(article[:-1])
                alternatives.append(f"{stem}['’]")       # l'  -> L'Avventura
            else:
                alternatives.append(re.escape(article) + r"\s+")  # the -> The Matrix
        return re.compile(r"^\s*(?:" + "|".join(alternatives) + ")", re.IGNORECASE)


def article_languages(movie: Movie, base_language: str) -> tuple[str, ...]:
    """Which languages' articles apply to this movie's displayed title.

    Titles are requested in ``base_language``, so its articles always apply.
    The original language's articles apply only when TMDB left the title
    untranslated. That keeps "La Haine" (French, untranslated) sorting under
    H while "La La Land" (an English title) is left alone.
    """
    languages = [base_language]
    untranslated = normalize(movie.title) == normalize(movie.original_title)
    if untranslated and movie.original_language and movie.original_language != base_language:
        languages.append(movie.original_language)
    return tuple(languages)


@dataclass(frozen=True)
class SortOrder:
    """One way of ordering the top movies, i.e. one block of the first CSV."""

    name: str
    description: str
    key: Callable[[RankedMovie], Any]       # ascending sort key
    shown_key: Callable[[RankedMovie], Any]  # the value printed so readers can verify


def build_sort_orders(stripper: ArticleStripper, base_language: str) -> list[SortOrder]:
    def full_title(entry: RankedMovie) -> str:
        return normalize(entry.movie.title)

    def title_without_article(entry: RankedMovie) -> str:
        languages = article_languages(entry.movie, base_language)
        return normalize(stripper.strip(entry.movie.title, languages))

    # The trailing fields make every order total, hence reproducible.
    return [
        SortOrder(
            name="votes_desc",
            description="Number of votes, highest first",
            key=lambda e: (-e.movie.vote_count, full_title(e), e.movie.id),
            shown_key=lambda e: e.movie.vote_count,
        ),
        SortOrder(
            name="title",
            description="Full title, leading article included",
            key=lambda e: (full_title(e), e.movie.id),
            shown_key=full_title,
        ),
        SortOrder(
            name="title_ignoring_article",
            description="Title with a leading article ignored",
            key=lambda e: (title_without_article(e), full_title(e), e.movie.id),
            shown_key=title_without_article,
        ),
    ]
