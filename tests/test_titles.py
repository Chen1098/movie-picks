import unittest

from movie_picks.config import DEFAULT_ARTICLES_FILE
from movie_picks.models import Movie
from movie_picks.ranking import RankedMovie
from movie_picks.titles import ArticleStripper, article_languages, build_sort_orders, normalize


def movie(title, votes=100, original_title=None, language="en", movie_id=None):
    return Movie(
        id=movie_id or abs(hash(title)) % 10**6,
        title=title,
        original_title=original_title or title,
        original_language=language,
        release_date="2020-01-01",
        vote_count=votes,
        vote_average=7.0,
    )


def ranked(*movies):
    return [RankedMovie(m, 7.0, i) for i, m in enumerate(movies, start=1)]


class ArticleStripperTest(unittest.TestCase):
    def setUp(self):
        self.stripper = ArticleStripper({"en": ["a", "an", "the"], "fr": ["le", "la", "l'"]})

    def test_strips_one_leading_english_article(self):
        self.assertEqual(self.stripper.strip("The Matrix", ["en"]), "Matrix")
        self.assertEqual(self.stripper.strip("A Quiet Place", ["en"]), "Quiet Place")
        self.assertEqual(self.stripper.strip("An Education", ["en"]), "Education")

    def test_is_case_insensitive(self):
        self.assertEqual(self.stripper.strip("THE THING", ["en"]), "THING")

    def test_only_whole_words_count_as_articles(self):
        self.assertEqual(self.stripper.strip("Theory of Everything", ["en"]), "Theory of Everything")
        self.assertEqual(self.stripper.strip("A.I. Artificial Intelligence", ["en"]),
                         "A.I. Artificial Intelligence")
        self.assertEqual(self.stripper.strip("Anchorman", ["en"]), "Anchorman")

    def test_title_that_is_only_an_article_is_kept(self):
        self.assertEqual(self.stripper.strip("A", ["en"]), "A")
        self.assertEqual(self.stripper.strip("The", ["en"]), "The")

    def test_strips_only_the_first_article(self):
        self.assertEqual(self.stripper.strip("The A Team", ["en"]), "A Team")

    def test_articles_in_the_middle_are_untouched(self):
        self.assertEqual(self.stripper.strip("Lord of the Rings", ["en"]), "Lord of the Rings")

    def test_other_languages_apply_only_when_requested(self):
        self.assertEqual(self.stripper.strip("La Haine", ["en"]), "La Haine")
        self.assertEqual(self.stripper.strip("La Haine", ["en", "fr"]), "Haine")

    def test_elided_article_attaches_to_the_word(self):
        self.assertEqual(self.stripper.strip("L'Avventura", ["fr"]), "Avventura")
        self.assertEqual(self.stripper.strip("L’Atalante", ["fr"]), "Atalante")

    def test_unknown_language_changes_nothing(self):
        self.assertEqual(self.stripper.strip("The Matrix", ["xx"]), "The Matrix")

    def test_new_article_needs_only_data(self):
        extended = ArticleStripper({"en": ["a", "an", "the"], "de": ["der", "die", "das"]})
        self.assertEqual(extended.strip("Das Boot", ["de"]), "Boot")

    def test_shipped_data_file_loads(self):
        stripper = ArticleStripper.from_file(DEFAULT_ARTICLES_FILE)
        self.assertEqual(stripper.strip("An American in Paris", ["en"]), "American in Paris")
        self.assertEqual(stripper.strip("El Topo", ["es"]), "Topo")


class ArticleLanguagesTest(unittest.TestCase):
    def test_untranslated_foreign_title_uses_its_own_articles_too(self):
        la_haine = movie("La Haine", original_title="La Haine", language="fr")
        self.assertEqual(article_languages(la_haine, "en"), ("en", "fr"))

    def test_english_title_never_uses_foreign_articles(self):
        la_la_land = movie("La La Land", language="en")
        self.assertEqual(article_languages(la_la_land, "en"), ("en",))

    def test_translated_title_uses_only_the_display_language(self):
        translated = movie("The Lives of Others", original_title="Das Leben der Anderen",
                           language="de")
        self.assertEqual(article_languages(translated, "en"), ("en",))


class NormalizeTest(unittest.TestCase):
    def test_ignores_case_and_accents(self):
        self.assertEqual(normalize("  AmÉlie "), "amelie")


class SortOrdersTest(unittest.TestCase):
    def setUp(self):
        stripper = ArticleStripper({"en": ["a", "an", "the"], "fr": ["le", "la", "l'"]})
        self.orders = {o.name: o for o in build_sort_orders(stripper, "en")}
        self.entries = ranked(
            movie("The Zebra", votes=10),
            movie("A Beautiful Mind", votes=30),
            movie("Casablanca", votes=20),
            movie("An Apple", votes=40),
        )

    def titles(self, order_name):
        order = self.orders[order_name]
        return [e.movie.title for e in sorted(self.entries, key=order.key)]

    def test_votes_highest_first(self):
        self.assertEqual(self.titles("votes_desc"),
                         ["An Apple", "A Beautiful Mind", "Casablanca", "The Zebra"])

    def test_full_title_keeps_articles(self):
        self.assertEqual(self.titles("title"),
                         ["A Beautiful Mind", "An Apple", "Casablanca", "The Zebra"])

    def test_title_ignoring_articles(self):
        self.assertEqual(self.titles("title_ignoring_article"),
                         ["An Apple", "A Beautiful Mind", "Casablanca", "The Zebra"])

    def test_sorting_ignores_case_and_accents(self):
        entries = ranked(movie("zodiac"), movie("Élite"), movie("alpha"))
        order = self.orders["title"]
        self.assertEqual([e.movie.title for e in sorted(entries, key=order.key)],
                         ["alpha", "Élite", "zodiac"])

    def test_equal_votes_are_ordered_deterministically(self):
        entries = ranked(movie("B", votes=5, movie_id=2), movie("A", votes=5, movie_id=1))
        order = self.orders["votes_desc"]
        self.assertEqual([e.movie.title for e in sorted(entries, key=order.key)], ["A", "B"])


if __name__ == "__main__":
    unittest.main()
