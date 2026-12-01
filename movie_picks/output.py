"""Writes the result files. Knows the file layouts and nothing else."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .ranking import RankedMovie
from .similarity.recommender import Recommendation
from .titles import SortOrder

# utf-8-sig: Excel only detects UTF-8 (accented titles) when a BOM is present.
_ENCODING = "utf-8-sig"
_LIST_SEPARATOR = " | "


def _write_csv(path: Path, header: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding=_ENCODING) as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def write_top_movies_csv(
    path: Path, top_movies: Sequence[RankedMovie], sort_orders: Sequence[SortOrder]
) -> None:
    """One file, "long" layout: the top list repeated once per sort order.

    Each row says which ordering it belongs to (``sort_order``) and where it
    falls in it (``position``). One header and one schema means the file
    loads cleanly into Excel, pandas or SQL, and a fourth ordering adds rows,
    not columns.
    """
    header = [
        "sort_order", "position", "title", "sorted_by_value", "release_date",
        "vote_count", "vote_average", "best_score", "best_rank", "tmdb_id",
    ]
    rows = []
    for order in sort_orders:
        for position, entry in enumerate(sorted(top_movies, key=order.key), start=1):
            movie = entry.movie
            rows.append([
                order.name, position, movie.title, order.shown_key(entry),
                movie.release_date, movie.vote_count, f"{movie.vote_average:.3f}",
                f"{entry.score:.4f}", entry.rank, movie.id,
            ])
    _write_csv(path, header, rows)


def write_similar_movies_csv(
    path: Path,
    top_movies: Sequence[RankedMovie],
    recommendations: Sequence[Recommendation],
    feature_names: Sequence[str],
) -> None:
    """One row per (best movie, similar movie) with the evidence behind it.

    Columns are generated from ``feature_names``: a new feature type gets its
    contribution and evidence columns without touching this function. The
    ``*_contribution`` columns add up to ``similarity_score``.
    """
    best_rank = {entry.movie.id: entry.rank for entry in top_movies}
    header = [
        "source_best_rank", "source_title", "source_tmdb_id",
        "similar_rank", "similar_title", "similar_tmdb_id", "similar_release_year",
        "similarity_score", "confidence",
        *[f"{name}_contribution" for name in feature_names],
        "why",
        *[f"shared_{name}" for name in feature_names],
        "same_franchise", "similar_vote_count", "similar_vote_average",
    ]
    rows = []
    for rec in recommendations:
        movie = rec.movie.movie
        rows.append([
            best_rank.get(rec.source.id, ""), rec.source.movie.title, rec.source.id,
            rec.rank, movie.title, movie.id, movie.release_year,
            f"{rec.similarity.score:.4f}", rec.confidence,
            *[f"{rec.similarity.contributions[name]:.4f}" for name in feature_names],
            rec.explanation(),
            *[_LIST_SEPARATOR.join(rec.similarity.shared[name]) for name in feature_names],
            "yes" if rec.same_collection else "no",
            movie.vote_count, f"{movie.vote_average:.3f}",
        ])
    _write_csv(path, header, rows)


def write_manifest(path: Path, manifest: Mapping[str, Any]) -> None:
    """Audit trail: the inputs, parameters and cost that produced the CSVs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, default=str) + "\n", encoding="utf-8")
