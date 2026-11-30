import unittest

from movie_picks.models import Movie
from movie_picks.ranking import (
    BayesianRating,
    RawAverage,
    best_possible_outsider_score,
    eligible_movies,
)


def movie(movie_id, votes, rating, title=None):
    return Movie(movie_id, title or f"Movie {movie_id}", "", "en", "2020-01-01", votes, rating)


class BayesianRatingTest(unittest.TestCase):
    def test_formula(self):
        # (v*R + m*C) / (v + m) = (100*9 + 300*6) / 400
        self.assertAlmostEqual(BayesianRating.score(9.0, 100, 6.0, 300), 6.75)

    def test_few_votes_cannot_beat_many_votes_with_a_slightly_lower_rating(self):
        pool = [movie(1, 5, 10.0), movie(2, 20_000, 8.5)] + [
            movie(i, 1_000, 6.0) for i in range(3, 20)
        ]
        naive = RawAverage().rank(pool).ranked[0].movie.id
        bayesian = BayesianRating(0.75).rank(pool).ranked[0].movie.id
        self.assertEqual(naive, 1)     # the 5-vote movie wins on raw average...
        self.assertEqual(bayesian, 2)  # ...but not once votes are taken into account

    def test_score_moves_toward_own_rating_as_votes_grow(self):
        low = BayesianRating.score(9.0, 10, 6.0, 500)
        high = BayesianRating.score(9.0, 50_000, 6.0, 500)
        self.assertLess(low, 6.1)
        self.assertGreater(high, 8.9)

    def test_ranks_are_sequential_and_ties_are_deterministic(self):
        pool = [movie(2, 100, 7.0, "B"), movie(1, 100, 7.0, "A"), movie(3, 100, 7.0, "C")]
        ranked = BayesianRating(0.75).rank(pool).ranked
        self.assertEqual([r.rank for r in ranked], [1, 2, 3])
        self.assertEqual([r.movie.title for r in ranked], ["A", "B", "C"])

    def test_prior_never_drops_below_the_configured_minimum(self):
        pool = [movie(i, 10, 7.0) for i in range(1, 6)]
        parameters = BayesianRating(0.75, min_prior_votes=300).rank(pool).parameters
        self.assertEqual(parameters["prior_votes_m"], 300)

    def test_empty_pool(self):
        self.assertEqual(BayesianRating().rank([]).ranked, ())

    def test_rejects_invalid_quantile(self):
        with self.assertRaises(ValueError):
            BayesianRating(1.5)


class EligibilityTest(unittest.TestCase):
    def test_drops_movies_below_the_vote_floor(self):
        pool = [movie(1, 500, 7.0), movie(2, 3, 10.0), movie(3, 80, 6.0)]
        self.assertEqual([m.id for m in eligible_movies(pool, 50, at_least=2)], [1, 3])

    def test_sparse_year_falls_back_to_the_most_voted(self):
        pool = [movie(1, 500, 7.0), movie(2, 3, 10.0), movie(3, 8, 6.0), movie(4, 1, 9.0)]
        self.assertEqual([m.id for m in eligible_movies(pool, 50, at_least=3)], [1, 3, 2])


class OutsiderBoundTest(unittest.TestCase):
    def test_bound_is_the_score_of_a_perfect_movie_with_the_fewest_votes(self):
        self.assertAlmostEqual(
            best_possible_outsider_score(100, mean_rating=6.0, prior_votes=300),
            BayesianRating.score(10.0, 100, 6.0, 300),
        )


if __name__ == "__main__":
    unittest.main()
