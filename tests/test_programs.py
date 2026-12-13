"""Programs: when one counts as open, and reading Jane Street's own feed."""

import unittest

from tracker import http, programs

TODAY = "2026-12-13"

PAGE = """
<a href="/join-jane-street/programs-and-events/insight/" class="insight">
  <div class="program-card hidden"><h3 class="program-title">INSIGHT</h3>
  <p class="status">ACCEPTING APPLICATIONS</p>
  <p class="description">First- and second-year students learn about trading &amp; technology.</p></div></a>
<a href="/join-jane-street/programs-and-events/in-focus/" class="in-focus">
  <div class="program-card"><h3 class="program-title">IN FOCUS</h3>
  <p class="status">ACCEPTING APPLICATIONS</p>
  <p class="description">A program for students in their penultimate year.</p></div></a>
<a href="/join-jane-street/programs-and-events/visiting-researcher/" class="visiting-researcher">
  <div class="program-card"><h3 class="program-title">Visiting Researcher</h3>
  <p class="description">PhD students spend a term with our research group.</p></div></a>
<a href="/join-jane-street/programs-and-events/preview/" class="preview">
  <div class="program-card"><h3 class="program-title">Preview</h3>
  <p class="description">A look at life here.</p></div></a>
"""
FEED = [
    {"name": "INSIGHT", "sessions": [
        {"office": "NYC", "dates": "March 1st - 3rd, 2027", "deadline": "2027-01-31T23:59:00-05:00"},
        {"office": "LDN", "dates": "February 2nd - 4th, 2027", "deadline": "2027-01-03T23:59:00+00:00"},
        {"office": "HKG", "dates": "", "deadline": ""}]},
    {"name": "IN FOCUS", "sessions": [{"office": "NYC", "dates": "January 2026", "deadline": "2025-10-25T23:59:00-04:00"}]},
    {"name": "Visiting Researcher", "sessions": [{"office": "NYC-LDN-HKG", "dates": "", "deadline": "2099-12-31T00:00:00Z"}]},
    "not a program",
]


class Status(unittest.TestCase):
    CASES = [
        ({"dates_status": "announced", "deadline": "2027-01-15"}, "open"),
        ({"dates_status": "announced", "deadline": TODAY}, "open"),               # the last day still counts
        ({"dates_status": "announced", "deadline": "2026-12-12"}, "closed"),
        ({"dates_status": "announced", "opens": "2026-12-17", "deadline": "2027-02-01"}, "upcoming"),
        ({"dates_status": "announced", "opens": "2026-12-17"}, "upcoming"),
        ({"dates_status": "announced", "opens": "2026-08-01"}, "open"),           # open, with no deadline given
        ({"dates_status": "announced"}, "open"),
        ({"dates_status": "rolling"}, "rolling"),
        ({"dates_status": "announced", "rolling": True, "deadline": "2027-01-04"}, "open"),   # a date beats "rolling"
        ({"dates_status": "not_yet_announced", "deadline": "2026-02-01"}, "tba"),
        ({"dates_status": "closed_for_cycle", "deadline": "2027-02-01"}, "closed"),
    ]

    def test_curated(self):
        for program, expected in self.CASES:
            with self.subTest(program=program):
                self.assertEqual(programs.status(dict(program, verified_at="2026-12-12"), TODAY), expected)

    def test_a_hand_check_with_no_date_behind_it_expires(self):
        def on(day, **program):
            return programs.status(dict(program, verified_at="2026-12-12"), day)
        # Open with no deadline, and "not announced yet": trusted for 60 days.
        for state in ({"dates_status": "announced"}, {"dates_status": "announced", "opens": "2026-08-01"}):
            self.assertEqual(on("2027-02-10", **state), "open")
            self.assertEqual(on("2027-02-11", **state), "unconfirmed")
        self.assertEqual(on("2027-02-10", dates_status="not_yet_announced"), "tba")
        self.assertEqual(on("2027-02-11", dates_status="not_yet_announced"), "unconfirmed")
        # Open all year, and closed: trusted for 240 days.
        self.assertEqual(on("2027-08-09", dates_status="rolling"), "rolling")
        self.assertEqual(on("2027-08-10", dates_status="rolling"), "unconfirmed")
        self.assertEqual(on("2027-08-09", dates_status="closed_for_cycle"), "closed")
        self.assertEqual(on("2027-08-10", dates_status="closed_for_cycle"), "unconfirmed")
        # A stated deadline is evidence in itself, until the next cycle is likely to be out.
        dated = {"dates_status": "announced", "deadline": "2027-03-01"}
        self.assertEqual(on("2027-03-01", **dated), "open")
        self.assertEqual(on("2027-03-02", **dated), "closed")
        self.assertEqual(on("2027-10-27", **dated), "closed")
        self.assertEqual(on("2027-10-28", **dated), "unconfirmed")
        # An opening day that has not come yet needs no fresh check; once it passes, the clock starts there.
        later = {"dates_status": "announced", "opens": "2027-06-01"}
        self.assertEqual(on("2027-05-31", **later), "upcoming")
        self.assertEqual(on("2027-07-31", **later), "open")
        self.assertEqual(on("2027-08-01", **later), "unconfirmed")

    def test_an_entry_never_checked_is_never_shown_as_fact(self):
        self.assertEqual(programs.status({"dates_status": "announced"}, TODAY), "unconfirmed")
        self.assertEqual(programs.status({"dates_status": "rolling"}, TODAY), "unconfirmed")

    def test_live(self):
        def live(*deadlines, **more):
            return dict({"live": True, "sessions": [{"deadline": d, "where": "X", "dates": None} for d in deadlines]},
                        **more)
        self.assertEqual(programs.status(live("2026-11-01", "2027-01-03"), TODAY), "open")
        self.assertEqual(programs.status(live("2026-11-01"), TODAY), "closed")
        self.assertEqual(programs.status(live(None, rolling=True), TODAY), "rolling")
        self.assertEqual(programs.status(live(), TODAY), "tba")


