"""End-to-end tests: the whole application against an in-memory TMDB."""

import csv
import dataclasses
import tempfile
import unittest
from pathlib import Path

from movie_picks.config import Settings
from movie_picks.output import write_similar_movies_csv, write_top_movies_csv
from movie_picks.pipeline import run
from movie_picks.ranking import BayesianRating
from movie_picks.titles import ArticleStripper, build_sort_orders
from movie_picks.tmdb.api import TmdbApi

from .fakes import FakeMovie, FakeTmdbClient

YEAR = 2020

CATALOGUE = [
    # --- released in YEAR -------------------------------------------------
    FakeMovie(1, "The Sand Planet", YEAR, 9000, 8.4, genres=[1], keywords=[10, 11, 12],
              directors=[100], cast=[200, 201], collection=50),
    FakeMovie(2, "A Robot Story", YEAR, 5000, 7.9, genres=[1, 2], keywords=[13, 14],
              directors=[101], cast=[201]),
    FakeMovie(3, "Quiet Wedding", YEAR, 4000, 7.0, genres=[3], keywords=[15]),
    FakeMovie(4, "Hidden Gem", YEAR, 4, 10.0, genres=[2], keywords=[14]),       # too few votes
    FakeMovie(5, "Short Film", YEAR, 8000, 9.0, genres=[4], runtime=8),          # not a feature
    # --- other years: the candidate pool ------------------------------------
    FakeMovie(10, "The Sand Planet 2", 2023, 7000, 8.0, genres=[1], keywords=[10, 11, 12],
              directors=[100], cast=[200, 201], collection=50),
    FakeMovie(11, "The Sand Planet 3", 2025, 6000, 7.5, genres=[1], keywords=[10, 11],
              directors=[100], cast=[200], collection=50),
    FakeMovie(12, "Old Sand Planet", 1984, 3000, 6.5, genres=[1], keywords=[10, 11, 12]),
    FakeMovie(13, "Star Opera", 1977, 9000, 8.2, genres=[1], keywords=[12]),
    FakeMovie(14, "Metal Friend", 2004, 3000, 7.0, genres=[1, 2], keywords=[13]),
    FakeMovie(15, "Novel Drama", 2010, 2500, 7.1, genres=[2], keywords=[14]),
    FakeMovie(16, "Another Wedding", 2011, 2000, 6.0, genres=[3], keywords=[15]),
    FakeMovie(17, "Funny Animals", 2016, 2000, 6.8, genres=[3, 4], keywords=[16]),
    FakeMovie(18, "Obscure Sand Film", 1990, 12, 9.9, genres=[1], keywords=[10, 11, 12]),
]

SETTINGS = dataclasses.replace(
    Settings(), top_n=3, similar_per_movie=2, candidate_min_votes=200,
    min_prior_votes=300, min_votes=50,
)


def run_app(settings=SETTINGS):
    client = FakeTmdbClient(CATALOGUE)
    api = TmdbApi(client, settings.language, settings.cast_size)
    strategy = BayesianRating(settings.prior_quantile, settings.min_prior_votes)
    return run(YEAR, api, strategy, settings), client


