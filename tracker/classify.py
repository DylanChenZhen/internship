"""Everything that reads a posting and decides what it is.

    classify(posting, sectors, today) -> (record, None) or (None, reason)

A posting is kept only when it is aimed at students or new graduates. A
title that says so wins; otherwise the board's own structured employment type
is used (Jane Street titles an internship plain "Software Engineer" and says
"Summer Internship" in a field). Every test matches from a word boundary, so
"Internal Tools" is never an internship and "Infrastructure" is never
structures.

Each kept role gets:
    kind     intern | newgrad | fellowship | program
    fields   what the work is, most specific first. A role can be two things:
             "Software Engineer Intern, Machine Learning" is ai and software.
    terms    the cycle the employer stated ("Summer 2027"). A season with no
             year is taken to be the next one; nothing else is guessed.
    regions  where it is, read from the location string
    degree   who it says it is for, when it says (phd, masters, mba, undergrad)
"""

from __future__ import annotations

import re
from datetime import date


KINDS = ("intern", "newgrad", "fellowship", "program")
FIELDS = ("ai", "software", "quant", "hardware", "robotics", "mech", "science", "data", "product", "general")
# What a company mainly does. A registry entry lists one or more, the main one first.
SECTORS = ("ai", "neuro", "bio", "robotics", "autonomy", "space", "defense", "chips", "energy", "quant", "bigtech",
           "software")


def _rx(*parts, **kw):
    """Alternatives that must start on a word boundary. Each part ends itself."""
    flags = 0 if kw.get("case") else re.I
    return re.compile(r"(?<![A-Za-z])(?:%s)" % "|".join(parts), flags)


# ------------------------------------------------------------------- level

_INTERN = _rx(
    r"interns?\b", r"internships?\b", r"co[- ‐‑]?ops?\b", r"working student", r"student worker",
    r"werkstudent(?:in)?\b", r"praktikum", r"praktikant(?:in)?\b", r"stagiaire", r"duales studium\b",
    r"stage de fin d['’]études\b", r"インターンシップ", r"实习", r"인턴",
    r"summer (?:analyst|associate|student|scholar)s?\b", r"externs?(?:hip)?s?\b",
    r"(?:graduate|phd|doctoral|master'?s) student\b", r"student (?:researcher|engineer|developer|trainee)\b",
    r"(?:master'?s?|bachelor'?s?|msc|bsc|diploma) thesis\b", r"thesis (?:student|project|work)\b",
    r"(?:industrial|months?|year|summer|spring|ai|engineering|technology|research) placement\b",
    r"placement (?:year|student|program(?:me)?)\b", r"year in industry")
_COOP = _rx(r"co[- ‐‑]?ops?\b")

_NEWGRAD = _rx(
    r"new[\s-]?grad(?:uate)?s?\b", r"new college grad(?:uate)?s?\b", r"ncg\b",
    r"(?:university|college|recent) grad(?:uate)?s?\b", r"early[\s-]?careers?\b", r"early[\s-]in[\s-]career",
    r"entry[\s-]level\b", r"emerging talent\s*\(?20\d\d\b", r"emerging talent\s*\)?\s*$",
    r"associate\b[^()]{0,25}\((?:winter|spring|summer|fall) 20\d\d\)",
    r"fresh grad(?:uate)?s?\b", r"university hires?\b", r"校园招聘", r"新卒",
    r"campus (?:quant\w*|software|research\w*|engineer\w*|traders?|developers?)\b",
    r"(?:trader|researcher|engineer|developer)\s*[-–]\s*20\d\d\s*$",
    r"engineering rotation\b", r"rotation program(?:me)?\b",
    r"graduate (?:program(?:me)?|scheme|rotation\w*|trainee|role|hire|position|opportunit\w+)\b",
    r"graduate (?:software|hardware|engineer\w*|trader|analyst|developer|researcher|quant\w*|data|machine|"
    r"technolog\w+|mechanical|electrical|scientist)\b",
    r"graduate (?:[\w/-]+ ){1,4}(?:engineer|trader|developer|researcher)\b",
    r"(?:engineer|developer|scientist|analyst|trader|researcher)(?: [-–])? graduate\b", r"grad(?:uate)? 20\d\d\b",
    r"campus (?:hire|full[\s-]?time|graduate)\b", r"full[\s-]?time (?:campus|graduate)\b",
    r"20\d\d (?:start|grads?|graduates?)\b", r"graduat(?:es?|ing) (?:in )?20\d\d\b",
    r"(?:december|spring|winter|fall|may|june|summer) 20\d\d grad(?:uate)?s?\b",
    r"rotational (?:program|leadership|engineer\w*|development)\b",
    r"(?:engineering|leadership|technology|it) development program\b", r"associate product manager\b")
# Entry-level by convention rather than by statement: kept only when the role is
# plainly technical, so "Junior Quant Developer" stays and "Jr. Sous Chef" goes.
_JUNIOR = _rx(r"junior\b(?! (?:year|standing|or senior|and senior|/ ?senior))", r"jr\.?(?= )")

_FELLOWSHIP = _rx(
    r"academy fellow\b",
    r"fellowships?\b", r"fellows program(?:me)?\b", r"residency\b", r"research (?:resident|fellow)s?\b",
    r"(?:ai|ml) (?:research )?resident\b", r"in[- ]residence\b", r"resident\b(?=\s*(?:\(|$|[-–,]))",
    r"scholars? program(?:me)?\b", r"phd program(?:me)?\b", r"pre-?doc(?:toral)?\b")
_FELLOW_WORD = _rx(r"fellow\b")
_NOT_FELLOW = re.compile(
    r"clinical|physician|surgeon|medical|nurs|pharmac|technical fellow|^fellow\b|creator|entrepreneur|"
    r"executive|artist|founder|counsel|legal|writer|post-?doc", re.I)

_PROGRAM = _rx(
    r"student program(?:me)?\b", r"software development intensive program\b", r"qt connect 20\d\d\b",
    r"digital competition\b",
    r"discovery (?:day|program(?:me)?|fellowship|week|-|–)", r"early engagement", r"insights? (?:day|week|program(?:me)?|event)s?\b",
    r"spring (?:week|insight)", r"summit\b", r"immersion (?:program(?:me)?|week|day|experience)", r"open house",
    r"women in (?:tech\w*|trading|quant\w*|engineering|finance|stem)\b",
    r"(?:trading|coding|quant|tech) (?:challenge|competition|trek)\b", r"datathon", r"hackathon",
    r"explore (?:hrt|microsoft)\b", r"first[- ]year (?:program(?:me)?|trading|students?|discovery|insight)\b",
    r"sophomore (?:program|summit|discovery)\b", r"launchpad\b", r"career kickstarter", r"futurefocus",
    r"quantfocus", r"early (?:insight|id|identification)s?\b", r"bootcamp\b", r"preview (?:day|program|week)\b",
    r"(?:diversity|freshm[ae]n) (?:program|fellowship|summit|insight)\b", r"trading (?:academy|day)\b",
    r"masterclass", r"coffee chats?\b", r"sneak peek")

