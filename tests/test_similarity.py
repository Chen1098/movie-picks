import math
import unittest

from movie_picks.models import Movie, MovieProfile
from movie_picks.similarity.features import FEATURE_TYPES
from movie_picks.similarity.rarity import FeatureRarity
from movie_picks.similarity.recommender import Recommender
from movie_picks.similarity.scoring import SimilarityScorer

EQUAL_WEIGHTS = {feature_type.name: 1.0 for feature_type in FEATURE_TYPES}


def profile(movie_id, *, keywords=(), genres=(), directors=(), cast=(), companies=(),
            collection=None, votes=500):
    names = lambda ids: {i: f"name-{i}" for i in ids}
    return MovieProfile(
        movie=Movie(movie_id, f"Movie {movie_id}", "", "en", "2020-01-01", votes, 7.0),
        genres=names(genres),
        keywords=names(keywords),
        directors=names(directors),
        cast=names(cast),
        collection_id=collection,
        collection_name=f"Collection {collection}" if collection else None,
        companies=names(companies),
    )


def scorer(counts=None, weights=EQUAL_WEIGHTS, population=1000):
    return SimilarityScorer(FEATURE_TYPES, weights, FeatureRarity(population, counts or {}))


class FeatureRarityTest(unittest.TestCase):
    def test_rare_features_weigh_more_than_common_ones(self):
        rarity = FeatureRarity(1000, {("keywords", 1): 2, ("keywords", 2): 600})
        self.assertGreater(rarity.weight(("keywords", 1)), rarity.weight(("keywords", 2)))

    def test_weight_is_inverse_document_frequency(self):
        rarity = FeatureRarity(1000, {("keywords", 1): 9})
        self.assertAlmostEqual(rarity.weight(("keywords", 1)), math.log(1001 / 10))

    def test_feature_on_every_movie_carries_no_information(self):
        rarity = FeatureRarity(1000, {("genres", 1): 1000})
        self.assertEqual(rarity.weight(("genres", 1)), 0.0)


class SimilarityScorerTest(unittest.TestCase):
    def test_identical_profiles_score_one_and_disjoint_score_zero(self):
        source = profile(1, keywords=[1, 2], genres=[5], directors=[9], cast=[20, 21])
        twin = profile(2, keywords=[1, 2], genres=[5], directors=[9], cast=[20, 21])
        stranger = profile(3, keywords=[7], genres=[6], directors=[8], cast=[30])
        self.assertAlmostEqual(scorer().score_profiles(source, twin).score, 1.0)
        self.assertEqual(scorer().score_profiles(source, stranger).score, 0.0)

    def test_contributions_add_up_to_the_score(self):
        source = profile(1, keywords=[1, 2, 3], genres=[5, 6], directors=[9], cast=[20, 21])
        candidate = profile(2, keywords=[2, 3], genres=[5], cast=[21])
        result = scorer().score_profiles(source, candidate)
        self.assertAlmostEqual(sum(result.contributions.values()), result.score)
        self.assertEqual(result.contributions["director"], 0.0)

    def test_sharing_a_rare_keyword_beats_sharing_a_common_one(self):
        counts = {("keywords", 1): 3, ("keywords", 2): 700}
        source = profile(1, keywords=[1, 2])
        shares_rare = profile(2, keywords=[1])
        shares_common = profile(3, keywords=[2])
        s = scorer(counts)
        self.assertGreater(s.score_profiles(source, shares_rare).score,
                           s.score_profiles(source, shares_common).score)

    def test_type_weight_scales_a_feature_type(self):
        source = profile(1, keywords=[1], directors=[9])
        same_director = profile(2, directors=[9])
        trusting = scorer(weights={**EQUAL_WEIGHTS, "director": 1.0})
        sceptical = scorer(weights={**EQUAL_WEIGHTS, "director": 0.1})
        self.assertGreater(trusting.score_profiles(source, same_director).score,
                           sceptical.score_profiles(source, same_director).score)

    def test_shared_names_are_listed_rarest_first(self):
        counts = {("keywords", 1): 500, ("keywords", 2): 2}
        source = profile(1, keywords=[1, 2])
        result = scorer(counts).score_profiles(source, profile(2, keywords=[1, 2]))
        self.assertEqual(result.shared["keywords"], ("name-2", "name-1"))

    def test_partial_knowledge_never_overestimates(self):
        # The shortlist estimate (some shared features known) is a lower bound.
        source = profile(1, keywords=[1, 2, 3], genres=[5])
        candidate = profile(2, keywords=[1, 2, 3], genres=[5])
        s = scorer()
        partial = s.score(source, {"keywords": {1}, "genres": {5}}).score
        self.assertLessEqual(partial, s.score_profiles(source, candidate).score)

    def test_source_without_features_scores_zero(self):
        self.assertEqual(scorer().score_profiles(profile(1), profile(2, keywords=[1])).score, 0.0)

    def test_missing_weight_is_reported_at_construction(self):
        with self.assertRaises(ValueError):
            scorer(weights={"keywords": 1.0})


