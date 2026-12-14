"""The classifier, held to titles taken from real job boards."""

import unittest
from datetime import date

from tracker import classify as c

TODAY = date(2026, 12, 13)


class Level(unittest.TestCase):
    CASES = [
        # title, the board's own employment type, expected
        ("Software Engineer Intern (Summer 2027)", "", ("intern", None)),
        ("Internal Tools Engineer", "", (None, "experienced")),          # "Internal" is not "Intern"
        ("Software Engineer", "Summer Internship", ("intern", None)),    # Jane Street says it in a field
        ("Software Engineer, New Grad", "", ("newgrad", None)),
        ("Member of Technical Staff (New Grad)", "", ("newgrad", None)),  # "Staff" here is not seniority
        ("Senior Software Engineer", "", (None, "senior")),
        ("Staff Machine Learning Engineer", "", (None, "senior")),
        ("Senior Program Manager, Intern Program Innovation", "", (None, "staff")),
        ("University Recruiter", "", (None, "staff")),
        ("Residency Program Coordinator", "", (None, "staff")),
        ("AI Safety Fellowship", "", ("fellowship", None)),
        ("Optical Engineering Fellow, Winter/Spring 2027", "", ("fellowship", None)),
        ("Clinical Fellow, Neurosurgery", "", (None, "experienced")),
        ("FutureFocus: Tech 2027", "", ("program", None)),
        ("Trading Sneak Peek Program", "", ("program", None)),
        ("General Application", "", (None, "pipeline")),
        ("Connect with us at ICLR 2026!", "Graduate", (None, "pipeline")),
        ("Expression of Interest: Internships 2027", "", ("intern", None)),   # how some firms take interns
        ("Junior Quantitative Developer", "", ("entry", None)),
        ("Hardware Engineer", "Entry Level", ("entry", None)),
        ("Mechanical Engineer", "Experienced", (None, "experienced")),
        ("Mechanical Engineer", "University", ("newgrad", None)),
        ("Engineering Manager", "University", (None, "senior")),
        ("Working Student - Embedded Software", "", ("intern", None)),
        ("Praktikum Softwareentwicklung", "", ("intern", None)),
        ("Co-op, Battery Test", "", ("intern", None)),
        ("Research Scientist", "", (None, "experienced")),
        ("Internship (No intern program at this time)", "", (None, "pipeline")),
        ("Business Program Manager, Global Intern Experience & Innovation", "", (None, "staff")),
        ("AI for Biology Fellowship Program", "FullTime", ("fellowship", None)),
        ("Student Program Manager", "", (None, "staff")),
        ("Xantium Academy Fellow", "", ("fellowship", None)),
        ("SWE Fellow - Human Frontier Collective", "", (None, "experienced")),  # contract work for experts
        ("Software Engineer Grad 2027", "", ("newgrad", None)),
        ("Graduate Silicon Power MOSFET Application Engineer", "", ("newgrad", None)),
        ("Graduate Floor Trader 2027", "", ("newgrad", None)),
        ("Software Engineer, Applied Emerging Talent (2027)", "", ("newgrad", None)),
        ("Thermal Associate Engineer (Summer 2027)", "", ("newgrad", None)),
        ("Thermal Associate Engineer", "", (None, "experienced")),
        ("AI/MLエンジニア", "インターン", ("intern", None)),
        ("Software Engineer", "Internship_non-exempt", ("intern", None)),
        ("Stage de fin d’études en ingénierie logicielle", "", ("intern", None)),
        ("Stage Separation Engineer", "", (None, "experienced")),
        ("QT Connect 2027 - EU/UK", "Intern", ("program", None)),
        ("Robotics Co Op", "", ("intern", None)),
        # A job hired through the student channel, not a job running it.
        ("Software Engineer (New Grad Program)", "", ("newgrad", None)),
        ("Software Dev Engineer I, Amazon University Talent Acquisition", "", ("newgrad", None)),
        ("Software Development Engineer, Amazon University Talent Acquisition", "Intern", ("intern", None)),
        ("Solutions Architect, APJ Early Career Talent", "", ("newgrad", None)),
        ("Early Career & University Recruiter", "", (None, "staff")),
        ("Solutions Engineer – State, Local, Educational (SLED) Campus Security", "", (None, "staff")),
        # Other ways firms say new grad.
        ("Fluids Systems Engineer, Space Emerging Talent", "Full-time", ("newgrad", None)),
        ("Investment Services Emerging Talent Network", "", (None, "pipeline")),
        ("Staff Mechanical Engineer (Fresh Graduates) - ATE", "Full-time | Entry Level", ("newgrad", None)),
        ("Campus Quantitative Researcher | Trading Team PhD/Postdoc (Full-Time)", "", ("newgrad", None)),
        ("Applications Engineering Rotation", "Full Time", ("newgrad", None)),
        ("IT Development Program (3 Months - Path to Hire)", "", ("newgrad", None)),
        ("Quantitative Trader/Researcher - 2027", "", ("newgrad", None)),
        ("Quantitative Trader / Researcher - US", "", (None, "experienced")),
        ("Electrical Integration Associate - RF (Summer 2027)", "N1", ("newgrad", None)),
        ("Predoctoral Young Investigator, Open Ecosystem", "", ("fellowship", None)),
        ("「启元计划」2027 暑期实习｜量化研究实习生", "", ("intern", None)),
        ("2027 校园招聘｜量化研究员", "", ("newgrad", None)),
        # A form is a form even when it says internship, unless it names the role.
        ("Don't see internships you are looking for?", "", (None, "pipeline")),
        ("Summer 2027 Internships - General Interest Posting", "", (None, "pipeline")),
        ("Interested in an internship?", "", (None, "pipeline")),
        ("Future Internship Opportunities", "", (None, "pipeline")),
        ("Expression of Interest: Internships 2027", "", ("intern", None)),
    ]

    def test_cases(self):
        for title, hint, expected in self.CASES:
            with self.subTest(title=title, hint=hint):
                self.assertEqual(c.level(title, hint), expected)