_HINT_INTERN = _rx(r"interns?\b", r"internships?\b", r"co[- ‐‑]?ops?\b", r"working student", r"インターン")
_HINT_NEWGRAD = _rx(r"new (?:college )?grad", r"university\b", r"campus\b", r"graduate\b", r"early careers?\b")
_HINT_ENTRY = _rx(r"entry[- ]level")
_HINT_PROGRAM = _rx(r"program event", r"campus program", r"evaluative program")
_HINT_EXPERIENCED = _rx(r"experienced\b", r"mid-senior", r"director\b", r"executive\b")

# Not a real opening: a form that feeds a mailing list.
_PIPELINE = re.compile(
    r"general (?:application|interest|expression)|talent (?:community|network|pool)|interest form|"
    r"future opportunit|don.?t see (?:your|the|a) |open application|expressions? of interest|"
    r"register your interest|speculative application|join our team|everything else|amazing candidate|"
    r"interested in (?:an?|our|joining)|connect with us|meet (?:us|the team|our team) at\b", re.I)
# ...and these are forms even when they say "internship".
_PIPELINE_ALWAYS = re.compile(
    r"general interest|don.?t see \w+|interested in an? internship|future internships?\b", re.I)
_NO_INTERNS = re.compile(r"\bno internships?(?: available| at this time)|\bno intern(?:ship)? program\b", re.I)
# People who run the student programs are not the students.
_STAFF = re.compile(
    r"\brecruit(?:er|ers|ing|ment)\b|\bsourcer\b|\btalent (?:acquisition|partner|sourcing|operations)\b|"
    r"\b(?:recruiting|campus|university|early[- ]careers?|internship|intern|talent|"
    r"new grad) (?:programs?|relations|operations|hiring|talent|experience)\b|"
    r"\bprogram (?:coordinator|specialist)\b|\bdean of\b|\binstructor\b|"
    r"\bcampus (?:infrastructure|security|planning|facilities|project|construction|development|operations)\b", re.I)
# A title that names the student channel it hires through after the job itself
# ("Software Dev Engineer I, Amazon University Talent Acquisition") is a student
# role, unless the title also names someone who runs the channel.
_CHANNEL = re.compile(r"(?:university|campus|early[- ]careers?|new grad)\s+(?:programs?|talent|hiring)", re.I)
_HIRED = re.compile(r"\b(?:engineer|developer|scientist|architect|researcher)", re.I)
_RUNS = re.compile(r"\b(?:recruit\w*|sourcer|coordinator|manager|partner|instructor|specialist|director|lead)\b", re.I)
# ...even when the word "intern" is in their title.
_STAFF_ALWAYS = re.compile(
    r"\bintern(?:ship)? programs? (?:innovation|manager|management|lead|operations|coordinator|specialist|team|"
    r"strategy|experience)\b|"
    r"\b(?:manager|lead|director|head|specialist|coordinator|partner),? (?:of )?(?:global )?(?:intern\w*|university|campus|"
    r"early[- ]careers?|new grad\w*|student|fellowship|residency) (?:programs?|recruit\w*|relations|hiring|talent|experience)\b|"
    r"\b(?:student|fellowship|residency) programs? (?:manager|coordinator|lead|specialist|operations|director)\b", re.I)
_SENIOR = re.compile(
    r"\b(?:senior|sr|principal|director|vp|vice president|head of|chief|distinguished|"
    r"experienced professionals?|post-?doc\w*|postdoctoral)\b|(?<!technical )(?<!of )\bstaff\b", re.I)
_MANAGER = re.compile(r"\bmanager\b", re.I)

# ------------------------------------------------------------------ degree

_PHD = re.compile(r"\bph\.?\s?d\b|\bdoctoral\b|\bdoctorate\b", re.I)
_MASTERS = re.compile(
    r"\bmaster'?s?\b|\bmsc\b|\bmeng\b|\bgraduate (?:student|intern\w*|engineer\w* intern\w*|research intern\w*)\b|"
    r"\bgrad(?:uate)? intern\w*\b", re.I)
_MASTERS_CASE = re.compile(r"\b(?:MS|M\.S\.)\b")
_MBA = re.compile(r"\bMBA\b|\bJD\b")
_UNDERGRAD = re.compile(r"\bundergrad(?:uate)?s?\b|\bbachelor'?s?\b", re.I)
_UNDERGRAD_CASE = re.compile(r"\b(?:BS|B\.S\.|BA|BSc)\b")

_YEARS = (
    ("first-year", re.compile(r"\bfreshm[ae]n\b|\bfirst[- ]years?\b|\b1st[- ]year\b", re.I)),
    ("sophomore", re.compile(r"\bsophomores?\b|\bsecond[- ]years?\b|\b2nd[- ]year\b", re.I)),
    ("junior", re.compile(r"\brising juniors?\b|\bjunior (?:year|standing)\b|\bpenultimate\b", re.I)),
)
# "Class of 2029" says who may apply, not when the job is.
_CLASS_OF = re.compile(r"\bclass(?:es)? of ((?:20\d{2})(?:\s*(?:&|and|/|,|or|-|–)\s*(?:20\d{2}))*)", re.I)
_YEAR_ORDER = ("first-year", "sophomore", "junior", "senior")

# ------------------------------------------------------------------- field
#
# STRONG patterns name a discipline outright. Every one that matches is kept,
# in the order they appear in the title, because the job function nearly
# always comes first ("Mechanical Engineering Intern, Robotics").
#
# WEAK patterns are words whose meaning depends on the employer: a "Test
# Engineer" writes software at a software company and runs a test stand at a
# rocket company. They are consulted only when nothing strong matched, and are
# resolved with the company's sector.

_AI = _rx(
    r"machine learning", r"ml\b", r"mle\b", r"ai\b(?!&)", r"a\.i\.", r"artificial intelligence", r"deep learning",
    r"llms?\b", r"nlp\b", r"natural language", r"language models?", r"computer vision",
    r"(?:machine|robot|3d) vision", r"vision[- ]language", r"perception", r"reinforcement learning",
    r"generative", r"genai\b", r"foundation models?", r"neural (?:net\w*|render\w*)", r"applied scien\w+",
    r"interpretability", r"model (?:training|evaluation|behavior|quality|optimization|performance)\b",
    r"pre-?training", r"post-?training", r"inference", r"world models?", r"robot learning", r"embodied",
    r"multimodal", r"diffusion models?", r"agentic", r"(?:ai|llm|coding|voice) agents?\b",
    r"agents? (?:engineer\w*|platform|infrastructure|research|team)\b", r"prompt engineer\w*",
    r"recommend\w+ systems?", r"speech (?:recognition|synthesis|research)", r"learning[- ]based",
    r"vlms?\b", r"document (?:intelligence|understanding)",
    r"(?:content|language|scene|video|image|speech|visual) understanding")
