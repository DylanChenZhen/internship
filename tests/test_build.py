"""The daily merge: what counts as new, and what it takes to drop a role."""

import json
import os
import tempfile
import unittest
from datetime import date, timedelta

from tracker import build

ACME = {"name": "Acme", "ats": "greenhouse", "slug": "acme", "sectors": ["software"]}
KEY = "greenhouse:acme"
DAY = "2026-12-13"


def later(days):
    return (date.fromisoformat(DAY) + timedelta(days=days)).isoformat()


def posting(n, title="Software Engineer Intern", location="New York, NY", posted=None, board="acme"):
    return {"id": "greenhouse:%s:%d" % (board, n), "title": title, "location": location,
            "url": "https://example.com/%s/%d" % (board, n), "posted": posted}


def read(postings, board=ACME, error=None, complete=True):
    return {"board": board, "postings": postings, "complete": complete, "error": error, "seconds": 0.0}


def ids(roles):
    return sorted(r["id"].rsplit(":", 1)[1] for r in roles)


class Merge(unittest.TestCase):
    def seed(self, count=2):
        return build.merge([read([posting(n) for n in range(1, count + 1)])], [], {}, DAY)

    def test_a_first_read_is_not_news(self):
        roles, state, report = self.seed()
        self.assertEqual(ids(roles), ["1", "2"])
        self.assertEqual([r["first_seen"] for r in roles], [None, None])
        self.assertEqual(state["known"], [KEY])
        self.assertEqual(roles[0]["company"], "Acme")
        self.assertEqual(roles[0]["board"], KEY)
        self.assertEqual(report["added"], 2)

    def test_a_role_that_appears_later_is_news(self):
        roles, state, _ = self.seed()
        roles, state, report = build.merge([read([posting(1), posting(2), posting(3)])], roles, state, later(1))
        seen = {r["id"].rsplit(":", 1)[1]: r["first_seen"] for r in roles}
        self.assertEqual(seen, {"1": None, "2": None, "3": later(1)})
        self.assertEqual((report["added"], report["removed"]), (1, 0))
        # ...and it keeps the day it was first seen.
        roles, state, _ = build.merge([read([posting(1), posting(2), posting(3)])], roles, state, later(2))
        self.assertEqual({r["first_seen"] for r in roles}, {None, later(1)})

    def test_a_role_gone_from_a_board_read_in_full_is_dropped(self):
        roles, state, _ = self.seed()
        roles, state, report = build.merge([read([posting(1), posting(9, "Senior Engineer")])], roles, state, later(1))
        self.assertEqual(ids(roles), ["1"])
        self.assertEqual(report["removed"], 1)

    def test_an_unreadable_board_keeps_its_roles_for_a_week(self):
        roles, state, _ = self.seed()
        for days in range(1, build.FAIL_DAYS + 2):
            roles, state, report = build.merge([read([], error="HTTP 503")], roles, state, later(days))
            self.assertEqual(ids(roles), ["1", "2"], "day %d" % days)
            self.assertEqual(state["failing"][KEY]["since"], later(1))
            self.assertEqual(state["failing"][KEY]["runs"], days)
            self.assertEqual(report["unread"], 1)
        roles, state, report = build.merge([read([], error="HTTP 503")], roles, state, later(build.FAIL_DAYS + 2))
        self.assertEqual(roles, [])
        self.assertIn(KEY, state["failing"])          # still reported until it reads again

    def test_a_board_that_recovers_is_no_longer_failing(self):
        roles, state, _ = self.seed()
        roles, state, _ = build.merge([read([], error="HTTP 503")], roles, state, later(1))
        roles, state, _ = build.merge([read([posting(1), posting(2)])], roles, state, later(2))
        self.assertEqual(state["failing"], {})
        self.assertEqual([r["first_seen"] for r in roles], [None, None])     # nothing became news by failing

    def test_a_board_that_suddenly_lists_nothing_is_believed_the_next_day(self):
        roles, state, _ = self.seed(6)
        seniors = [posting(50, "Senior Engineer")]
        roles, state, report = build.merge([read(seniors)], roles, state, later(1))
        self.assertEqual(len(roles), 6)
        self.assertEqual(report["unread"], 0)          # it was read; it is only doubted
        self.assertIn("listed no student roles", state["failing"][KEY]["error"])
        roles, state, _ = build.merge([read(seniors)], roles, state, later(1))      # a second run the same day
        self.assertEqual(len(roles), 6)
        roles, state, _ = build.merge([read(seniors)], roles, state, later(2))
        self.assertEqual(roles, [])
        self.assertEqual(state["failing"], {})

    def test_a_small_board_may_simply_close_its_roles(self):
        roles, state, _ = self.seed(2)
        roles, state, _ = build.merge([read([posting(50, "Senior Engineer")])], roles, state, later(1))
        self.assertEqual(roles, [])
        # ...but a board with no postings at all is doubted first, however small.
        roles, state, _ = self.seed(2)
        roles, state, _ = build.merge([read([])], roles, state, later(1))
        self.assertEqual(len(roles), 2)

    def test_a_board_that_cannot_be_listed_in_full_gets_a_grace_period(self):
        roles, state, _ = build.merge([read([posting(1), posting(2)], complete=False)], [], {}, DAY)
        for days in range(1, build.PARTIAL_DAYS + 2):
            roles, state, _ = build.merge([read([posting(1)], complete=False)], roles, state, later(days))
            self.assertEqual(ids(roles), ["1", "2"], "day %d" % days)
        self.assertEqual([r.get("missed") for r in roles], [None, later(1)])
        roles, state, _ = build.merge([read([posting(1)], complete=False)], roles, state, later(build.PARTIAL_DAYS + 2))
        self.assertEqual(ids(roles), ["1"])

    def test_a_role_seen_again_is_no_longer_missed(self):
        roles, state, _ = build.merge([read([posting(1), posting(2)], complete=False)], [], {}, DAY)
        roles, state, _ = build.merge([read([posting(1)], complete=False)], roles, state, later(1))
        roles, state, _ = build.merge([read([posting(1), posting(2)], complete=False)], roles, state, later(2))
        self.assertEqual([r.get("missed") for r in roles], [None, None])

    def test_new_rules_are_not_news(self):
        roles, state, _ = build.merge([read([posting(1)])], [], {}, DAY, rules="a")
        self.assertEqual(state["rules"], "a")
        roles, state, _ = build.merge([read([posting(1), posting(2)])], roles, state, later(1), rules="b")
        self.assertEqual([r["first_seen"] for r in roles], [None, None])
        self.assertEqual(state["rules"], "b")
        roles, state, _ = build.merge([read([posting(1), posting(2), posting(3)])], roles, state, later(2), rules="b")
        self.assertEqual([r["first_seen"] for r in roles], [None, None, later(2)])

    def test_a_board_added_later_is_not_news_either(self):
        roles, state, _ = self.seed()
        beta = dict(ACME, name="Beta", slug="beta")
        roles, state, _ = build.merge([read([posting(1), posting(2)]), read([posting(1, board="beta")], board=beta)],
                                      roles, state, later(1))
        self.assertEqual([r["first_seen"] for r in roles], [None, None, None])
        self.assertEqual(state["known"], ["greenhouse:acme", "greenhouse:beta"])

    def test_a_board_taken_out_of_the_registry_takes_its_roles_with_it(self):
        roles, state, _ = self.seed()
        beta = dict(ACME, name="Beta", slug="beta")
        roles, state, _ = build.merge([read([posting(1, board="beta")], board=beta)], roles, state, later(1))
        self.assertEqual([r["company"] for r in roles], ["Beta"])
        self.assertEqual(state["known"], ["greenhouse:beta"])

    def test_one_role_listed_once_per_city_is_one_role(self):
        twice = [posting(1, location="New York, NY"), posting(1, location="London, UK")]
        roles, _, _ = build.merge([read(twice)], [], {}, DAY)
        self.assertEqual(len(roles), 1)
        self.assertEqual(roles[0]["location"], "New York, NY; London, UK")
        self.assertEqual(roles[0]["regions"], ["us", "europe"])

    def test_a_vague_location_takes_the_boards_usual_region(self):
        postings = [posting(n, "Senior Engineer", "Hawthorne, CA") for n in range(1, 9)]
        postings.append(posting(20, "Avionics Intern", "Flexible - Any Site"))
        roles, _, _ = build.merge([read(postings)], [], {}, DAY)
        self.assertEqual(roles[0]["regions"], ["us"])

    def test_what_was_set_aside_is_counted(self):
        postings = [posting(1), posting(2, "Senior Engineer"), posting(3, "Marketing Intern"), posting(4, "Engineer")]
        _, _, report = build.merge([read(postings)], [], {}, DAY)
        self.assertEqual(dict(report["reasons"]), {"senior": 1, "business": 1, "experienced": 1})
        self.assertEqual(report["postings"], 4)