class Fields(unittest.TestCase):
    CASES = [
        # title, department, the company's sectors, expected
        ("Software Engineer Intern", "", ["software"], ["software"]),
        ("2027 校园招聘｜量化研究员", "", ["quant"], ["quant"]),             # 量化 is quant
        ("Software Engineer Intern, Machine Learning", "", ["software"], ["ai", "software"]),
        ("Machine Learning Engineer Intern", "", ["neuro"], ["ai"]),
        ("Analog and Mixed-Signal IC Design Engineer Intern", "", ["neuro"], ["hardware"]),
        ("Mechanical Engineering Intern, Brain Interfaces", "", ["neuro"], ["mech", "science"]),
        ("Embedded Software Engineer Intern, Implant Embedded Systems", "", ["neuro"], ["hardware", "software"]),
        ("Firmware Engineer Intern, Robotics and Surgery Engineering", "", ["neuro"], ["hardware", "robotics", "science"]),
        ("Histopathology Intern", "", ["neuro"], ["science"]),
        ("Infrastructure Engineer Intern", "", ["ai"], ["software"]),     # not "structur..."
        ("Structures Engineering Intern", "", ["space"], ["mech"]),
        ("Data Center Infrastructure Engineer Intern", "", ["ai"], ["mech"]),
        ("GNC Engineer Intern", "", ["space"], ["robotics"]),
        ("PCB Designer Intern", "", ["robotics"], ["hardware"]),          # a designer, but of boards
        ("Product Design Intern", "", ["software"], ["product"]),
        ("Data Scientist Intern", "", ["software"], ["data"]),
        ("Quantitative Trader Intern", "", ["quant"], ["quant"]),
        ("Electronic Trading Intern", "", ["quant"], ["quant"]),          # not electronics
        ("Quantum Engineer Intern", "", ["chips"], ["science"]),          # not quant
        ("Internship Opportunities with Quantinuum 2027", "", ["chips"], ["hardware"]),   # nor is the company's name
        # The same words mean different work at different employers.
        ("Research Intern", "", ["ai"], ["ai"]),
        ("Research Intern", "", ["bio"], ["science"]),
        ("Research Intern", "", ["quant"], ["quant"]),
        ("Test Engineer Intern", "", ["space"], ["general"]),
        ("Test Engineer Intern", "", ["software"], ["software"]),
        ("Process Engineer Intern", "", ["energy"], ["mech"]),
        ("Systems Engineering Intern", "", ["autonomy"], ["general"]),
        ("Intern", "", ["chips"], ["hardware"]),
        ("Intern", "", ["bio"], ["science"]),
        ("Intern", "Software Engineering", ["software"], ["software"]),
        # Business roles, unless a discipline is named first.
        ("Marketing Intern", "", ["ai"], ["biz"]),
        ("Software Engineer Intern, Marketing Tech", "", ["software"], ["software"]),
        ("AI Policy Intern", "", ["ai"], ["biz"]),
        ("Intern, AI Strategy and Governance, Summer 2027", "", ["autonomy"], ["biz"]),
        ("Recruiting Intern", "", ["ai"], ["biz"]),
        ("Manufacturing Technician", "", ["space"], ["biz"]),
        ("Neurodivergent Talent Program Intern", "", ["bigtech"], ["general"]),   # not neuroscience
        ("Programme Intern", "", ["software"], ["general"]),                      # not programming
        # Technical roles that a business word used to hide: every one was open, and dropped, on 2026-12-13.
        ("Research Intern - Document Intelligence and Content Understanding", "Research Sciences", ["bigtech", "ai"], ["ai"]),
        ("2027 Summer Intern, PhD, Research, AV Planning", "", ["autonomy", "ai"], ["robotics"]),
        ("2027 Summer Intern, PhD, Research, VLM Harnesses for AV Planning", "", ["autonomy", "ai"], ["ai", "robotics"]),
        ("2027 Research Science Internship - United States, PhD Student Science Recruiting", "Research Science",
         ["bigtech"], ["ai"]),                                                    # the hiring channel, not the job
        ("Forward Deployed Engineer Intern (HR Technology)", "", ["software"], ["software"]),
        ("Core Engineering Intern", "Operations", ["chips", "ai"], ["hardware"]),  # filed under a business department
        ("Flight Operations & Airworthiness Engineering Intern - Spring/Summer/Fall 2027", "Internships",
         ["space", "defense"], ["general"]),
        ("Contract Student Worker Automation & Behavioral Science Engineer", "Software / Software Platforms and Product",
         ["autonomy"], ["software"]),                                             # "contract" is how they are paid
        ("Design Technologist Intern FY2027 (Summer)", "Administrative Support", ["bigtech"], ["software"]),
        ("Deployments Engineering Intern", "Deployments (Operations & Engineering) / Deployment Engineering",
         ["energy"], ["general"]),
        ("Industrialization Engineer Intern (Summer 2027)", "", ["software"], ["mech"]),
        ("2027 Business Operations Engineer Intern", "", ["defense", "robotics"], ["general"]),
        ("Data Center Infra Engineer - 2027 Internship, Logistics Team", "Operations, IT, & Support Engineering",
         ["bigtech"], ["mech"]),
        # ...and the same words where they are the job. Engineering must head the title to count.
        ("Engineering Operations Intern", "", ["space"], ["biz"]),
        ("Engineering Recruiting Intern", "", ["ai"], ["biz"]),
        ("Engineering Marketing Intern", "", ["ai"], ["biz"]),
        ("Science Recruiting Intern", "", ["bigtech"], ["biz"]),
        ("Content Strategy Intern", "", ["software"], ["biz"]),
        ("Business Operations Intern", "", ["defense"], ["biz"]),
        ("Corporate Development Intern", "", ["software"], ["biz"]),
        ("Intern", "Operations", ["chips"], ["biz"]),
        ("Leadership Development Program Intern", "Human Resources", ["software"], ["biz"]),
        ("Computing Community College Student Intern", "", ["energy"], ["software"]),
        ("Community Management Intern", "", ["software"], ["biz"]),
    ]

    def test_cases(self):
        for title, dept, sectors, expected in self.CASES:
            with self.subTest(title=title, dept=dept, sectors=sectors):
                self.assertEqual(c.fields(title, dept, sectors), expected)

    def test_only_known_fields(self):
        for title, dept, sectors, _ in self.CASES:
            for name in c.fields(title, dept, sectors):
                self.assertIn(name, c.FIELDS + ("biz",))