# "Research Scientist" is machine learning at an AI lab, science at a biotech,
# and quantitative research at a trading firm.
_RESEARCH = _rx(
    r"research (?:scientist|engineer|resident|residency|fellow\w*|intern\w*|associate|assistant)s?\b",
    r"researchers?\b", r"research\b", r"member of (?:the )?technical staff", r"mts\b", r"technical staff",
    r"alignment", r"safety (?:research|fellow\w*)")
_HARDWARE = _rx(
    r"electrical", r"electronics\b", r"electronic (?!trading|market)", r"ee\b", r"ece\b", r"hardware", r"embedded", r"firmware", r"fpga\b",
    r"asic\b", r"rtl\b", r"vlsi\b", r"silicon(?! valley)", r"soc\b(?! analyst| 2)", r"chips?\b", r"circuits?",
    r"pcb\b", r"analog", r"mixed[- ]signal", r"digital (?:design\b(?!er)|ic\b|verification|hardware)",
    r"ic (?:design|layout)", r"dft\b", r"design verification", r"dv engineer\w*", r"physical design", r"rf\b",
    r"radio\b", r"antenna", r"microwave", r"wireless", r"photonic\w*", r"optic\w*", r"electro-?optic\w*",
    r"laser\w*", r"sensors?\b", r"avionics", r"power (?:electronics|systems?|engineer\w*|delivery)",
    r"batter(?:y|ies)\b", r"bms\b", r"motor (?:control|drive)", r"signal (?:processing|integrity)", r"dsp\b",
    r"emc\b", r"emi\b", r"(?:wire|cable|electrical) harness\w*", r"harness(?:es)? (?:design|engineer\w*)",
    r"semiconductor", r"device (?:engineer\w*|physic\w*)", r"cpu\b", r"computer architect\w*",
    r"instrumentation", r"board (?:design|level|bring)", r"mechatronic\w*", r"electromechanical", r"gnss\b",
    r"lidar\b", r"radar\b", r"camera (?:hardware|systems?|module)", r"display (?:engineer\w*|technolog\w*)",
    r"memory (?:design|circuit)", r"radiation", r"nanofab\w*", r"cleanroom", r"lithograph\w*", r"wafer\w*",
    r"thin films?\b", r"process integration", r"datapath", r"microelectronic\w*", r"mems\b")
_ROBOTICS = _rx(
    r"robot\w*", r"gnc\b", r"guidance", r"navigation", r"autonomy", r"autonomous",
    r"(?:motion|path|trajectory|behaviou?r|av) planning", r"slam\b",
    r"state estimation", r"(?:robot|vehicle|visual) localization", r"localization (?:and|&) mapping",
    r"manipulation", r"kinematics", r"locomotion", r"teleoperat\w*", r"uas\b", r"uav\b", r"drones?\b",
    r"(?:flight|vehicle|motion|attitude|robot) controls?\b",
    r"(?<!export )(?<!quality )(?<!access )(?<!financial )(?<!internal )(?<!document )(?<!inventory )"
    r"(?<!production )(?<!planning and )(?<!planning & )(?<!process )(?<!project )(?<!cost )"
    r"controls? (?:engineer\w*|systems?|software|design|intern\w*|co-?op)\b",
    r"dynamics (?:and|&) controls?", r"humanoid", r"self[- ]driving", r"sensor fusion", r"adas\b")
_MECH = _rx(
    r"mechanical", r"aerospace", r"aeronautic\w*", r"aerodynamic\w*", r"aero\b", r"aerothermal", r"propulsion",
    r"structures\b", r"structural", r"thermal", r"fluids?\b", r"cfd\b", r"fea\b", r"stress\b", r"manufactur\w+",
    r"industrial engineer\w*", r"materials? (?:science|engineer\w*|scientist)", r"materials (?:&|and) process\w*",
    r"metallurg\w+", r"composites?\b", r"weld\w*", r"machin(?:e shop|ing)", r"mechanisms?\b",
    r"vehicle (?:engineer\w*|design|integration|dynamics|performance)", r"spacecraft", r"satellite", r"payload",
    r"orbital", r"astrodynamic\w*", r"civil\b(?! libert)", r"ai&t\b", r"assembly,? integration", r"chemical engineer\w*", r"nuclear", r"reactor",
    r"(?<!sensor )fusion", r"plasma", r"cryogenic\w*", r"turbomachinery", r"3d print\w*", r"geotherm\w*",
    r"drilling", r"hvac\b", r"(?:rocket|jet|turbine|combustion) engines?\b",
    r"engine (?:test|design|development|build|components?|systems?|controls?)\b", r"flight test", r"airframe",
    r"hydraulic\w*", r"pneumatic\w*", r"ground support", r"gse\b",
    r"launch (?:engineer\w*|operations|vehicle|site|systems?|pad|infrastructure)\b",
    r"mission (?:operations|design|assurance)\b", r"product design engineer\w*", r"cad\b", r"six sigma",
    r"opto-?mechanical", r"thermo(?:dynamic\w*|fluid\w*|mechanical)", r"dynamics\b", r"vibration\w*", r"acoustic\w*", r"nde\b", r"ndt\b",
    r"non-?destructive", r"mass properties",
    r"data cent(?:er|re)s? (?:infra(?:structure)?\b|engineer\w*|operations|design|facilit\w+|mechanical|electrical|construction)",
    r"critical (?:infrastructure|environment\w*|facilit\w+)")
_SOFTWARE = _rx(
    r"software", r"swe\b", r"sde\b", r"sdet\b", r"developers?\b", r"full[- ]?stack", r"front[- ]?end",
    r"back[- ]?end", r"web\b", r"mobile\b", r"ios\b", r"android", r"devops", r"sre\b", r"site reliability",
    r"cloud\b", r"distributed", r"compilers?\b", r"kernel\b", r"linux", r"database\w*", r"security engineer\w*",
    r"cyber\w*", r"appsec", r"infosec", r"information security",
    r"(?:application|product|offensive|cloud|network) security", r"network engineer\w*",
    r"programm(?:er|ers|ing)\b", r"game(?:play)? (?:engineer\w*|programm\w*)", r"graphics", r"rendering",
    r"api\b", r"sdk\b", r"tools? engineer\w*", r"qa\b", r"test automation", r"data engineer\w*",
    r"analytics engineer\w*", r"formal methods", r"systems? (?:programm\w+|software)", r"flight software",
    r"computer science", r"computing\b", r"ingénierie logicielle", r"informationstechnik",
    r"c\+\+", r"python", r"golang", r"typescript", r"javascript", r"blockchain",
    r"smart contracts?", r"crypto\w*", r"data infrastructure", r"data platform", r"ml infrastructure",
    r"high performance computing", r"hpc\b", r"gpu\b", r"operating systems?", r"verification engineer\w*",
    r"business (?:systems?|applications?|technology)", r"enterprise (?:systems?|applications?)", r"erp\b",
    r"information technology", r"runtime", r"sw\b", r"desktop support", r"help ?desk", r"it support")