class RecommenderTest(unittest.TestCase):
    def setUp(self):
        self.source = profile(1, keywords=[1, 2, 3, 4], collection=77)
        self.sequel_a = profile(2, keywords=[1, 2, 3, 4], collection=77)
        self.sequel_b = profile(3, keywords=[1, 2, 3], collection=77)
        self.close = profile(4, keywords=[1, 2])
        self.far = profile(5, keywords=[1])
        self.candidates = [self.far, self.close, self.sequel_b, self.sequel_a]

    def recommend(self, max_per_collection=1, excluded=()):
        recommender = Recommender(scorer(), per_movie=3, max_per_collection=max_per_collection)
        return [r.movie.id for r in recommender.recommend(self.source, self.candidates, excluded)]

    def test_best_candidates_first(self):
        self.assertEqual(self.recommend(max_per_collection=99), [2, 3, 4])

    def test_franchise_cap_keeps_only_the_best_sibling(self):
        self.assertEqual(self.recommend(max_per_collection=1), [2, 4, 5])

    def test_excluded_movies_are_skipped(self):
        self.assertEqual(self.recommend(excluded={2}), [3, 4, 5])

    def test_source_is_never_recommended_to_itself(self):
        recommender = Recommender(scorer(), per_movie=3, max_per_collection=99)
        picks = recommender.recommend(self.source, [self.source, self.close])
        self.assertEqual([p.movie.id for p in picks], [4])

    def test_ranks_are_sequential(self):
        recommender = Recommender(scorer(), per_movie=3, max_per_collection=1)
        picks = recommender.recommend(self.source, self.candidates)
        self.assertEqual([p.rank for p in picks], [1, 2, 3])

    def test_explanation_names_the_franchise_and_shared_features(self):
        recommender = Recommender(scorer(), per_movie=1, max_per_collection=1)
        pick = recommender.recommend(self.source, self.candidates)[0]
        self.assertTrue(pick.same_collection)
        self.assertIn("same franchise (Collection 77)", pick.explanation())
        self.assertIn("keywords:", pick.explanation())

    def test_shared_production_company_counts(self):
        source = profile(1, keywords=[1], companies=[40])
        same_studio = profile(2, companies=[40])
        result = scorer().score_profiles(source, same_studio)
        self.assertGreater(result.contributions["companies"], 0)
        self.assertEqual(result.shared["companies"], ("name-40",))


class ConfidenceTest(unittest.TestCase):
    def test_label_follows_the_score(self):
        source = profile(1, keywords=range(10))
        candidates = [profile(2, keywords=range(8)), profile(3, keywords=range(2)),
                      profile(4, keywords=range(1))]
        recommender = Recommender(scorer(), 3, 1,
                                  confidence_levels=(("high", 0.30), ("medium", 0.15)))
        labels = [p.confidence for p in recommender.recommend(source, candidates)]
        self.assertEqual(labels, ["high", "medium", "low"])


if __name__ == "__main__":
    unittest.main()