class Terms(unittest.TestCase):
    CASES = [
        ("Software Engineer Intern - Summer 2027", ["Summer 2027"]),
        ("2027 Summer Intern", ["Summer 2027"]),
        ("Intern - Summer '27", ["Summer 2027"]),
        ("Mechanical Engineering Intern - Summer 27'", ["Summer 2027"]),
        ("Manufacturing Engineering Intern - Spring/Summer/Fall 2027", ["Spring 2027", "Summer 2027", "Fall 2027"]),
        ("Winter 2026-2027 Co-op", ["Winter 2027"]),
        ("New Grad 2027", ["2027"]),
        ("Fab Software Engineering Intern - Winter", ["Winter"]),
        ("Hardware Lab Engineer Intern (Co-Op, Spring or Fall only)", ["Spring", "Fall"]),
        ("Software Engineer Intern (Spring Boot)", []),
        ("Fall Protection Engineer Intern", []),
        ("Software Engineer Intern", []),
        # A class year says who may apply, not when the job is.
        ("【Class of 2028 & 2029 | Internship】Software Development Engineer", []),
        ("Summer 20 hours intern", ["Summer"]),
    ]

    def test_cases(self):
        for title, expected in self.CASES:
            with self.subTest(title=title):
                self.assertEqual(c.terms(title), expected)

    def test_season_without_year_is_the_next_one(self):
        self.assertEqual(c.upcoming("Summer", TODAY), "Summer 2027")
        self.assertEqual(c.upcoming("Fall", TODAY), "Fall 2027")
        self.assertEqual(c.upcoming("Winter", TODAY), "Winter 2027")
        self.assertEqual(c.upcoming("Summer", date(2027, 6, 20)), "Summer 2027")
        self.assertEqual(c.upcoming("Summer", date(2027, 7, 2)), "Summer 2028")
        self.assertEqual(c.upcoming("Summer 2027", TODAY), "Summer 2027")
        self.assertEqual(c.upcoming("2027", TODAY), "2027")

    def test_past_terms(self):
        self.assertTrue(c.is_past(["Fall 2025"], TODAY))
        self.assertTrue(c.is_past(["Summer 2026", "Fall 2026"], TODAY))
        self.assertFalse(c.is_past(["Fall 2026", "Summer 2027"], TODAY))    # one term still ahead
        self.assertFalse(c.is_past(["Winter 2027"], TODAY))
        self.assertFalse(c.is_past(["2026"], TODAY))                        # a hiring cycle runs to the year's end
        self.assertTrue(c.is_past(["2025"], TODAY))
        self.assertFalse(c.is_past(["Summer"], TODAY))
        self.assertFalse(c.is_past([], TODAY))