class Prepare(unittest.TestCase):
    def test_order_and_what_is_published(self):
        listing = [
            {"id": "c", "name": "Closed", "org": "Z", "track": "research", "dates_status": "closed_for_cycle"},
            {"id": "b", "name": "Later", "org": "B", "track": "research", "dates_status": "announced",
             "deadline": "2027-03-01", "evidence": "a quote", "source_urls": ["https://example.org"]},
            {"id": "n", "name": "No date", "org": "A", "track": "startup", "dates_status": "announced"},
            {"id": "a", "name": "Sooner", "org": "Y", "track": "insight", "dates_status": "announced",
             "deadline": "2027-01-02", "note": ""},
            {"id": "u", "name": "Soon", "org": "C", "track": "insight", "dates_status": "announced",
             "opens": "2027-01-10", "deadline": "2027-02-01"},
            {"id": "r", "name": "Rolling", "org": "D", "track": "startup", "dates_status": "rolling"},
            {"id": "t", "name": "Unannounced", "org": "E", "track": "startup", "dates_status": "not_yet_announced"},
        ]
        listing.append({"id": "s", "name": "Stale", "org": "F", "track": "startup", "dates_status": "announced",
                        "verified_at": "2026-06-01"})
        listing = [dict(entry, verified_at=entry.get("verified_at", "2026-12-12")) for entry in listing]
        rows = programs.prepare(listing, TODAY)
        self.assertEqual([r["id"] for r in rows], ["a", "b", "n", "u", "r", "t", "s", "c"])
        self.assertEqual([r["status"] for r in rows],
                         ["open", "open", "open", "upcoming", "rolling", "tba", "unconfirmed", "closed"])
        self.assertNotIn("evidence", rows[1])
        self.assertNotIn("source_urls", rows[1])
        self.assertNotIn("note", rows[0])              # empty values are left out

    def test_a_secondhand_entry_says_so_on_the_page(self):
        # Details read from other sources, when the official page refused to be read, must not look checked.
        listing = [{"id": "x", "name": "X", "org": "X", "track": "insight", "dates_status": "announced",
                    "deadline": "2027-02-09", "verified_at": "2026-12-13", "secondhand": True},
                   {"id": "y", "name": "Y", "org": "Y", "track": "insight", "dates_status": "announced",
                    "deadline": "2027-02-09", "verified_at": "2026-12-13"}]
        rows = {r["id"]: r for r in programs.prepare(listing, TODAY)}
        self.assertIs(rows["x"]["secondhand"], True)
        self.assertNotIn("secondhand", rows["y"])

    def test_a_live_program_shows_only_sessions_still_open(self):
        program = {"id": "j", "name": "INSIGHT", "org": "Jane Street", "track": "insight", "live": True,
                   "verified_at": "2026-12-12", "sessions": [
                       {"where": "London", "dates": "Feb", "deadline": "2026-12-01"},
                       {"where": "New York", "dates": "Mar", "deadline": "2027-01-31"},
                       {"where": "Hong Kong", "dates": "Mar", "deadline": "2027-01-03"}]}
        row = programs.prepare([program], TODAY)[0]
        self.assertEqual([s["where"] for s in row["sessions"]], ["New York", "Hong Kong"])
        self.assertEqual(row["deadline"], "2027-01-03")
        self.assertEqual(row["location"], "Hong Kong, New York")
        self.assertEqual(row["verified_at"], "2026-12-12")          # the day the feed was last read
        self.assertEqual(row["status"], "open")


