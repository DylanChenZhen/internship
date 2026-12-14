# Opportunities

Internships, new-grad roles, discovery programs, startup programs, research
programs and campus programs in AI, engineering, neurotech and quant, on one
page that rebuilds itself every morning.

**Live site: https://dylanchenzhen.github.io/internship/**

## What is on it

| Section | What it holds | Where it comes from |
|---|---|---|
| Jobs | About 490 internships, co-ops, new-grad roles and company fellowships posted in the last 14 days, and about 150 more open all year under a filter of their own, from the 635 companies read (about 200 of them have one listed) | Read every day from each employer's own job board |
| Discovery programs | Short programs firms run to meet students early: Jane Street FTTP and INSIGHT, Optiver FutureFocus, SIG Discovery and others | Jane Street's are read daily from its site; the rest are checked by hand |
| Startup programs | Fellowships, grants, accelerators, student venture funds | Checked by hand |
| Research | Summer research programs, lab internships, research fellowships (AI and CS labs, neuroscience, national labs, NASA, CERN) | Checked by hand |
| Campus & community | Campus ambassador and student-leader programs (Grok, Claude, OpenAI, Microsoft and others), student developer communities, scholarships, awards and hackathons | Checked by hand |
| Companies | Every company read, by industry, plus a list of employers to check yourself | `data/companies.json`, `data/direct.json` |

### How jobs are sorted

Each role gets several independent labels, so "AI internships at robotics
companies in the US for Summer 2027" is four clicks:

- **Type**: internship (co-ops, working students and thesis projects included), new grad, fellowship, program.
- **Field**, what the work is: AI & ML, software, quant & trading, hardware & embedded, robotics & controls,
  mechanical & aerospace, science & neuro, data, general. A role can carry up to three:
  "Software Engineer Intern, Machine Learning" is both AI and software.
- **Industry**, what the company does: AI, neurotech, biotech & health, robotics, autonomy & vehicles,
  space & aviation, defense, chips & hardware, energy & climate, trading firms & funds, big tech, software.
- **Term**, as the posting states it. A season with no year is taken to be the next one. Most postings state no
  term at all, so picking a term also picks "Not stated" and that year with no season; switch those off to see
  only the roles that name the term.
- **Where**: United States, Canada, Europe, Asia-Pacific, elsewhere, remote.
- **Degree**: whether the title asks for a PhD, a master's or an MBA.
- **Listed**: posted in the last week, or open all year. Roles kept past two weeks only because they take
  people all year are listed only when "Open all year" is picked, so they don't bury the new ones.

Sales, marketing, recruiting and similar roles are left out, as are senior
roles, technician and trade jobs, and "general application" forms. Product and
design roles are classified but not shown: one that is only product or design
is left off the site, and one that is also, say, software keeps its other labels.

Competitive roles fill fast, so an internship or new-grad posting leaves the
site 14 days after its posting date, unless it is open all year: it says so
("year-round", a general application, three or more seasons), or it has been
up for more than a year without naming a term that has already come round,
as with Palantir's standing internship postings. Fellowships and programs run
to their own deadlines, and a posting with no date cannot be aged, so those
stay. The tracker keeps following every open posting in `data/roles.json`;
only the site leaves the older ones out.

Programs are grouped by what you can do about them today: taking
applications (soonest deadline first), opening soon, open all year, dates not
announced yet, not confirmed recently, closed for this cycle.

## How it works

```
data/companies.json ──► read 647 boards ──► keep student roles ──► merge with yesterday ──► dist/
   (the registry)        (16 at a time)       (tracker/classify.py)   (data/roles.json)      site + data.json
```

1. **Read.** `tracker/sources.py` asks each board's public JSON feed for its postings: Greenhouse, Lever, Ashby,
   SmartRecruiters, Rippling, Workable, Recruitee, Gem and Pinpoint boards, plus Amazon, Microsoft, Netflix and Jane Street.
   One request returns a whole board in most cases: about 600 requests and 50,000 postings in two to three minutes.
2. **Classify.** `tracker/classify.py` decides from the title, and from the board's own employment-type field when
   there is one, whether a posting is for students, and labels it. The rules are written against real titles; the
   awkward ones are pinned in `tests/test_classify.py`.
3. **Merge.** `tracker/build.py` folds today's postings into `data/roles.json`, which remembers the day each role
   was first seen. `data/history.csv` keeps one line a day: roles open, added, removed, boards failing.
4. **Publish.** The page in `site/` is copied to `dist/` next to one `data.json`, leaving out postings up more
   than 14 days that are not open all year, and product and design roles (see above). The browser filters it locally;
   there is no server and no framework. `.github/workflows/update.yml` runs all of this, commits the changed
   data files and deploys `dist/` to GitHub Pages.
5. **Start.** The workflow is started from outside every morning at 6:07 New York time, through its manual
   trigger. A Claude scheduled task makes the one API call (`POST .../actions/workflows/update.yml/dispatches`),
   waits for the run, and checks that it succeeded, that the site deployed and that `data/history.csv` has the
   day's line; if any of that fails, it emails the owner. The task lives in the owner's Claude account, not in
   this repository; anything that can make that
   call can take its place. The workflow's own cron (10:23 UTC) is kept only as a backup, because GitHub does
   not start scheduled runs on time: here the slot passed with no run for hours, and another public repository's
   daily schedule started 9 to 17 hours late all that week (December 2026). A late run is a second run of the
   day, which is harmless.

