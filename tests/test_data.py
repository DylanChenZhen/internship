"""The hand-edited files: a typo in one of them should fail here, not on the live site."""

import json
import os
import re
import unittest

from tracker import build, classify, programs, sources

ROOT = build.ROOT
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load(name):
    with open(os.path.join(ROOT, "data", name), encoding="utf-8") as fh:
        return json.load(fh)


class Registry(unittest.TestCase):
    boards = load("companies.json")

    def test_every_board_can_be_read_and_placed(self):
        for board in self.boards:
            with self.subTest(board=board.get("name")):
                self.assertTrue(board["name"].strip())
                self.assertIn(board["ats"], sources.READERS)
                self.assertTrue(board["slug"])
                self.assertTrue(board["sectors"], "needs at least one sector")
                for sector in board["sectors"]:
                    self.assertIn(sector, classify.SECTORS)
                self.assertTrue(build.board_url(board).startswith("https://"))
                if board["ats"] == "eightfold":
                    self.assertTrue(board.get("host") and board.get("domain"))

    def test_no_board_is_listed_twice(self):
        keys = [sources.board_key(b) for b in self.boards]
        self.assertEqual(sorted(keys), sorted(set(keys)))

    def test_one_company_keeps_one_set_of_sectors(self):
        seen = {}
        for board in self.boards:
            self.assertEqual(seen.setdefault(board["name"], board["sectors"]), board["sectors"], board["name"])


class Programs(unittest.TestCase):
    listing = load("programs.json")

    def test_ids_are_unique(self):
        ids = [p["id"] for p in self.listing]
        self.assertEqual(sorted(ids), sorted(set(ids)))
        for pid in ids:
            self.assertRegex(pid, r"^[a-z0-9][a-z0-9-]*$")

    def test_every_program_is_complete(self):
        for p in self.listing:
            with self.subTest(program=p.get("id")):
                for key in ("name", "org", "summary", "verified_at"):
                    self.assertTrue(p.get(key), key)
                self.assertIn(p["track"], programs.TRACKS)
                self.assertIn(p["dates_status"], programs.DATE_STATES)
                self.assertTrue(p["years"])
                for year in p["years"]:
                    self.assertIn(year, programs.YEARS)
                for field in p.get("fields") or []:
                    self.assertIn(field, classify.FIELDS)
                for key in ("url", "apply_url"):
                    if p.get(key):
                        self.assertRegex(p[key], r"^https://[^\s]+$")
                self.assertTrue(p.get("url"))
                for key in ("opens", "deadline", "verified_at"):
                    if p.get(key):
                        self.assertRegex(p[key], DATE)
                if p.get("opens") and p.get("deadline"):
                    self.assertLessEqual(p["opens"], p["deadline"])
                if "secondhand" in p:              # only ever set, and the note must say where the details came from
                    self.assertIs(p["secondhand"], True)
                    self.assertTrue(p.get("note"))
                self.assertIn(programs.status(p, p["verified_at"]), programs.STATUSES)


    def test_text_is_whole(self):
        # A note cut off mid-sentence usually loses the caveat it was written for.
        for p in self.listing:
            for key in ("note", "summary"):
                text = (p.get(key) or "").strip()
                if not text:
                    continue
                with self.subTest(program=p["id"], field=key):
                    self.assertEqual(text.count("("), text.count(")"), "unbalanced brackets")
                    self.assertRegex(text, r"[.!?)'\"\u201d]$", "does not end on a full stop")
                    self.assertNotRegex(text, r"\b(?:e\.g|i\.e|U\.S|a\.m|p\.m)\.$", "ends on an abbreviation")
                    self.assertNotRegex(text, r"(?i)before publishing|this session|webfetch", "a note to ourselves, not to the reader")
                    self.assertNotRegex(text, r"\.\.\. [A-Z]", "a sentence was dropped after an ellipsis")


class Direct(unittest.TestCase):
    def test_entries(self):
        tracked = {b["name"].lower() for b in load("companies.json")}
        names = []
        for entry in load("direct.json"):
            with self.subTest(entry=entry.get("name")):
                self.assertRegex(entry["url"], r"^https://[^\s]+$")
                self.assertIn(entry["sector"], classify.SECTORS)
                self.assertNotIn(entry["name"].lower(), tracked, "already read automatically")
                self.assertNotIn("myworkdayjobs", entry["url"])
                names.append(entry["name"])
        self.assertEqual(len(names), len(set(names)))


class Site(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, "site", name), encoding="utf-8") as fh:
            return fh.read()

    def test_the_page_only_uses_paths_that_work_under_a_project_site(self):
        """GitHub Pages serves this at /<repository>/, so nothing may start at the domain root."""
        page = self.read("index.html")
        refs = re.findall(r'(?:href|src)="([^"]+)"', page)
        self.assertTrue(refs)
        for ref in refs:
            if ref.startswith(("https://", "#")) or ref == "data.json":      # data.json is written by the build
                continue
            self.assertFalse(ref.startswith("/"), ref)
            self.assertTrue(os.path.exists(os.path.join(ROOT, "site", ref)), ref)
        for ref in re.findall(r'url\("([^"]+)"\)', self.read("styles.css")):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "site", ref)), ref)
        self.assertIn('fetch("data.json"', self.read("app.js"))

    def test_nothing_is_loaded_from_another_site(self):
        page = self.read("index.html")
        self.assertEqual(re.findall(r'<(?:script|link|img)[^>]+(?:src|href)="https?://[^"]+"', page), [])
        self.assertNotIn("@import", self.read("styles.css"))

    def test_every_category_has_a_label(self):
        script = self.read("app.js")
        for name in classify.FIELDS + classify.SECTORS + classify.KINDS:
            if name in build.LEFT_OUT:          # classified, but never shown
                self.assertNotRegex(script, r'[\s{"]%s"?: "' % re.escape(name), name)
                continue
            self.assertRegex(script, r'[\s{"]%s"?: "' % re.escape(name), name)
        for name in programs.YEARS[:-1] + programs.STATUSES:
            self.assertRegex(script, r'[\s{"]%s"?: "' % re.escape(name), name)

    def test_data_is_written_as_text_never_as_markup(self):
        script = self.read("app.js")
        for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(risky, script)


if __name__ == "__main__":
    unittest.main()