_SOFTWARE_CASE = _rx(r"IT\b", case=True)
_SCIENCE = _rx(
    r"neuro(?!diver)\w*", r"neural (?:engineer\w*|interface\w*|record\w*|signal\w*|decod\w*|implant\w*|data|science|systems)",
    r"brain\b", r"bci\b", r"bio\w+", r"chemist\w*", r"chemical\b(?! engineer)", r"molecular", r"genom\w*",
    r"genetic\w*", r"gene\b", r"protein\w*", r"cell (?:biology|culture|line|engineer\w*|therapy)", r"cellular",
    r"immun\w+", r"pharma\w*", r"clinical", r"histo\w*", r"patholog\w+", r"wet[- ]lab", r"physic(?:s|ist)\w*",
    r"quantum", r"animal", r"veterinar\w*", r"surgical", r"surgery", r"medical", r"toxicolog\w*", r"assays?\b",
    r"sequenc\w+", r"antibod\w*", r"drug\b", r"therapeutic\w*", r"preclinical", r"formulation", r"electrochem\w*",
    r"crispr\b", r"nucleic", r"computational (?:biology|chemistry|design|physics|neuroscience)",
    r"optogenetic\w*", r"microscop\w*", r"tissue\b", r"microfluidic\w*", r"radiochem\w*", r"synthesis\b",
    r"mass spec\w*", r"cheminformatic\w*", r"in vivo", r"in vitro", r"vivarium", r"astronom\w*",
    r"astrophysic\w*", r"geolog\w*", r"climate scien\w+", r"atmospher\w+", r"metabol\w+", r"disease\b",
    r"oncolog\w+", r"virolog\w+", r"microb\w+", r"enzym\w+", r"peptide\w*", r"m?rna\b", r"dna\b")
_DATA = _rx(
    r"data scien\w+", r"data analy\w+", r"analytics", r"business intelligence", r"bi\b", r"statistic\w*",
    r"decision scien\w+", r"econom\w+", r"operations research", r"insights? (?:analyst|intern\w*)")
_QUANT = _rx(
    r"quant(?!um|inuum)\w*", r"量化", r"traders?\b", r"market mak\w*", r"portfolio manag\w*", r"algo(?:rithmic)? trading",
    r"trading\b(?! (?:systems?|platform|infrastructure|technolog\w+|engineer\w*|developer|applications?|"
    r"software|desk|operations|support|tools|floor))")
_FINANCE = _rx(
    r"investment\w*", r"equit(?:y|ies)\b", r"fundamental research", r"macro\b", r"systematic", r"fixed income",
    r"derivatives", r"etf\b", r"strategy develop\w*", r"research analyst", r"alpha\b", r"hedge fund",
    r"credit\b", r"commodit\w+", r"risk\b", r"trading\b", r"markets?\b", r"strategist", r"securities",
    r"rates\b", r"fx\b", r"options\b", r"volatility", r"futures\b")
_FINANCE_CORE = re.compile(r"invest|equit|fixed income|derivativ|hedge|securities|trading|macro", re.I)
_PRODUCT = _rx(
    r"product manag\w+", r"apm\b", r"tpm\b", r"(?:technical )?program manag\w+", r"project manag\w+",
    r"(?:product|ux|ui|ux/ui|visual|graphic|brand|interaction|motion|game|level|sound|audio|narrative|"
    r"industrial|content|experience|exterior|interior|automotive|color|studio) design\w*(?! engineer)",
    r"designers?\b", r"artists?\b", r"art\b", r"animation", r"animator\w*", r"vfx\b", r"producer\b", r"user (?:experience|research\w*)", r"ux\b",
    r"product (?:strategy|operations|analyst|owner|specialist|mgr)", r"deployment strategist",
    r"forward deployed strategist", r"solutions? architect", r"customer engineer\w*",
    r"developer (?:relations|advocate)", r"technical writ\w+", r"product\b(?! (?:security|engineer\w*|"
    r"marketing|counsel|support|quality|line|test|development engineer|design|manag|applications?))")

# Trades, service work and business roles: the noun is the job, whatever else the title says.
_NOT_TECH = _rx(
    r"technicians?\b", r"operators?\b", r"inspector\b", r"assembler\b", r"machinist\b", r"welder\b",
    r"mechanic\b", r"electrician\b", r"millwright", r"(?:truck|delivery|fleet|test|shuttle|forklift) driver\b",
    r"warehouse (?:associate|worker|lead|clerk|operations)", r"security officer", r"nurse\b", r"physician",
    r"chef\b", r"culinary", r"kitchen", r"barista", r"janitor\w*", r"loss prevention", r"injury prevention",
    r"physical\)? security", r"recruit(?:er|ers|ment)\b",
    r"recruiting (?:intern\w*|coordinator|operations|assistant|specialist|associate|co-?op)", r"coordinator\b", r"counsel\b", r"paralegal", r"accountant",
    r"receptionist", r"(?:executive|administrative|office|teaching) assistant", r"ambassador", r"buyer\b",
    r"tutor\b", r"account (?:executive|manager|development|representative|director)s?\b", r"sdr\b", r"bdr\b",
    r"copywrit\w+", r"editor\b", r"journalis\w+", r"videograph\w+", r"photograph\w+", r"creator\b",
    r"(?<!it )support specialist", r"office manager", r"sales\b(?! (?:and|&) trading| trader| engineer)")
_NOT_TECH_ANY = re.compile(r"mitarbeiter|feinoptiker|ausbildung|azubi", re.I)
# Business topics. Dropped unless a real discipline is named first:
# "Software Engineer Intern, Marketing Tech" is software; "Marketing Analytics Intern" is not.
_BIZ = _rx(
    r"talent (?:acquisition|management|partner|development|operations|brand|intern\w*|team|sourcing|specialist)",
    r"(?<!science )recruiting\b", r"human resources", r"hr\b", r"hrbp\b",
    r"people (?:ops|operations|partner|team|experience|analytics|transformation|&)",
    r"(?:ai|data|digital|corporate) (?:strategy|governance)",
    r"(?:sales|business|enterprise|market) development", r"marketing", r"communications",
    r"public relations", r"social media", r"legal\b", r"accounting", r"accounts (?:payable|receivable)",
    r"payroll", r"tax\b", r"treasury", r"audit\w*", r"procurement", r"purchasing",
    r"customer (?:success|support|service|experience|care)", r"administrative", r"workplace\b",
    r"events? (?:coordinator|manager|marketing|planner|planning|intern\w*|specialist|operations)", r"policy\b",
    r"public affairs", r"government (?:affairs|relations)", r"investor relations", r"real estate",
    r"content\b(?! (?:design|understanding))", r"community\b(?! college)", r"logisti\w+", r"immigration", r"benefits\b", r"compensation",
    r"market research", r"philanthrop\w+", r"grants?\b", r"fundrais\w+", r"import[- ]export",
    r"export control", r"trade compliance", r"facilit(?:y|ies) (?:manager|coordinator)", r"corporate access",
    r"environmental health", r"health (?:and|&) safety", r"safety specialist", r"ehs\b", r"whs\b", r"total rewards")