class JaneStreet(unittest.TestCase):
    def setUp(self):
        self.saved = (http.get_text, http.get_json)
        http.get_text = lambda url, **kw: PAGE
        http.get_json = lambda url, **kw: FEED

    def tearDown(self):
        http.get_text, http.get_json = self.saved

    def test_cards_and_sessions(self):
        found = {p["name"]: p for p in programs.janestreet()}
        self.assertEqual(sorted(found), ["IN FOCUS", "INSIGHT", "Preview", "Visiting Researcher"])
        insight = found["INSIGHT"]
        self.assertEqual(insight["id"], "jane-street-insight")
        self.assertEqual(insight["url"], "https://www.janestreet.com/join-jane-street/programs-and-events/insight/")
        self.assertEqual(insight["summary"], "First- and second-year students learn about trading & technology.")
        self.assertEqual(insight["years"], ["first-year", "sophomore"])
        self.assertEqual(insight["track"], "insight")
        # Soonest deadline first; a session with no deadline in the feed is a retired one.
        self.assertEqual(insight["sessions"], [
            {"where": "London", "dates": "February 2nd - 4th, 2027", "deadline": "2027-01-03"},
            {"where": "New York", "dates": "March 1st - 3rd, 2027", "deadline": "2027-01-31"}])
        self.assertEqual(found["IN FOCUS"]["years"], ["junior"])
        self.assertEqual(found["Preview"]["sessions"], [])

    def test_the_badge_on_the_page_is_never_trusted(self):
        """Every card carries "ACCEPTING APPLICATIONS" in its markup; only the deadlines say what is open."""
        rows = {r["name"]: r for r in programs.prepare(programs.janestreet(), TODAY)}
        self.assertEqual(rows["INSIGHT"]["status"], "open")
        self.assertEqual(rows["IN FOCUS"]["status"], "closed")
        self.assertEqual(rows["Preview"]["status"], "tba")

    def test_an_always_open_program(self):
        researcher = {p["name"]: p for p in programs.janestreet()}["Visiting Researcher"]
        self.assertTrue(researcher["rolling"])
        self.assertEqual(researcher["track"], "research")
        self.assertEqual(researcher["sessions"], [{"where": "New York / London / Hong Kong", "dates": None, "deadline": None}])
        self.assertEqual(programs.status(researcher, TODAY), "rolling")

    def test_a_changed_page_is_an_error_not_an_empty_list(self):
        http.get_text = lambda url, **kw: "<html><body>Redesigned.</body></html>"
        with self.assertRaises(http.FetchError):
            programs.janestreet()

    def test_matching_survives_card_layout_and_name_changes(self):
        http.get_text = lambda *a, **kw: """
          <a data-x="1" href='https://www.janestreet.com/join-jane-street/programs-and-events/insight/?ref=a'>
            <section class='hidden program-card'>
              <h2 class='new program-title'>Insight</h2>
              <p class='description extra'>Research <b>and</b> trading.</p>
            </section>
          </a>"""
        http.get_json = lambda *a, **kw: FEED + [
            {"name": " INSIGHT ", "sessions": [
                FEED[0]["sessions"][0], {"office": "OFF-SITE", "deadline": "2027-01-08"}]}]
        row = next(p for p in programs.janestreet(TODAY) if p["id"] == "jane-street-insight")
        self.assertEqual(row["summary"], "Research and trading.")
        self.assertEqual([s["where"] for s in row["sessions"]], ["London", "Virtual", "New York"])
        self.assertTrue(row["url"].endswith("/insight/"))

    def test_feed_only_sessions_need_an_active_deadline(self):
        http.get_json = lambda *a, **kw: FEED + [
            {"name": "New Event", "sessions": [{"deadline": TODAY}]},
            {"name": "Retired", "sessions": [{"deadline": ""}]},
            {"name": "Old Event", "sessions": [{"deadline": "2025-01-01"}]}]
        found = {p["name"]: p for p in programs.janestreet(TODAY)}
        self.assertNotIn("Retired", found)
        self.assertNotIn("Old Event", found)
        self.assertEqual(found["New Event"]["url"], programs.JS_PAGE)
        self.assertIsNone(found["New Event"]["apply_url"])

    def test_malformed_or_empty_feed_cannot_erase_deadlines(self):
        for feed in ([], {"error": "temporarily unavailable"},
                     [{"name": "AMP", "sessions": [{"deadline": "2027-02-30"}]}]):
            with self.subTest(feed=feed):
                http.get_json = lambda *a, **kw: feed
                with self.assertRaises(http.FetchError):
                    programs.janestreet(TODAY)


class Years(unittest.TestCase):
    def test_years_from_a_description(self):
        self.assertEqual(programs.years_from("For first- and second-year students."), ["first-year", "sophomore"])
        self.assertEqual(programs.years_from("High school seniors and freshmen"), ["hs", "first-year"])
        self.assertEqual(programs.years_from("PhD students in any field"), ["grad"])
        self.assertEqual(programs.years_from("Everyone is welcome"), ["any"])
        self.assertEqual(programs.years_from("Undergraduate students"),
                         ["first-year", "sophomore", "junior", "senior"])
        self.assertEqual(programs.years_from("Undergraduates and graduate students"),
                         ["first-year", "sophomore", "junior", "senior", "grad"])


if __name__ == "__main__":
    unittest.main()