class BoardLinks(unittest.TestCase):
    def test_a_board_links_to_the_page_people_can_open(self):
        self.assertEqual(build.board_url(ACME), "https://job-boards.greenhouse.io/acme")
        self.assertEqual(build.board_url({"ats": "lever", "slug": "acme"}), "https://jobs.lever.co/acme")
        # Lever keeps its European customers on another host; the usual address answers 404 for them.
        self.assertEqual(build.board_url({"ats": "lever", "slug": "acme", "eu": True}), "https://jobs.eu.lever.co/acme")


class SiteRows(unittest.TestCase):
    def role(self, n, title, location, **more):
        base = {"id": "greenhouse:acme:%d" % n, "company": "Acme", "title": title, "kind": "intern",
                "fields": ["software"], "terms": ["Summer 2027"], "regions": ["us"], "location": location,
                "url": "https://example.com/%d" % n, "posted": None, "first_seen": None}
        base.update(more)
        return base

    def test_one_title_in_three_cities_is_one_row(self):
        rows = build.site_roles([
            self.role(1, "Software Engineer Intern", "New York, NY", posted="2026-12-01"),
            self.role(2, "Software Engineer Intern", "Austin, TX", posted="2026-12-05", first_seen="2026-12-06"),
            self.role(3, "Software Engineer Intern", "London, UK", regions=["europe"], terms=["Fall 2027"]),
        ])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual([place for place, _ in row["l"]], ["Austin, TX", "London, UK", "New York, NY"])
        self.assertEqual(row["r"], ["us", "europe"])
        self.assertEqual(row["m"], ["Summer 2027", "Fall 2027"])
        self.assertEqual((row["p"], row["n"]), ("2026-12-05", "2026-12-06"))

    def test_newest_first(self):
        rows = build.site_roles([
            self.role(1, "Old Intern", "New York, NY", posted="2026-10-01"),
            self.role(2, "Undated Intern", "New York, NY"),
            self.role(3, "Reopened Intern", "New York, NY", posted="2026-06-01", first_seen="2026-12-12"),
            self.role(4, "Fresh Intern", "New York, NY", posted="2026-12-10"),
        ])
        self.assertEqual([r["t"] for r in rows], ["Reopened Intern", "Fresh Intern", "Old Intern", "Undated Intern"])
        self.assertNotIn("p", rows[3])

    def test_optional_facts_travel(self):
        rows = build.site_roles([self.role(1, "PhD Intern", "Remote", degree=["phd"], remote=True, coop=True,
                                           pay="$50/hr", years=["junior"])])
        self.assertEqual((rows[0]["g"], rows[0]["w"], rows[0]["o"], rows[0]["$"], rows[0]["y"]),
                         (["phd"], 1, 1, "$50/hr", ["junior"]))


