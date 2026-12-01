import io
import unittest
from unittest import mock

from movie_picks.cli import build_parser, make_console_safe


class ConsoleTest(unittest.TestCase):
    def test_titles_the_console_cannot_encode_do_not_crash(self):
        ascii_console = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
        with mock.patch("sys.stdout", ascii_console):
            make_console_safe()
            print("Amélie")
            ascii_console.flush()
        self.assertEqual(ascii_console.buffer.getvalue().strip(), b"Am?lie")

    def test_streams_without_reconfigure_are_left_alone(self):
        with mock.patch("sys.stdout", io.StringIO()):
            make_console_safe()


class ArgumentTest(unittest.TestCase):
    def test_year_must_be_a_plausible_year(self):
        parser = build_parser()
        self.assertEqual(parser.parse_args(["2021"]).year, 2021)
        for bad in ("abc", "1700", "9999"):
            with self.subTest(bad), mock.patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit):
                    parser.parse_args([bad])

    def test_counts_must_be_positive(self):
        # A negative --top-n would otherwise slice from the end of the ranking
        # and return almost the whole pool.
        parser = build_parser()
        self.assertEqual(parser.parse_args(["2021", "--top-n", "5"]).top_n, 5)
        for option in ("--top-n", "--similar-per-movie"):
            for bad in ("0", "-3", "x"):
                with self.subTest(option=option, bad=bad), mock.patch("sys.stderr", io.StringIO()):
                    with self.assertRaises(SystemExit):
                        parser.parse_args(["2021", option, bad])


if __name__ == "__main__":
    unittest.main()