class Regions(unittest.TestCase):
    CASES = [
        ("San Francisco, CA", (["us"], False)),
        ("New York", (["us"], False)),
        ("Hawthorne", (["us"], False)),
        ("Dublin, CA", (["us"], False)),            # a town in California
        ("Dublin, Ireland", (["europe"], False)),
        ("Vienna, VA", (["us"], False)),
        ("Vienna, Austria", (["europe"], False)),
        ("Cambridge, MA", (["us"], False)),
        ("Cambridge, UK", (["europe"], False)),
        ("Bangalore, IN", (["asia"], False)),       # India, not Indiana
        ("Toronto, ON, CA", (["canada"], False)),   # Canada, not California
        ("Tokyo, Japan", (["asia"], False)),
        ("Sydney, NSW, AU", (["asia"], False)),
        ("Mexico City, Mexico City, MEX", (["other"], False)),
        ("Tel Aviv, Israel", (["other"], False)),
        ("Remote - US", (["us"], True)),
        ("Remote", ([], True)),
        ("In-Office", ([], False)),
        ("", ([], False)),
        ("London, UK; Ontario, CAN; Remote-Friendly, United States; San Francisco, CA",
         (["us", "canada", "europe"], True)),
    ]

    def test_cases(self):
        for location, expected in self.CASES:
            with self.subTest(location=location):
                self.assertEqual(c.regions(location), expected)


class Audience(unittest.TestCase):
    def test_degree(self):
        cases = [
            ("Research Scientist Intern (PhD)", ["phd"]),
            ("2027 Summer Intern, PhD, AI Foundations", ["phd"]),
            ("Software Engineer Intern, BS/MS", ["masters", "undergrad"]),
            ("MBA Intern, Strategy", ["mba"]),
            ("Master's Thesis Student", ["masters"]),
            ("Graduate Research Intern", ["masters"]),
            ("Software Engineer Intern", []),
        ]
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(c.degree(title), expected)

    def test_class_years(self):
        self.assertEqual(c.class_years("Sophomore Discovery Program"), ["sophomore"])
        self.assertEqual(c.class_years("First-Year Trading Insight Day"), ["first-year"])
        self.assertEqual(c.class_years("Junior Quantitative Developer"), [])       # a job level, not a class
        # In the 2026-27 academic year the class of 2027 are seniors.
        self.assertEqual(c.class_years("Internship (Class of 2028 & 2029)", TODAY), ["sophomore", "junior"])
        self.assertEqual(c.class_years("Coffee Chats: Class of 2030", TODAY), ["first-year"])
        self.assertEqual(c.class_years("Coffee Chats: Class of 2030", date(2027, 9, 1)), ["sophomore"])