_BIZ_SOFT = _rx(
    r"financ\w*", r"fp&a\b", r"operations?\b", r"biz ?ops\b", r"strategy\b", r"business\b",
    r"supply (?:chain|management)", r"compliance", r"contracts?\b", r"chief of staff", r"partnerships?",
    r"go[- ]to[- ]market", r"gtm\b", r"venture\b", r"corporate development", r"planning\b", r"sourcing",
    r"capture\b", r"revenue", r"pricing", r"growth\b", r"risk manag\w*")

# Words whose discipline depends on the employer.
_W_MAKE = _rx(   # manufacturing at a hardware company, software elsewhere
    r"process engineer\w*", r"production engineer\w*", r"build engineer\w*",
    r"(?<!developer )(?<!dev )(?<!internal )(?<!ai )tooling", r"packaging engineer\w*",
    r"quality (?:engineer\w*|assurance)")
_W_PLANT = _rx(  # manufacturing at a hardware company, not a technical role elsewhere
    r"process\b", r"facilities\b", r"assembly\b", r"fabricat\w+",
    r"supplier (?:quality|development|engineer\w*)", r"supply chain engineer\w*", r"npi\b",
    r"industrialization", r"maintenance")
_W_ENG = _rx(    # general engineering at a hardware company, software elsewhere
    r"design engineer\w*", r"test engineer\w*", r"test (?:&|and) evaluation", r"integration (?:&|and) test",
    r"(?<!site )reliability engineer\w*", r"systems? engineer\w*", r"systems? integration", r"mission engineer\w*",
    r"integration engineer\w*", r"operations engineer\w*", r"field engineer\w*", r"development engineer\w*",
    r"engineering development", r"modeling", r"analysis\b", r"test\b", r"validation")
_W_SOFT = _rx(   # software unless the employer builds physical things and says nothing more
    r"infrastructure", r"platform", r"simulation", r"solutions? engineer\w*", r"forward deployed engineer\w*",
    r"(?:technical )?support engineer\w*", r"sales engineer\w*", r"tech(?:nology)?\b", r"technical\b",
    r"systems?\b", r"security\b", r"automation", r"networks?\b",
    r"data\b(?! (?:cent(?:er|re)|entry|collection|label\w*|annotat\w*))")
_WEAK = (("make", _W_MAKE), ("plant", _W_PLANT), ("eng", _W_ENG), ("soft", _W_SOFT), ("biz", _BIZ_SOFT))

_HARD_SECTORS = {"neuro", "bio", "robotics", "autonomy", "space", "defense", "chips", "energy"}
_SCIENCE_SECTORS = {"neuro", "bio", "energy", "chips", "space"}

_STRONG = (
    ("ai", _AI), ("hardware", _HARDWARE), ("robotics", _ROBOTICS), ("mech", _MECH),
    ("software", _SOFTWARE), ("science", _SCIENCE), ("data", _DATA), ("quant", _QUANT),
)
_BARE_AI = re.compile(r"a\.?i\b\.?(?! (?:research|engineer|scien|safety|agents?))", re.I)
_FUNCTION_WORD = re.compile(r"\b(?:engineer\w*|scientist|developer|research\w*|programmer|architect)\b", re.I)
_DESIGN_ROLE = re.compile(r"product manag|program manag|project manag|designer|\bux\b|\bui\b|strategist", re.I)
_ENGINEER = re.compile(r"\bengineer|\bdevelop|\btech", re.I)
# The job itself is engineering when that word heads the title: "Business Operations Engineer
# Intern" and "Core Engineering Intern" are engineering; "Engineering Operations Intern" is not.
_MAKER = re.compile(
    r"\b(?:engineer(?:s|ing)?|technologists?)\b(?=\s*(?:$|[,;:()\[\]/|–—-]|"
    r"(?:intern\w*|co-?ops?|new[\s-]?grad\w*|graduate|grad|student|apprentice\w*|trainee|fellow|"
    r"i{1,3}|[1-4]|20\d\d|summer|fall|winter|spring)\b))", re.I)


def _unnamed(title, dept, sectors, hard):
    """A field for a title that names no discipline outright."""
    research = _RESEARCH.search(title)
    product = _PRODUCT.search(title)
    if product and (not research or product.start() <= research.start()):
        return "product"
    finance = _FINANCE.search(title)
    if "quant" in sectors and (research or finance):
        return "quant"
    if research and not _BIZ_SOFT.search(title):
        if "ai" in sectors:
            return "ai"
        if sectors & _SCIENCE_SECTORS:
            return "science"
        return "ai" if sectors & {"bigtech", "robotics", "autonomy"} else "software"
    if finance and not hard and not _W_SOFT.search(title):
        return "quant" if _FINANCE_CORE.search(title) else "biz"

    found = []
    for rank, (name, rx) in enumerate(_WEAK):
        m = rx.search(title)
        if m:
            found.append((m.start(), rank, name))
    maker = _MAKER.search(title)
    if maker:
        # "Business Operations Engineer Intern": the soft business word says which team, not which job.
        found = [f for f in found if f[2] != "biz"]
    if found:
        name = min(found)[2]
        if name == "make":
            return "mech" if hard else "software"
        if name == "plant":
            return "mech" if hard or maker else "biz"
        if name == "eng":
            return "general" if hard else "software"
        if name == "soft":
            if hard and not _ENGINEER.search(title) and not (dept and _SOFTWARE.search(dept)):
                return "general"
            return "software"
        return "biz"
    if dept:
        # A business department decides only when the title does not call the job engineering:
        # Etched files its "Core Engineering Intern" under "Operations".
        if not maker and (_NOT_TECH.search(dept) or _BIZ.search(dept)):
            return "biz"
        for name, rx in _STRONG + (("product", _PRODUCT),):
            if rx.search(dept):
                return name
        if not maker and _BIZ_SOFT.search(dept):
            return "biz"
    if _ENGINEER.search(title) or (dept and _ENGINEER.search(dept)):
        return "general" if hard else "software"
    return "general"