The code uses only the Python standard library (3.9 or newer), so the workflow installs nothing.

### What keeps a bad day from reaching the site

- A board that cannot be read keeps its last known roles for a week. Roles are dropped only on evidence.
- A board that suddenly lists no student roles is believed only if it still lists none the next day.
- Boards that can only be searched, not listed in full (Amazon, Microsoft, Netflix), get four days' grace before
  an unseen role is dropped.
- If more than half the boards fail, or open roles fall by more than 40% in a day, the run stops, writes nothing
  and exits non-zero. Yesterday's site stays up and GitHub emails the failure. `--force` overrides.
- The first read of a newly added board, and the first run after the classifier changes, never count as "new".
- Whether a program is open is worked out from its dates on the day of the build, and again in the browser.
  Jane Street's page marks every card "accepting applications" in its markup, so only the deadlines are trusted.
- A program with no date to go on ("open, no deadline given", "not announced yet") is trusted for 60 days after
  its `verified_at`; "open all year" and "closed" for 240. After that it moves to "Not confirmed recently" until
  someone checks the organiser's page again and updates the entry.

## Run it yourself

```sh
python3 -m unittest                       # the tests; no network needed
python3 -m tracker update                 # read every board, update data/, write dist/
python3 -m tracker build                  # rewrite dist/ from data/ without the network
python3 -m http.server -d dist            # then open http://localhost:8000
python3 -m tracker probe                  # read every board and report; writes nothing
python3 -m tracker discover               # boards on the Simplify Summer 2027 list not read yet; adds nothing
```

## Add something

**A company.** Find its job board (the careers page usually links to `job-boards.greenhouse.io/<slug>`,
`jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>` and so on; `python3 -m tracker discover` suggests some), then
try it:

```sh
python3 -m tracker check greenhouse neuralink neuro robotics
```

That prints what would be kept, and a line to paste into `data/companies.json`:

```json
{"name": "Neuralink", "ats": "greenhouse", "slug": "neuralink", "sectors": ["neuro", "robotics"]}
```

`sectors` lists what the company does, the main one first; the allowed names are in `tracker/classify.py`
(`SECTORS`). They also steer the classifier: a "Test Engineer" is software at a software company and general
engineering at a rocket company.

**An employer with no readable board** goes in `data/direct.json` with a link to its careers page.

**A program** goes in `data/programs.json`, one object per line:

```json
{"id": "example-lab-summer", "name": "Summer Research Program", "org": "Example Lab", "track": "research",
 "type": "Summer research program", "fields": ["ai"], "years": ["sophomore", "junior"],
 "summary": "Ten weeks in a research group.", "location": "Boston, MA", "url": "https://example.org/summer",
 "apply_url": "https://example.org/apply", "opens": "2026-11-01", "deadline": "2027-02-01",
 "dates_status": "announced", "verified_at": "2026-12-12"}
```

`track` is `insight`, `startup` or `research`. `dates_status` is `announced`, `not_yet_announced`,
`closed_for_cycle` or `rolling`. Set `verified_at` to the day you checked the organiser's page; the site shows it.
`tests/test_data.py` checks every entry, so a typo fails the build instead of reaching the site.

Pushing a change to any of these files rebuilds and redeploys the site.

## Limits

- **Not every employer can be read.** Companies on Workday, iCIMS or their own systems (Google, Meta, Apple,
  Tesla, NVIDIA, Citadel, Two Sigma, Blue Origin, Boston Dynamics and others) do not offer a feed that may be read
  automatically. They are listed under Companies as links to check by hand, not tracked.
- **Labels come from titles.** A posting titled only "Engineer" at a company with no intern wording anywhere in
  its feed will be missed, and an unusual title can land in the wrong field.
- **Programs are a snapshot, not a feed.** Only Jane Street's are read daily. Every other program shows the day
  it was last checked against the organiser's page, and the list is only as current as those checks: confirm a
  deadline there before relying on it, and re-check entries each cycle (the "Not confirmed recently" group is the
  to-do list).
- **Daily, not instant.** A role posted at noon appears the next morning.

## How this differs from internship-alerts

This started from reading [EthanChen5291/internship-alerts](https://github.com/EthanChen5291/internship-alerts),
which polls about 5,700 boards every 30 minutes for US software internships and sends alerts. This project makes a
different trade: a hand-picked list, a wider range of opportunity, one run a day.

| | internship-alerts (Dec 2026) | this project |
|---|---|---|
| Boards read | about 5,700, of which roughly 2,000 are quarantined as failing | 647, each checked to work |
| Runs | 48 a day, 2 to 9 minutes each | 1 a day, two or three minutes of reading |
| Commits | two per run, rewriting a 3 MB JSON store, a 140 KB README and a 2 MB page | one a day of line-per-role files; the site itself is not committed |
| Page | 2 MB of HTML with the data inlined | 14 KB of page, script and styles plus one data file of about 140 KB (gzipped) |
| Dependencies | httpx and others, installed each run | Python standard library |
| Scope | US tech internships for one summer | internships, co-ops, new grad, fellowships and programs across software, AI, hardware, mechanical, robotics, science and quant, in any region |
| Programs | three | about 480, with deadlines |
| Alerts | Discord, Telegram, email | none |

## Acknowledgements

The design owes its starting point to internship-alerts, and some board identifiers in `data/companies.json` were
looked up in its registry (MIT licence; see `NOTICE`). The typeface is League Spartan, under the SIL Open Font
License (`site/fonts/OFL.txt`).
