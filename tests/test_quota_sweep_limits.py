"""Hung or refusing ports must not multiply the wait by the number of tokens."""

import io
import unittest
import urllib.error
from unittest.mock import patch

from src import quota_client
from src.models import LanguageServerEndpoint


def _endpoints(tokens, ports):
    return [LanguageServerEndpoint(pid=1, csrf_token=t, ports=ports) for t in tokens]


class TestQuotaSweepLimits(unittest.TestCase):
    def _sweep(self, endpoints, fail, clock=None):
        calls = []

        def urlopen(req, timeout, **_kw):
            url = req.full_url
            calls.append((url.split("/")[0].rstrip(":"), int(url.split(":")[2].split("/")[0]), timeout))
            if clock is not None:
                clock[0] += timeout
            raise fail(req)

        now = clock if clock is not None else [0.0]
        with patch.object(quota_client, "_CACHED_ENDPOINT", None), patch.object(
            quota_client, "discover_language_servers", return_value=endpoints
        ), patch.object(quota_client.urllib.request, "urlopen", urlopen), patch.object(
            quota_client.time, "monotonic", lambda: now[0]
        ), patch.object(quota_client.config, "NETWORK_TIMEOUT_SEC", 2.0):
            self.report = quota_client.fetch_live_quota()
        return calls

    def test_hung_port_is_tried_once_per_scheme(self) -> None:
        calls = self._sweep(_endpoints("abc", [1]), lambda req: TimeoutError())
        self.assertEqual([c[:2] for c in calls], [("http", 1), ("https", 1)])

    def test_refused_port_is_dropped(self) -> None:
        calls = self._sweep(
            _endpoints("abc", [1]), lambda req: urllib.error.URLError(ConnectionRefusedError())
        )
        self.assertEqual([c[:2] for c in calls], [("http", 1)])

    def test_connect_timeout_over_http_still_tries_https(self) -> None:
        calls = self._sweep(_endpoints("ab", [1]), lambda req: urllib.error.URLError(TimeoutError()))
        self.assertEqual([c[:2] for c in calls], [("http", 1), ("https", 1)])

    def test_rejected_token_skips_https_but_not_the_next_token(self) -> None:
        def refuse(req):
            return urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b"{}"))

        calls = self._sweep(_endpoints("ab", [1]), refuse)
        self.assertEqual([c[:2] for c in calls], [("http", 1), ("http", 1)])

    def test_healthy_port_after_hung_ones_is_reached(self) -> None:
        calls = self._sweep(_endpoints("a", [1, 2, 3, 4]), lambda req: TimeoutError(), clock=[100.0])
        self.assertIn(("http", 4), [c[:2] for c in calls])

    def test_timeout_after_a_refusal_is_not_reported_as_refused(self) -> None:
        def fail(req):
            if req.get_header("X-codeium-csrf-token") == "a":
                return urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b"{}"))
            return TimeoutError()

        self._sweep(_endpoints("ab", [1]), fail)
        self.assertIn("No response", self.report.error)

    def test_total_budget_stops_the_sweep(self) -> None:
        calls = self._sweep(_endpoints("a", list(range(1, 20))), lambda req: TimeoutError(), clock=[100.0])
        self.assertEqual(sum(c[2] for c in calls), 10.0)


if __name__ == "__main__":
    unittest.main()