class PipelineTest(unittest.TestCase):
    def test_top_movies_exclude_low_vote_and_short_films(self):
        result, _ = run_app()
        self.assertEqual([e.movie.title for e in result.top_movies],
                         ["The Sand Planet", "A Robot Story", "Quiet Wedding"])

    def test_each_top_movie_gets_similar_movies(self):
        result, _ = run_app()
        by_source = {}
        for rec in result.recommendations:
            by_source.setdefault(rec.source.movie.title, []).append(rec.movie.movie.title)
        # One sequel only (franchise cap), then the closest unrelated film.
        self.assertEqual(by_source["The Sand Planet"], ["The Sand Planet 2", "Old Sand Planet"])
        self.assertEqual(by_source["A Robot Story"][0], "Metal Friend")
        self.assertEqual(by_source["Quiet Wedding"][0], "Another Wedding")

    def test_franchise_cap_can_be_lifted(self):
        result, _ = run_app(dataclasses.replace(SETTINGS, max_per_collection=5))
        sequels = [r.movie.movie.title for r in result.recommendations
                   if r.source.movie.title == "The Sand Planet"]
        self.assertEqual(sequels, ["The Sand Planet 2", "The Sand Planet 3"])

    def test_recommendations_are_unique_and_never_a_top_movie(self):
        result, _ = run_app()
        recommended = [rec.movie.id for rec in result.recommendations]
        top_ids = {entry.movie.id for entry in result.top_movies}
        self.assertEqual(len(recommended), len(set(recommended)))
        self.assertFalse(top_ids & set(recommended))

    def test_obscure_movies_are_never_recommended(self):
        result, _ = run_app()
        self.assertNotIn(18, [rec.movie.id for rec in result.recommendations])

    def test_forbidden_endpoints_are_never_called(self):
        _, client = run_app()
        paths = [path for path, _ in client.calls]
        self.assertFalse([p for p in paths if "similar" in p or "recommendations" in p])

    def test_runs_are_deterministic(self):
        first, _ = run_app()
        second, _ = run_app()
        self.assertEqual(first.top_movies, second.top_movies)
        self.assertEqual([r.movie.id for r in first.recommendations],
                         [r.movie.id for r in second.recommendations])

    def test_year_without_movies_yields_empty_results(self):
        client = FakeTmdbClient([])
        api = TmdbApi(client, SETTINGS.language, SETTINGS.cast_size)
        result = run(YEAR, api, BayesianRating(), SETTINGS)
        self.assertEqual(result.top_movies, ())
        self.assertEqual(result.recommendations, ())


class CsvOutputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result, _ = run_app()
        cls._directory = tempfile.TemporaryDirectory()
        directory = Path(cls._directory.name)
        stripper = ArticleStripper({"en": ["a", "an", "the"]})
        cls.orders = build_sort_orders(stripper, "en")
        top_path, similar_path = directory / "top.csv", directory / "similar.csv"
        write_top_movies_csv(top_path, cls.result.top_movies, cls.orders)
        write_similar_movies_csv(similar_path, cls.result.top_movies,
                                 cls.result.recommendations, cls.result.feature_names)
        with top_path.open(encoding="utf-8-sig", newline="") as handle:
            cls.top_rows = list(csv.DictReader(handle))
        with similar_path.open(encoding="utf-8-sig", newline="") as handle:
            cls.similar_rows = list(csv.DictReader(handle))

    @classmethod
    def tearDownClass(cls):
        cls._directory.cleanup()

    def titles(self, sort_order):
        return [r["title"] for r in self.top_rows if r["sort_order"] == sort_order]

    def test_one_block_of_rows_per_sort_order(self):
        self.assertEqual(len(self.top_rows), 3 * len(self.orders))
        self.assertEqual([r["position"] for r in self.top_rows], ["1", "2", "3"] * 3)

    def test_the_three_orders(self):
        self.assertEqual(self.titles("votes_desc"),
                         ["The Sand Planet", "A Robot Story", "Quiet Wedding"])
        self.assertEqual(self.titles("title"),
                         ["A Robot Story", "Quiet Wedding", "The Sand Planet"])
        self.assertEqual(self.titles("title_ignoring_article"),
                         ["Quiet Wedding", "A Robot Story", "The Sand Planet"])

    def test_similar_file_has_one_row_per_recommendation(self):
        self.assertEqual(len(self.similar_rows), len(self.result.recommendations))

    def test_contribution_columns_add_up_to_the_score(self):
        for row in self.similar_rows:
            parts = sum(float(row[f"{name}_contribution"]) for name in self.result.feature_names)
            self.assertAlmostEqual(parts, float(row["similarity_score"]), places=3)

    def test_similar_file_explains_each_pick(self):
        first = self.similar_rows[0]
        self.assertEqual(first["source_title"], "The Sand Planet")
        self.assertEqual(first["same_franchise"], "yes")
        self.assertIn("desert", first["shared_keywords"])
        self.assertTrue(first["why"].startswith("same franchise"))
        self.assertIn(first["confidence"], {"high", "medium", "low"})


if __name__ == "__main__":
    unittest.main()
