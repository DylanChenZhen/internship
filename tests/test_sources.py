"""Reader boundaries: shortened pages, overlapping searches and bad responses."""

import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from tracker import build, http, sources


class Pages(unittest.TestCase):
    smart = {"name": "Lab", "ats": "smartrecruiters", "slug": "lab"}
    eightfold = {"name": "Lab", "ats": "eightfold", "slug": "lab",
                 "domain": "lab.example", "host": "jobs.lab.example"}

    @staticmethod
    def position(n):
        return {"id": n, "name": "AI Intern", "positionUrl": "/jobs/%d" % n}

    @patch("tracker.http.get_json")
    def test_smaller_pages_than_requested_and_total_only_on_page_one(self, get):
        get.side_effect = [
            {"totalFound": "4", "content": [self.position(1), self.position(2)]},
            {"content": [self.position(3)]},
            {"content": [self.position(4)]},
        ]
        postings, complete = sources.read(self.smart)
        self.assertTrue(complete)
        self.assertEqual(len(postings), 4)
        self.assertEqual([call.args[0].split("offset=")[1] for call in get.call_args_list], ["0", "2", "3"])

    @patch("tracker.http.get_json")
    def test_repeated_page_or_early_empty_is_incomplete(self, get):
        first = {"totalFound": 10, "content": [self.position(1)]}
        for last in [first, {"content": []}, {"error": "invalid response"}]:
            with self.subTest(last=last):
                get.side_effect = [first, last]
                result = build.fetch([self.smart])[0]
                self.assertFalse(result["complete"])
                self.assertIsNone(result["error"])
                self.assertIn("offset 1", result["warning"])
                self.assertEqual(len(result["postings"]), 1)

    @patch("tracker.http.get_json", side_effect=http.FetchError("HTTP 503", 503))
    def test_failure_before_any_data_counts_as_unread(self, get):
        result = build.fetch([self.smart])[0]
        self.assertIn("503", result["error"])
        self.assertFalse(result["complete"])

    @patch("tracker.sources.time.sleep")
    @patch("tracker.http.get_json")
    def test_throttling_after_page_one_keeps_the_page_and_stops(self, get, sleep):
        board = dict(self.eightfold, style="pcsx", queries=["intern", "new grad"])
        get.side_effect = [{"data": {"count": 2, "positions": [self.position(1)]}},
                           http.FetchError("HTTP 429", 429)]
        result = build.fetch([board])[0]
        self.assertEqual(get.call_count, 2)
        self.assertEqual(result["postings"][0]["url"], "https://jobs.lab.example/jobs/1")
        self.assertFalse(result["complete"])
        self.assertIn("429", result["warning"])
        sleep.assert_called_once_with(sources.PCSX_PACE)
        self.assertEqual(get.call_args.kwargs["retries"], 4)     # throttling needs longer than the default retries

    @patch("tracker.http.get_json")
    def test_a_duplicate_first_page_on_a_second_query_does_not_hide_page_two(self, get):
        board = dict(self.eightfold, queries=["intern", "new grad"])
        get.side_effect = [{"count": 1, "positions": [self.position(1)]},
                           {"count": 2, "positions": [self.position(1)]},
                           {"count": 2, "positions": [self.position(2)]}]
        postings, complete = sources.read(board)
        self.assertEqual([p["id"] for p in postings], ["eightfold:lab:1", "eightfold:lab:2"])
        self.assertIn("query=new%20grad", get.call_args.args[0])
        self.assertFalse(complete)

    @patch("tracker.http.get_json")
    def test_amazon_student_category_finds_more_than_intern_search(self, get):
        job = {"id_icims": "100", "title": "Software Engineer Intern"}
        grad = {"id_icims": "200", "title": "Software Dev Engineer",
                "primary_search_label": "studentprograms.team-jobs-for-grads"}
        get.side_effect = [{"hits": 1, "jobs": [job]}, {"hits": 2, "jobs": [job, grad]}]
        postings, complete = sources.read({"ats": "amazon", "slug": "amazon"})
        self.assertEqual([p["id"] for p in postings], ["amazon:amazon:100", "amazon:amazon:200"])
        self.assertEqual(postings[1]["hint"], "Entry level")
        self.assertIn("studentprograms", get.call_args.args[0])
        self.assertFalse(complete)


class Readers(unittest.TestCase):
    @patch("tracker.http.get_json")
    def test_greenhouse_does_not_silently_merge_missing_ids_or_report_bad_rows_as_complete(self, get):
        job = {"title": "Intern", "absolute_url": "https://example.org/1"}
        get.return_value = {"jobs": [job, dict(job, id=2), {"id": 3, "title": "Intern"}]}
        warnings = []
        board = {"ats": "greenhouse", "slug": "acme"}
        postings, complete = sources.read(board, warn=warnings.append)
        self.assertEqual([p["id"] for p in postings], ["greenhouse:acme:2"])
        self.assertFalse(complete)
        self.assertIn("2 postings", warnings[0])
        get.return_value = {"jobs": [job]}
        with self.assertRaises(http.FetchError):
            sources.read(board)
        get.return_value = {"jobs": [dict(job, id=2)], "meta": {"total": 2}}
        self.assertFalse(sources.read(board, warn=warnings.append)[1])

    @patch("tracker.http.get_json")
    def test_ashby_country_and_distinct_application_urls(self, get):
        job = {"title": "Intern", "location": "Scotts Valley",
               "address": {"postalAddress": {"addressCountry": "United States"}}}
        get.return_value = {"jobs": [dict(job, applyUrl="https://jobs.ashbyhq.com/acme/%d/application" % i)
                                     for i in [1, 2]]}
        board = {"name": "Acme", "ats": "ashby", "slug": "acme"}
        roles, _, _ = build.merge(build.fetch([board]), [], {}, "2026-12-13")
        self.assertEqual([r["id"] for r in roles], ["ashby:acme:1", "ashby:acme:2"])
        self.assertEqual(roles[0]["regions"], ["us"])

    @patch("tracker.http.get_json")
    def test_structured_experience_when_title_says_nothing_about_school(self, get):
        url = "https://example.org/1"
        get.side_effect = [
            {"offers": [{"id": 1, "title": "ML Engineer", "careers_url": url,
                         "employment_type_code": "internship", "location": "Waterloo, Canada"}]},
            {"jobs": [{"shortcode": "2", "title": "Software Engineer", "url": url,
                       "employment_type": "Full-time", "experience": "Entry level"}]},
        ]
        for ats, expected in (("recruitee", "intern"), ("workable", "newgrad")):
            board = {"name": "Acme", "ats": ats, "slug": "acme"}
            roles, _, _ = build.merge(build.fetch([board]), [], {}, "2026-12-13")
            self.assertEqual(roles[0]["kind"], expected)
            self.assertEqual(roles[0]["url"], url)


class Retries(unittest.TestCase):
    @patch("tracker.http.time.sleep")
    @patch("tracker.http.urllib.request.urlopen")
    def test_honor_retry_after_without_retrying_too_soon(self, open_url, sleep):
        url = "https://example.org"
        error = HTTPError(url, 429, "limit", {"Retry-After": "15"}, None)
        open_url.side_effect = [error, HTTPError(url, 429, "limit", {"Retry-After": "600"}, None)]
        with self.assertRaises(http.FetchError) as caught:
            http.request(url)
        self.assertEqual(caught.exception.status, 429)
        sleep.assert_called_once_with(15)
        self.assertEqual(open_url.call_count, 2)
