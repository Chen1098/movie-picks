import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

from movie_picks.tmdb.cache import ResponseCache
from movie_picks.tmdb.client import TmdbClient, TmdbError


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self._body = body if body is not None else {"ok": True}
        self.headers = headers or {}

    def json(self):
        return self._body


class FakeSession:
    """Returns queued responses (or raises queued exceptions) in order."""

    def __init__(self, *outcomes):
        self._outcomes = list(outcomes)
        self.requests = []

    def get(self, url, params=None, timeout=None):
        self.requests.append((url, dict(params or {})))
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def client(session, **kwargs):
    return TmdbClient("secret-key", session=session, requests_per_second=10_000, **kwargs)


@mock.patch("movie_picks.tmdb.client.time.sleep", lambda _seconds: None)
class TmdbClientTest(unittest.TestCase):
    def test_sends_the_api_key_and_returns_json(self):
        session = FakeSession(FakeResponse(body={"id": 1}))
        self.assertEqual(client(session).get("/movie/1", {"language": "en-US"}), {"id": 1})
        url, params = session.requests[0]
        self.assertTrue(url.endswith("/3/movie/1"))
        self.assertEqual(params, {"language": "en-US", "api_key": "secret-key"})

    def test_retries_after_rate_limit_then_succeeds(self):
        session = FakeSession(FakeResponse(429, headers={"Retry-After": "1"}), FakeResponse())
        tmdb = client(session)
        self.assertEqual(tmdb.get("/x"), {"ok": True})
        self.assertEqual(tmdb.stats.retries, 1)
        self.assertEqual(tmdb.stats.network_requests, 2)

    def test_retries_server_errors_and_network_failures(self):
        session = FakeSession(FakeResponse(503), requests.ConnectionError("boom"), FakeResponse())
        self.assertEqual(client(session).get("/x"), {"ok": True})

    def test_gives_up_after_max_retries(self):
        session = FakeSession(FakeResponse(500))
        with self.assertRaises(TmdbError):
            client(session, max_retries=2).get("/x")
        self.assertEqual(len(session.requests), 3)

    def test_bad_key_fails_immediately_with_a_clear_message(self):
        session = FakeSession(FakeResponse(401))
        with self.assertRaisesRegex(TmdbError, "API key"):
            client(session).get("/x")
        self.assertEqual(len(session.requests), 1)

    def test_errors_never_contain_the_api_key(self):
        leaky = requests.ConnectionError("https://api/?api_key=secret-key")
        with self.assertRaises(TmdbError) as raised:
            client(FakeSession(leaky), max_retries=0).get("/x")
        self.assertNotIn("secret-key", str(raised.exception))

    def test_get_many_preserves_input_order(self):
        class EchoSession:
            def get(self, url, params=None, timeout=None):
                return FakeResponse(body={"path": url.rsplit("/", 1)[1]})

        paths = [(f"/movie/{i}", {}) for i in range(50)]
        results = client(EchoSession(), max_workers=8).get_many(paths)
        self.assertEqual([r["path"] for r in results], [str(i) for i in range(50)])

    def test_get_many_sends_identical_requests_once(self):
        session = FakeSession(FakeResponse(body={"id": 1}))
        batch = [("/discover/movie", {"with_genres": 18}), ("/movie/1", {}),
                 ("/discover/movie", {"with_genres": 18})]
        results = client(session).get_many(batch)
        self.assertEqual(len(results), 3)
        self.assertEqual(len(session.requests), 2)


@mock.patch("movie_picks.tmdb.client.time.sleep", lambda _seconds: None)
class CachingTest(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.path = Path(self._directory.name) / "cache.sqlite"

    def tearDown(self):
        self._directory.cleanup()

    def test_second_identical_request_is_served_from_cache(self):
        cache = ResponseCache(self.path, ttl_seconds=60)
        session = FakeSession(FakeResponse(body={"id": 1}))
        tmdb = client(session, cache=cache)
        self.assertEqual(tmdb.get("/movie/1", {"a": 1}), tmdb.get("/movie/1", {"a": 1}))
        self.assertEqual(len(session.requests), 1)
        self.assertEqual(tmdb.stats.cache_hits, 1)
        cache.close()

    def test_different_parameters_are_cached_separately(self):
        cache = ResponseCache(self.path, ttl_seconds=60)
        session = FakeSession(FakeResponse())
        tmdb = client(session, cache=cache)
        tmdb.get("/discover/movie", {"page": 1})
        tmdb.get("/discover/movie", {"page": 2})
        self.assertEqual(len(session.requests), 2)
        cache.close()

    def test_expired_entries_are_ignored(self):
        cache = ResponseCache(self.path, ttl_seconds=-1)
        cache.put("key", {"id": 1})
        self.assertIsNone(cache.get("key"))
        cache.close()

    def test_api_key_is_not_stored_in_the_cache_file(self):
        cache = ResponseCache(self.path, ttl_seconds=60)
        client(FakeSession(FakeResponse()), cache=cache).get("/movie/1")
        cache.close()
        self.assertNotIn(b"secret-key", self.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