class Update(unittest.TestCase):
    """The whole run, with the network replaced by canned boards."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.data, self.site, self.dist = (os.path.join(root, d) for d in ("data", "site", "dist"))
        os.makedirs(self.data)
        os.makedirs(self.site)
        with open(os.path.join(self.site, "index.html"), "w") as fh:
            fh.write("<!doctype html>")
        self.boards = [dict(ACME, name="Co %d" % n, slug="co%d" % n) for n in range(4)]
        self.write("companies.json", self.boards)
        self.write("programs.json", [{
            "id": "p1", "name": "Summer Program", "org": "Lab", "track": "research", "fields": ["ai"],
            "years": ["any"], "url": "https://example.org/", "deadline": "2027-01-15", "dates_status": "announced",
            "verified_at": DAY, "evidence": "not for the site"}])
        self.write("direct.json", [{"name": "Elsewhere", "url": "https://example.com/careers", "sector": "ai"}])
        self.saved = (build.DATA, build.SITE, build.fetch, build.refresh_programs)
        build.DATA, build.SITE = self.data, self.site
        build.refresh_programs = lambda today: None
        self.serve(lambda board: read([posting(n, board=board["slug"]) for n in range(60)], board=board))

    def tearDown(self):
        build.DATA, build.SITE, build.fetch, build.refresh_programs = self.saved
        self.tmp.cleanup()

    def write(self, name, value):
        with open(os.path.join(self.data, name), "w") as fh:
            json.dump(value, fh)

    def load(self, name):
        with open(os.path.join(self.data, name)) as fh:
            return fh.read()

    def serve(self, answer):
        build.fetch = lambda boards: [answer(board) for board in boards]

    def test_a_run_writes_the_state_and_the_site(self):
        summary = build.update(self.dist, today=DAY)
        self.assertIn("**4** open student roles (240 postings) at 4 of 4 companies", summary)
        self.assertEqual(len(json.loads(self.load("roles.json"))), 240)
        self.assertEqual(self.load("history.csv").splitlines()[1].split(",")[:4], [DAY, "240", "240", "0"])
        self.assertTrue(os.path.exists(os.path.join(self.dist, "index.html")))
        with open(os.path.join(self.dist, "data.json")) as fh:
            data = json.load(fh)
        self.assertEqual(data["today"], DAY)
        self.assertEqual(data["stats"]["roles"], 4)                # sixty postings of one title per company
        self.assertEqual(data["stats"]["postings"], 240)
        self.assertEqual(data["companies"]["Co 1"]["n"], 1)
        self.assertEqual(data["companies"]["Co 1"]["u"], "https://job-boards.greenhouse.io/co1")
        self.assertEqual(data["programs"][0]["status"], "open")
        self.assertNotIn("evidence", data["programs"][0])          # provenance stays in the repository
        self.assertEqual(data["direct"][0]["name"], "Elsewhere")

    def test_a_second_run_the_same_day_keeps_one_history_line(self):
        build.update(self.dist, today=DAY)
        build.update(self.dist, today=DAY)
        lines = self.load("history.csv").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1].split(",")[:4], [DAY, "240", "240", "0"])     # what the first run added still counts

    def test_a_collapse_is_refused_and_nothing_is_written(self):
        build.update(self.dist, today=DAY)
        before = self.load("roles.json"), self.load("boards.json"), self.load("history.csv")
        self.serve(lambda board: read([posting(n, board=board["slug"]) for n in range(3)], board=board))
        with self.assertRaises(build.Refused):
            build.update(self.dist, today=later(1))
        self.assertEqual(before, (self.load("roles.json"), self.load("boards.json"), self.load("history.csv")))
        build.update(self.dist, force=True, today=later(1))          # unless it is known to be real
        self.assertEqual(len(json.loads(self.load("roles.json"))), 12)

    def test_an_outage_is_refused(self):
        build.update(self.dist, today=DAY)
        before = self.load("roles.json")
        self.serve(lambda board: read([], board=board, error="URLError: no network"))
        with self.assertRaises(build.Refused):
            build.update(self.dist, today=later(1))
        self.assertEqual(before, self.load("roles.json"))

    def test_the_site_can_be_rebuilt_without_the_network(self):
        build.update(self.dist, today=DAY)
        build.fetch = None
        message = build.rebuild(self.dist, today=later(40))
        self.assertIn("4 roles", message)
        with open(os.path.join(self.dist, "data.json")) as fh:
            self.assertEqual(json.load(fh)["programs"][0]["status"], "closed")     # the deadline has passed


if __name__ == "__main__":
    unittest.main()