def fields(title, dept="", sectors=()):
    """Ordered field tags for a title; ["biz"] when it is not a technical role."""
    title = title or ""
    primary = next(iter(sectors or ()), "")
    sectors = set(sectors or ())
    hard = bool(sectors & _HARD_SECTORS)
    if _NOT_TECH.search(title) or _NOT_TECH_ANY.search(title):
        return ["biz"]

    hits = []
    for rank, (name, rx) in enumerate(_STRONG):
        m = rx.search(title)
        if m:
            hits.append((m.start(), rank, name))
    m = _SOFTWARE_CASE.search(title)
    if m and not any(n == "software" for _, _, n in hits):
        hits.append((m.start(), 4, "software"))
    hits.sort()

    # A business word wins unless a real discipline was named before it:
    # "Software Engineer Intern, Marketing Tech" is software; "AI Policy Intern" is not.
    biz = _BIZ.search(title)
    if biz and not any(h[2] == "quant" for h in hits):
        before = [h for h in hits if h[0] < biz.start()]
        # A bare "AI" is a topic, not a job: it needs an engineer or a scientist beside it.
        if [h[2] for h in before] == ["ai"] and _BARE_AI.match(title, before[0][0]):
            if not _FUNCTION_WORD.search(title[:biz.start()]):
                before = []
        # ...or unless the job was called engineering first: "Forward Deployed Engineer Intern (HR Technology)".
        if not before and not any(m.start() < biz.start() for m in _MAKER.finditer(title)):
            return ["biz"]

    names = [n for _, _, n in hits]
    if not names:
        name = _unnamed(title, dept, sectors, hard)
        if name == "general":
            # Nothing to go on but what the employer mainly does.
            if primary == "chips":
                name = "hardware"
            elif primary == "bio" and not _ENGINEER.search(title):
                name = "science"
        return [name]

    # Product and design attach only when no physical discipline claimed the title:
    # a "PCB Designer" is hardware, a "Product Designer" is design.
    if not {"hardware", "mech", "robotics", "quant"} & set(names):
        if _PRODUCT.search(title) and _DESIGN_ROLE.search(title):
            names.insert(0, "product")
    # At a trading firm the finance words count; elsewhere they are too common to trust.
    if ("quant" in sectors and "quant" not in names and _FINANCE.search(title)
            and names[0] not in ("software", "hardware", "ai")):
        names.insert(0, "quant")
    # ML is a function, not a team name: surface it first whenever it is there.
    if "ai" in names and names[0] in ("software", "data", "science"):
        names.remove("ai")
        names.insert(0, "ai")

    ordered = []
    for n in names:
        if n not in ordered:
            ordered.append(n)
    return ordered[:3]


# -------------------------------------------------------------------- term

_SEASON = r"(?:summer|fall|autumn|winter|spring)"
_YEAR4 = r"(?:20\d{2}|['’]\d{2}|\d{2}['’])"
_TERM_A = re.compile(
    r"(" + _SEASON + r"(?:\s*(?:/|,|&|and|or|-|–|to)\s*" + _SEASON + r")*)\s*(?:of\s+)?(" + _YEAR4 + r")(?!\d)"
    r"(?:\s*[-–/]\s*(" + _YEAR4 + r"|\d{2})(?!\d))?", re.I)
_TERM_B = re.compile(r"(?<!\d)(20\d{2})\s+(" + _SEASON + r"(?:\s*(?:/|,|&|and|or|-|–)\s*" + _SEASON + r")*)", re.I)
_YEAR = re.compile(r"(?<![\w$#.,])(20[2-3]\d)(?![\d.,])")
_SEASON_ONLY = re.compile(
    r"\b(?:summer|autumn|winter|fall(?! (?:protection|detection))|spring(?! (?:boot|framework|mvc|cloud)))\b", re.I)
_SEASON_NAME = {"summer": "Summer", "fall": "Fall", "autumn": "Fall", "winter": "Winter", "spring": "Spring"}
_ORDER = {"Winter": 0, "Spring": 1, "Summer": 2, "Fall": 3}
# When a term can be taken as under way; a posting still up a month later is stale.
_STARTS = {"Winter": (1, 1), "Spring": (1, 15), "Summer": (6, 1), "Fall": (9, 1)}


def _year(text):
    year = int(text.strip("'’ "))
    return year + 2000 if year < 100 else year


def terms(text):
    """Cycles a title states: ["Summer 2027"], ["Spring 2027", "Summer 2027"], ["2027"], ["Summer"], []."""
    text = _CLASS_OF.sub(" ", text or "")
    found = []

    def add(seasons, year):
        if not 2020 <= year <= 2035:
            return
        for s in re.findall(_SEASON, seasons, re.I):
            label = "%s %d" % (_SEASON_NAME[s.lower()], year)
            if label not in found:
                found.append(label)

    for m in _TERM_A.finditer(text):
        year = _year(m.group(2))
        if m.group(3) and m.group(1).lower() == "winter":
            year = max(year, _year(m.group(3)))      # "Winter 2026-2027" runs into 2027
        add(m.group(1), year)
    for m in _TERM_B.finditer(text):
        add(m.group(2), int(m.group(1)))
    if found:
        return sorted(found, key=lambda t: (int(t.split()[1]), _ORDER[t.split()[0]]))
    years = sorted({m.group(1) for m in _YEAR.finditer(text) if 2024 <= int(m.group(1)) <= 2032})
    if years:
        return years[-1:]
    for m in _SEASON_ONLY.finditer(text):
        name = _SEASON_NAME[m.group(0).lower()]
        if name not in found:
            found.append(name)
    return sorted(found, key=_ORDER.get)


def upcoming(term, today, grace_days=30):
    """A season named without a year means the next one: "Summer" in December is next summer."""
    if term not in _STARTS:
        return term
    month, day = _STARTS[term]
    year = today.year
    while (today - date(year, month, day)).days > grace_days:
        year += 1
    return "%s %d" % (term, year)


# Wording that a posting takes people all year round rather than for one season.
_ALL_YEAR = re.compile(r"\byear[\s-]?round\b|\ball[\s-]year\b|\bongoing\b|\bevergreen\b", re.I)


def year_round(title, term_list=()):
    """True when a posting says it takes people all year: an open or ongoing application such as
    "General Application – Engineering (Full-Time + Internships)", or three or more seasons named,
    as in "Manufacturing Engineering Intern - Spring/Summer/Fall 2027"."""
    if _ALL_YEAR.search(title or "") or _PIPELINE.search(title or ""):
        return True
    return len({t.split()[0] for t in term_list if " " in t}) >= 3


def term_start(term):
    """The day after which a stated term counts as begun, or None when it names no year."""
    parts = term.split()
    if len(parts) == 2 and parts[0] in _STARTS:
        month, day = _STARTS[parts[0]]
        return date(int(parts[1]), month, day)
    if len(parts) == 1 and parts[0].isdigit():
        return date(int(parts[0]) + 1, 1, 1)   # a bare year is a hiring cycle: stale once the year is out
    return None


def is_past(term_list, today, grace_days=30):
    """True when every stated term began more than `grace_days` ago."""
    starts = [term_start(t) for t in term_list]
    if not starts or any(s is None for s in starts):
        return False
    return all((today - s).days > grace_days for s in starts)


# ------------------------------------------------------------------ region

_STATE_CODES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
    "OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
