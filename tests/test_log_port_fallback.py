"""Ports taken from old logs must not receive the token while the port table is readable."""

import unittest
from unittest.mock import patch

from src import discovery

HUB = (777, "/opt/Antigravity/language_server --subclient_type hub --read_host_bridge_token_from_stdin")


class TestLogPortFallback(unittest.TestCase):
    def _discover(self, ports_by_pid):
        with patch.object(
            discovery, "_discover_server_processes_and_ports", return_value=([HUB], ports_by_pid)
        ), patch.object(
            discovery, "_extract_tokens_from_cdp", return_value=["tok"]
        ), patch.object(
            discovery, "_extract_from_logs", return_value=([54321], "")
        ):
            return discovery.discover_language_servers()

    def test_readable_table_without_server_port_skips_log_ports(self) -> None:
        self.assertEqual(self._discover({999: [8000]}), [])

    def test_unreadable_table_still_uses_log_ports(self) -> None:
        self.assertEqual([e.ports for e in self._discover({})], [[54321]])


if __name__ == "__main__":
    unittest.main()
