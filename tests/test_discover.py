"""External links are suggestions for review, never a source of open roles."""

import unittest
from datetime import date
from unittest.mock import patch

from tracker import __main__ as cli, build, discover


class Discovery(unittest.TestCase):
    def test_board_links_and_regional_hosts(self):
        for url, expected in (
            ("https://boards.greenhouse.io/embed/job_app?token=1&for=campus", "https://job-boards.greenhouse.io/campus"),
            ("https://jobs.eu.lever.co/company/id", "https://jobs.eu.lever.co/company"),
            ("https://jobs.ashbyhq.com/Example%20AI/id", "https://jobs.ashbyhq.com/Example%20AI"),
            ("https://acme.recruitee.com/o/intern", "https://acme.recruitee.com/"),
        ):
            with self.subTest(url=url):
                self.assertEqual(build.board_url(discover.board_from_url(url)), expected)
        for url in ("https://apply.workable.com/j/abc", "https://jobs.lever.co.example.com/firm",
                    "https://boards.greenhouse.io/embed/job_app?token=5", "https://jobs.gem.com/../a", None):
            self.assertIsNone(discover.board_from_url(url))

    def test_discover_an_extra_board_once_and_ignore_hidden_inactive_and_old(self):
        def job(slug, **overrides):
            return dict({"company_name": "Acme", "active": True, "is_visible": True,
                         "url": "https://job-boards.greenhouse.io/%s/jobs/123" % slug}, **overrides)

        listing = [job("ACME"), job("acmecampus"), job("acmecampus"), job("old", terms=["Fall 2025"]),
                   job("hidden", is_visible=False), job("inactive", active=False)]
        boards = [{"name": "Acme", "ats": "greenhouse", "slug": "acme"}]
        result = discover.candidates(listing, boards, date(2026, 12, 13))
        self.assertEqual([r["slug"] for r in result], ["acmecampus"])
        self.assertEqual(len(result[0]["urls"]), 1)
        self.assertEqual(len(boards), 1)

    def test_a_board_that_repeats_one_already_read_is_not_suggested(self):
        listing = [{"company_name": "Jane Street", "active": True,
                    "url": "https://job-boards.greenhouse.io/janestreet/jobs/1"}]
        read = [{"name": "Jane Street", "ats": "janestreet", "slug": "janestreet"}]
        self.assertEqual(discover.candidates(listing, read, date(2026, 12, 13)), [])
        self.assertEqual(len(discover.candidates(listing, [], date(2026, 12, 13))), 1)

    @patch("builtins.print")
    @patch("tracker.http.get_json", return_value=[])
    def test_check_respects_configured_host(self, get, output):
        with patch("tracker.build.read_json", return_value=[
                {"name": "EU", "ats": "lever", "slug": "eu", "eu": True, "sectors": ["ai"]}]):
            self.assertEqual(cli.check("lever", "eu"), 0)
            self.assertTrue(get.call_args.args[0].startswith("https://api.eu.lever.co/"))