# Two-letter codes that are also a country in the named region: "Bangalore, IN" is India.
_REGION_CODES = {
    "canada": {"CA"},
    "europe": {"DE", "FR", "UK", "GB", "NL", "ES", "PT", "IT", "CH", "AT", "BE", "LU", "SE", "NO", "DK", "FI", "PL",
               "CZ", "RO", "HU", "GR", "BG", "RS", "HR", "EE", "LV", "LT", "UA", "IE", "IS"},
    "asia": {"IN", "CN", "JP", "KR", "SG", "TW", "HK", "AU", "NZ", "VN", "TH", "MY", "ID", "PH"},
    "other": {"MX", "BR", "AR", "CO", "CL", "PE", "CR", "UY", "IL", "AE", "SA", "QA", "EG", "ZA", "NG", "KE", "TR"},
}
_US_NAME = re.compile(
    r"\bUnited States\b|\bU\.S\.A?\.?|\b(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|"
    r"Delaware|Florida|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|"
    r"Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|"
    r"New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|"
    r"South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|Wisconsin|Wyoming|"
    r"District of Columbia|"
    r"San Francisco|Bay Area|Silicon Valley|NYC|Brooklyn|Manhattan|Seattle|Boston|Austin|Los Angeles|Chicago|"
    r"Palo Alto|Mountain View|Sunnyvale|San Jose|Menlo Park|Redwood City|San Mateo|Fremont|Hawthorne|"
    r"El Segundo|Torrance|Long Beach|Costa Mesa|Irvine|San Diego|Denver|Boulder|Pittsburgh|Arlington|Atlanta|"
    r"Dallas|Houston|Miami|Philadelphia|Detroit|Ann Arbor|Somerville|Bellevue|Redmond|Kirkland|Phoenix|"
    r"Salt Lake|Raleigh|Durham|Nashville|Minneapolis|Starbase|Cape Canaveral|Santa Clara|Cupertino|Oakland|"
    r"Berkeley|Emeryville|Alameda|Foster City|San Carlos|Burlingame|Mojave|Huntington Beach|Playa Vista|"
    r"Culver City|Santa Monica|Pasadena|Waltham|Devens|Princeton|Greenwich|Stamford|Hoboken|Jersey City|"
    r"Bala Cynwyd|Radnor|Sacramento|San Leandro|Santa Barbara|Santa Cruz|Fort Worth|Plano|Orlando|Tampa|"
    r"Charlotte|Columbus|Cincinnati|Cleveland|Indianapolis|Kansas City|Madison|Milwaukee|Albuquerque|Tucson|"
    r"Las Vegas|Reno|Honolulu|Anchorage|Huntsville|Chantilly|Herndon|Reston|McLean|Tysons|Bastrop|"
    r"McGregor|Vandenberg|Kennedy Space Center|Stennis|Broomfield|Centennial|Tempe|Scottsdale|Chandler|"
    r"Everett|Bothell|Tukwila|North America|Americas)\b", re.I)
_US_CODE = re.compile(r"\b(?:USA|US)\b")
_TRAILING_CODE = re.compile(r"(?:,\s*|\s-\s*|\s)([A-Z]{2})(?:\s+\d{5})?\s*(?:,\s*(?:USA?|United States)\s*)?$")
_CODE_ANYWHERE = re.compile(r",\s*([A-Z]{2})\b")

_COUNTRY = {
    "canada": re.compile(r"\bCanada\b|\bCAN\b|\b(?:Ontario|British Columbia|Alberta|Qu[eé]bec)\b", re.I),
    "europe": re.compile(
        r"\b(?:United Kingdom|UK|England|Scotland|Wales|Ireland|Germany|Deutschland|France|Netherlands|Spain|"
        r"Portugal|Italy|Switzerland|Austria|Belgium|Luxembourg|Sweden|Norway|Denmark|Finland|Poland|Czech\w*|"
        r"Romania|Hungary|Greece|Bulgaria|Serbia|Croatia|Estonia|Latvia|Lithuania|Ukraine|Iceland|Europe|EMEA|"
        r"EU)\b"),
    "asia": re.compile(
        r"\b(?:India|China|Japan|Korea|Singapore|Taiwan|Hong Kong|Australia|New Zealand|Vietnam|Thailand|"
        r"Malaysia|Indonesia|Philippines|APAC|APJ|ANZ|Asia)\b", re.I),
    "other": re.compile(
        r"\b(?:Mexico|Brazil|Brasil|Argentina|Colombia|Chile|Peru|Costa Rica|Uruguay|LATAM|Latin America|Israel|"
        r"UAE|United Arab Emirates|Saudi Arabia|Qatar|Egypt|South Africa|Nigeria|Kenya|Turkey|T[uü]rkiye)\b", re.I),
}
_COUNTRY3 = {
    "europe": re.compile(r"\b(?:GBR|IRL|DEU|FRA|NLD|ESP|PRT|ITA|CHE|AUT|BEL|LUX|SWE|NOR|DNK|FIN|POL|CZE|ROU|HUN|GRC|"
                         r"BGR|SRB|HRV|EST|LVA|LTU|UKR|ISL|SVK|SVN)\b"),
    "asia": re.compile(r"\b(?:IND|CHN|JPN|KOR|SGP|TWN|HKG|AUS|NZL|VNM|THA|MYS|IDN|PHL)\b"),
    "other": re.compile(r"\b(?:MEX|BRA|ARG|COL|CHL|PER|CRI|URY|ISR|ARE|SAU|QAT|EGY|ZAF|NGA|KEN|TUR|JOR|MAR)\b"),
}
_CITY = {
    "canada": re.compile(
        r"\b(?:Toronto|Vancouver|Montr[eé]al|Ottawa|Waterloo|Calgary|Edmonton|Kitchener|Mississauga)\b", re.I),
    "europe": re.compile(
        r"\b(?:London|Paris|Berlin|Munich|M[uü]nchen|Amsterdam|Dublin|Z[uü]rich|Geneva|Lausanne|Stockholm|Madrid|"
        r"Barcelona|Lisbon|Warsaw|Krak[oó]w|Prague|Vienna|Copenhagen|Oslo|Helsinki|Milan|Rome|Brussels|"
        r"Edinburgh|Manchester|Bristol|Oxford|Cambridge|Hamburg|Frankfurt|Stuttgart|Cologne|Toulouse|Lyon|"
        r"Grenoble|Eindhoven|Rotterdam|Delft|Gothenburg|Tallinn|Belgrade|Sofia|Bucharest|Budapest|Athens|"
        r"Freiburg|Clichy|Aarhus|Reykjav[ií]k|LDN|AMS)\b", re.I),
    "asia": re.compile(
        r"東京都|\b(?:Bangalore|Bengaluru|Hyderabad|Gurugram|Gurgaon|Pune|Mumbai|Chennai|Delhi|Noida|GIFT City|Shanghai|Beijing|"
        r"Shenzhen|Hangzhou|Tokyo|Osaka|Seoul|Taipei|Hsinchu|Sydney|Melbourne|Brisbane|Perth|Auckland|Hanoi|"
        r"Ho Chi Minh|Bangkok|Kuala Lumpur|Jakarta|Manila|HKG|SGP)\b", re.I),
    "other": re.compile(
        r"\b(?:S[aã]o Paulo|Mexico City|CDMX|Buenos Aires|Bogot[aá]|Santiago|Tel Aviv|Dubai|Abu Dhabi|Riyadh|"
        r"Doha|Cairo|Johannesburg|Cape Town|Lagos|Nairobi|Istanbul)\b", re.I),
}
_REMOTE = re.compile(r"\bremote\b(?!\s+sensing)|\bwork from home\b|\bvirtual\b|\banywhere\b", re.I)
_SPLIT = re.compile(r"\s*(?:;|\||/|•|\n|\bor\b|\band\b|&)\s*")