class Classify(unittest.TestCase):
    def posting(self, title, **more):
        base = {"id": "greenhouse:acme:1", "title": title, "location": "New York, NY", "url": "https://example.com/1"}
        base.update(more)
        return base

    def test_a_kept_role(self):
        record, reason = c.classify(self.posting("Software Engineer Intern - Summer 2027", posted="2026-12-01"),
                                    ["software"], TODAY)
        self.assertIsNone(reason)
        self.assertEqual(record, {
            "id": "greenhouse:acme:1", "title": "Software Engineer Intern - Summer 2027",
            "url": "https://example.com/1", "location": "New York, NY", "posted": "2026-12-01",
            "kind": "intern", "fields": ["software"], "terms": ["Summer 2027"], "regions": ["us"],
        })

    def test_optional_facts(self):
        record, _ = c.classify(self.posting("PhD Research Intern, Robot Learning (Remote)", location="Remote - US",
                                            pay="$50/hr"), ["robotics"], TODAY)
        self.assertEqual(record["fields"], ["ai", "robotics"])
        self.assertEqual(record["degree"], ["phd"])
        self.assertTrue(record["remote"])
        self.assertEqual(record["pay"], "$50/hr")
        record, _ = c.classify(self.posting("Hardware Co-op, Fall 2027"), ["robotics"], TODAY)
        self.assertTrue(record["coop"])

    def test_a_bare_season_gets_its_year(self):
        record, _ = c.classify(self.posting("Process Engineering Intern - Winter"), ["chips"], TODAY)
        self.assertEqual(record["terms"], ["Winter 2027"])

    def test_reasons_for_setting_aside(self):
        cases = [
            ("Hardware Engineering Co-op, Fall 2025", "past-term"),
            ("Marketing Intern", "business"),
            ("Senior Staff Engineer", "senior"),
            ("Jr. Sous Chef", "business"),
            ("Account Executive", "experienced"),
            ("General Application", "pipeline"),
            ("Campus Recruiter", "staff"),
        ]
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(c.classify(self.posting(title), ["ai"], TODAY), (None, expected))

    def test_a_team_named_for_business_does_not_hide_an_engineer(self):
        record, reason = c.classify(self.posting(
            "2027 Research Science Internship - United States, PhD Student Science Recruiting",
            dept="Research Science"), ["bigtech"], TODAY)
        self.assertIsNone(reason)
        self.assertEqual((record["kind"], record["fields"], record["degree"]), ("intern", ["ai"], ["phd"]))
        record, reason = c.classify(self.posting("Core Engineering Intern", dept="Operations", hint="Intern"),
                                    ["chips", "ai"], TODAY)
        self.assertEqual((reason, record["kind"], record["fields"]), (None, "intern", ["hardware"]))
        self.assertEqual(c.classify(self.posting("Engineering Operations Intern", dept="Operations", hint="Intern"),
                                    ["chips", "ai"], TODAY), (None, "business"))

    def test_a_firms_own_program_takes_the_firms_field(self):
        record, _ = c.classify(self.posting("Research Fellowship"), ["ai"], TODAY)
        self.assertEqual((record["kind"], record["fields"]), ("fellowship", ["ai"]))
        record, _ = c.classify(self.posting("Discovery Day"), ["quant"], TODAY)
        self.assertEqual((record["kind"], record["fields"]), ("program", ["quant"]))

    def test_a_fellowship_can_be_filed_by_a_business_team(self):
        for title in ("Neurodivergent Fellowship", "Meritocracy Fellowship"):
            record, _ = c.classify(self.posting(title, dept="Business Development"), ["software"], TODAY)
            self.assertEqual(record["kind"], "fellowship")
        self.assertEqual(c.classify(self.posting("Marketing Fellowship", dept="Business Development"),
                                    ["software"], TODAY), (None, "business"))

    def test_entry_level_is_kept_only_when_technical(self):
        record, _ = c.classify(self.posting("Junior Quantitative Developer"), ["quant"], TODAY)
        self.assertEqual(record["kind"], "newgrad")
        self.assertEqual(c.classify(self.posting("Junior Associate"), ["software"], TODAY), (None, "experienced"))


class YearRound(unittest.TestCase):
    def test_wording_that_takes_people_all_year(self):
        for title in ("General Application – Engineering (Full-Time + Internships)",
                      "Talent Pool: Graduate Quantitative Trader",
                      "Software Engineering Co-op (Year-Round)", "Ongoing Internship Opportunities"):
            with self.subTest(title=title):
                self.assertTrue(c.year_round(title))
        title = "Manufacturing Engineering Intern - Spring/Summer/Fall 2027"
        self.assertTrue(c.year_round(title, c.terms(title)))

    def test_one_season_is_not_all_year(self):
        for title in ("Software Engineer Intern (Summer 2027), Early Career", "Engineering Intern - Spring/Summer 2027",
                      "Year at Palantir - Software Engineer, Internship", "Software Engineer, Internship"):
            with self.subTest(title=title):
                self.assertFalse(c.year_round(title, c.terms(title)))


if __name__ == "__main__":
    unittest.main()