def _segment_regions(segment):
    out = set()
    for region, rx in _COUNTRY.items():
        if rx.search(segment):
            out.add(region)
    for region, rx in _COUNTRY3.items():
        if rx.search(segment):
            out.add(region)
    m = _TRAILING_CODE.search(segment) or _CODE_ANYWHERE.search(segment)
    code = m.group(1) if m and m.group(1) in _STATE_CODES else None
    us = bool(_US_NAME.search(segment) or _US_CODE.search(segment))
    for region, rx in _CITY.items():
        if region in out or not rx.search(segment):
            continue
        # "Dublin, CA" and "Vienna, VA" are American towns; "Bangalore, IN" is not.
        if code and code not in _REGION_CODES[region]:
            us = True
        elif not us:
            out.add(region)
    if us or (code and not out):
        out.add("us")
    return out


def regions(location):
    """(region codes, remote?) for a location string."""
    text = location or ""
    found = set()
    for segment in _SPLIT.split(text):
        if segment.strip():
            found |= _segment_regions(segment.strip())
    order = ("us", "canada", "europe", "asia", "other")
    return [r for r in order if r in found], bool(_REMOTE.search(text))


# ---------------------------------------------------------------- classify

def level(title, hint=""):
    """(kind, None) for a student-level posting, or (None, reason).

    kind may come back as "entry": entry-level by convention, which the caller
    keeps only when the role turns out to be technical.
    """
    title = title or ""
    hint = (hint or "").replace("_", " ")
    intern = _INTERN.search(title)
    newgrad = _NEWGRAD.search(title)
    if _NO_INTERNS.search(title) or _PIPELINE_ALWAYS.search(title):
        return None, "pipeline"
    if _PIPELINE.search(title) and not (intern or newgrad):
        return None, "pipeline"     # an interest form, unless it is how the firm takes its interns
    if _STAFF_ALWAYS.search(title):
        return None, "staff"
    staff = _STAFF.search(title)
    channel = False
    if staff and not intern:
        channel = bool(_CHANNEL.fullmatch(staff.group()) and _HIRED.search(title, 0, staff.start())
                       and not _RUNS.search(title))
        if not channel:
            return None, "staff"
    if _SENIOR.search(title) and not (intern or newgrad):
        return None, "senior"
    manager = _MANAGER.search(title)      # blocks everything but an explicit student word

    if _PROGRAM.search(title) and not manager:
        return "program", None
    if intern:
        return "intern", None
    if _FELLOWSHIP.search(title) and not _NOT_FELLOW.search(title) and not manager:
        return "fellowship", None
    if newgrad:
        return "newgrad", None
    if _HINT_PROGRAM.search(hint) and not manager:
        return "program", None
    if _HINT_INTERN.search(hint):
        return "intern", None
    if channel:
        return "newgrad", None
    if manager:
        return None, "senior"
    if _HINT_EXPERIENCED.search(hint):
        return None, "experienced"
    if _HINT_NEWGRAD.search(hint):
        return "newgrad", None
    if _FELLOW_WORD.search(title) and not _NOT_FELLOW.search(title) and terms(title):
        return "fellowship", None       # "Optical Engineering Fellow, Winter/Spring 2027"
    if _JUNIOR.search(title) or _HINT_ENTRY.search(hint):
        return "entry", None
    return None, "experienced"


def degree(title, hint=""):
    text = "%s %s" % (title or "", hint or "")
    out = []
    if _PHD.search(text):
        out.append("phd")
    if _MASTERS.search(text) or _MASTERS_CASE.search(text):
        out.append("masters")
    if _MBA.search(text):
        out.append("mba")
    if _UNDERGRAD.search(text) or _UNDERGRAD_CASE.search(text):
        out.append("undergrad")
    return out


def class_years(title, today=None):
    """Class years a title names, in words or as "Class of 2029" counted from this academic year."""
    title = title or ""
    out = [name for name, rx in _YEARS if rx.search(title)]
    m = _CLASS_OF.search(title)
    if m and today:
        senior = today.year + (1 if today.month >= 7 else 0)     # the class that graduates this academic year
        for year in re.findall(r"20\d{2}", m.group(1)):
            away = int(year) - senior
            if 0 <= away <= 3 and _YEAR_ORDER[3 - away] not in out:
                out.append(_YEAR_ORDER[3 - away])
    return sorted(out, key=_YEAR_ORDER.index)


def classify(posting, sectors=(), today=None, include_business=False):
    """(record, None) for a student-level posting, or (None, reason)."""
    today = today or date.today()
    title = re.sub(r"\s+", " ", posting.get("title") or "").strip()
    hint = posting.get("hint") or ""
    kind, reason = level(title, hint)
    if kind is None:
        return None, reason
    field_list = fields(title, posting.get("dept") or "", sectors)
    if field_list == ["biz"] and kind in ("program", "fellowship") and posting.get("dept"):
        # Some firms file their fellowships under Business Development.
        # Still reject business functions named in the title itself.
        field_list = fields(title, sectors=sectors)
    if field_list == ["biz"] and not include_business:
        return None, "business"
    if kind == "entry":
        if field_list[0] in ("general", "biz"):
            return None, "experienced"
        kind = "newgrad"
    if kind in ("fellowship", "program") and field_list == ["general"]:
        # A firm's own program with no discipline in its name is about what the firm does.
        for sector in ("ai", "quant"):
            if sector in set(sectors or ()):
                field_list = [sector]
                break
    term_list = terms(title) or terms(hint)
    if is_past(term_list, today):
        return None, "past-term"
    term_list = [upcoming(t, today) for t in term_list]
    region_list, remote = regions(posting.get("location") or "")
    if not region_list and posting.get("country"):
        region_list, _ = regions(posting["country"])
    if not region_list and re.search(r"\b(?:in.office|on.site)\b", posting.get("location") or "", re.I):
        region_list, _ = regions(title.rsplit(" - ", 1)[-1])
    record = {
        "id": posting["id"],
        "title": title,
        "url": posting["url"],
        "location": re.sub(r"\s+", " ", posting.get("location") or "").strip(),
        "posted": posting.get("posted"),
        "kind": kind,
        "fields": field_list,
        "terms": term_list,
        "regions": region_list,
    }
    if _COOP.search(title):
        record["coop"] = True
    if remote:
        record["remote"] = True
    deg = degree(title, hint)
    if deg:
        record["degree"] = deg
    years = class_years(title, today)
    if years:
        record["years"] = years
    if posting.get("pay"):
        record["pay"] = str(posting["pay"])[:60]
    return record, None
