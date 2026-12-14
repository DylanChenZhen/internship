/* Reads data.json and draws the page. No framework and no build step: every
   string from the data goes in as text, never as markup, and every link is
   checked to be http(s) before it is used. */
(function () {
  "use strict";

  var KIND = { intern: "Internship", newgrad: "New grad", fellowship: "Fellowship", program: "Program" };
  var FIELD = {
    ai: "AI & ML", software: "Software", quant: "Quant & trading", hardware: "Hardware & embedded",
    robotics: "Robotics & controls", mech: "Mechanical & aerospace", science: "Science & neuro",
    data: "Data", general: "General"
  };
  var SECTOR = {
    ai: "AI", neuro: "Neurotech", bio: "Biotech & health", robotics: "Robotics",
    autonomy: "Autonomy & vehicles", space: "Space & aviation", defense: "Defense", chips: "Chips & hardware",
    energy: "Energy & climate", quant: "Trading firms & funds", bigtech: "Big tech", software: "Software"
  };
  var REGION = { us: "United States", canada: "Canada", europe: "Europe", asia: "Asia-Pacific", other: "Elsewhere", remote: "Remote" };
  var YEAR = { hs: "High school", "first-year": "First-years", sophomore: "Sophomores", junior: "Juniors", senior: "Seniors", grad: "Grad students" };
  var STATUS = {
    open: "Taking applications", upcoming: "Opening soon", rolling: "Open all year",
    tba: "Dates not announced yet", unconfirmed: "Not confirmed recently", closed: "Closed for this cycle"
  };
  var STATUS_ORDER = ["open", "upcoming", "rolling", "tba", "unconfirmed", "closed"];
  var STATUS_NOTE = {
    rolling: "No fixed deadline: these review applications as they arrive, or run several cohorts a year.",
    tba: "The organiser had not posted the next round on the day each was checked. Open one to see when it usually runs.",
    unconfirmed: "These had no date to go on when they were last checked, and that was a while ago. Look at the official page before counting on them.",
    closed: "Kept here so you know they exist and when to look again."
  };
  var ABOUT = {
    jobs: "Internships, co-ops, new-grad roles and company fellowships open today. Competitive roles fill fast, so an internship or new-grad posting leaves this list 30 days after it went up, unless it is open all year. A role offered in several cities is one line, and a red dot marks anything listed in the last three days. Most postings never say which term they are for, so picking a term also picks Not stated and that year with no season; switch those off to see only the roles that name the term.",
    insight: "Short programs that firms run to meet students early, most of them for first- and second-years: Jane Street's FTTP and INSIGHT, Optiver's FutureFocus and others like them. Jane Street's sessions are read from its own site every day.",
    startup: "Fellowships, grants, accelerators and student venture programs, for starting something of your own or working at a very young company.",
    research: "Summer research programs, lab internships and research fellowships: AI and computer science labs, neuroscience, national labs, NASA and CERN.",
    community: "Campus ambassador and student-leader programs that companies run (Grok, Claude, Cursor and others), student developer communities, and scholarships and awards. Most ambassador programs take applications all year and pay in credits, swag or a small stipend.",
    companies: "Each company links to its job boards. Counts show student roles in Jobs. Search results can miss postings, and a failed or incomplete read may include roles from an earlier check."
  };
  var COVERAGE = {
    pending: "Awaiting first read", failed: "Could not read", incomplete: "Incomplete read",
    empty: "Rechecking empty board", search: "Search results only"
  };
  var TRACKS = ["insight", "startup", "research", "community"];
  var PAGE = 150;

  var D = null;
  var TODAY = localDay();
  var state = { tab: "jobs", q: "", sort: "new", shown: PAGE, open: null, filters: false, sel: { jobs: {}, prog: {} } };

  function $(id) { return document.getElementById(id); }

  function el(tag, attrs) {
    var node = document.createElement(tag), k, i, child;
    for (k in attrs || {}) {
      var v = attrs[k];
      if (v == null || v === false) continue;
      if (k === "text") node.textContent = v;
      else if (k === "class") node.className = v;
      else if (k === "href") node.setAttribute("href", /^https?:\/\//i.test(v) || v.charAt(0) === "#" ? v : "#");
      else if (k.slice(0, 2) === "on") node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (i = 2; i < arguments.length; i++) {
      child = arguments[i];
      if (child == null || child === false) continue;
      node.appendChild(child.nodeType ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function out(href, text, cls) {
    return el("a", { href: href, class: cls, target: "_blank", rel: "noopener", text: text });
  }

  /* ------------------------------------------------------------- dates */

  function localDay() {
    var d = new Date();
    return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
  }
  function utc(iso) { return Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)); }
  function daysBetween(from, to) { return Math.round((utc(to) - utc(from)) / 86400000); }
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function day(iso, withYear) {
    var text = MONTHS[+iso.slice(5, 7) - 1] + " " + (+iso.slice(8, 10));
    return withYear || iso.slice(0, 4) !== TODAY.slice(0, 4) ? text + ", " + iso.slice(0, 4) : text;
  }
  function shortDay(iso) { return MONTHS[+iso.slice(5, 7) - 1] + " " + (+iso.slice(8, 10)); }
  function num(n) { return n.toLocaleString("en-US"); }
  function left(days) { return days === 0 ? "closes today" : days === 1 ? "1 day left" : days + " days left"; }

  /* The later of the day the employer posted a role and the day it first appeared here. */
  function since(row) { return (row.n || "") > (row.p || "") ? row.n : (row.p || row.n || null); }
  function age(row) {
    var s = since(row);
    if (!s) return "";
    var d = daysBetween(s, D.today);
    if (d <= 0) return "today";
    if (d < 7) return d + "d";
    if (d < 60) return Math.floor(d / 7) + "w";
    return Math.floor(d / 30) + "mo";
  }
  function recent(row, days) { var s = since(row); return !!s && daysBetween(s, D.today) <= days; }

  /* A program's status on the reader's day, which may be later than the build's. */
  function statusNow(p) {
    if (p.live && p.sessions && p.sessions.length) {
      // The earliest deadline belongs to one session. Others may still be open.
      p.sessions = p.sessions.filter(function (s) { return !s.deadline || s.deadline >= TODAY; });
      var dates = p.sessions.map(function (s) { return s.deadline; }).filter(Boolean).sort();
      var places = p.sessions.map(function (s) { return s.where; }).filter(Boolean);
      p.location = Array.from(new Set(places)).sort().join(", ");
      p.deadline = dates[0];
      return p.deadline ? "open" : p.sessions.length ? "rolling" : "closed";
    }
    if (p.status === "open" && p.deadline && daysBetween(TODAY, p.deadline) < 0) return "closed";
    if (p.status === "upcoming" && p.opens && daysBetween(TODAY, p.opens) <= 0) {
      return p.deadline && daysBetween(TODAY, p.deadline) < 0 ? "closed" : "open";
    }
    return p.status;
  }

  /* ------------------------------------------------------------ facets */

  function pairs(map) { return Object.keys(map).map(function (k) { return [k, map[k]]; }); }

  var JOB_FACETS = [
    { key: "kind", name: "Type", opts: [["intern", "Internships"], ["newgrad", "New grad"], ["fellowship", "Fellowships"], ["program", "Programs"]],
      get: function (r) { return [r.k]; } },
    { key: "field", name: "Field", opts: pairs(FIELD), get: function (r) { return r.f; } },
    { key: "sector", name: "Industry", opts: pairs(SECTOR), get: function (r) { var c = D.companies[r.c]; return c ? c.s : []; } },
    { key: "term", name: "Term", opts: [], get: function (r) { return r.m.length ? r.m : ["none"]; } },
    { key: "region", name: "Where", opts: pairs(REGION), get: function (r) { return r.w ? r.r.concat("remote") : r.r; } },
    { key: "level", name: "Degree", opts: [["open", "Undergrad or not stated"], ["masters", "Master's"], ["phd", "PhD"], ["mba", "MBA"]],
      get: function (r) {
        var g = r.g || [], v = g.filter(function (x) { return x !== "undergrad"; });
        if (!g.length || g.indexOf("undergrad") >= 0) v.push("open");
        return v;
      } },
    { key: "seen", name: "Listed", opts: [["week", "In the last week"], ["allyear", "Open all year"]],
      get: function (r) { return r.a ? ["allyear"] : recent(r, 7) ? ["week"] : []; } }
  ];
  /* Roles up more than two weeks that stay only because they take people all year would bury the
     new ones, so they are listed only when "Open all year" is picked. */
  function setAside(row, sel) { return !!row.a && (sel.seen || []).indexOf("allyear") < 0; }
  function listed() { return D.roles.filter(function (r) { return !r.a; }); }
  var ALL_YEARS = ["first-year", "sophomore", "junior", "senior", "grad"];
  var PROG_FACETS = [
    { key: "status", name: "Status", opts: [["open", "Open now"], ["upcoming", "Opening soon"], ["rolling", "All year"], ["tba", "Not announced"], ["unconfirmed", "Not confirmed"], ["closed", "Closed"]],
      get: function (p) { return [p._st]; } },
    { key: "year", name: "For", opts: pairs(YEAR),
      get: function (p) { var y = p.years || ["any"]; return y.indexOf("any") >= 0 ? ALL_YEARS : y; } },
    { key: "field", name: "Field", opts: pairs(FIELD), get: function (p) { return p.fields || []; } }
  ];

  function facetsFor(tab) { return tab === "jobs" ? JOB_FACETS : tab === "companies" ? [] : PROG_FACETS; }
  function selFor(tab) { return state.sel[tab === "jobs" ? "jobs" : "prog"]; }

  function values(row, facet) {
    var cache = row._v || (row._v = {});
    return cache[facet.key] || (cache[facet.key] = facet.get(row));
  }
  function passes(row, facets, sel, except) {
    for (var i = 0; i < facets.length; i++) {
      var f = facets[i], chosen = sel[f.key];
      if (f.key === except || !chosen || !chosen.length) continue;
      var have = values(row, f), hit = false;
      for (var j = 0; j < chosen.length; j++) if (have.indexOf(chosen[j]) >= 0) { hit = true; break; }
      if (!hit) return false;
    }
    return true;
  }
  function hay(row) {
    if (row._h) return row._h;
    var parts = row.t ? [row.c, row.t, row.l.map(function (l) { return l[0]; }).join(" "), row.m.join(" ")]
      : [row.name, row.org, row.summary, row.type, row.location, (row.topics || []).join(" "), row.audience];
    return (row._h = parts.join(" ").toLowerCase());
  }
  function found(row, words) {
    var text = hay(row);
    for (var i = 0; i < words.length; i++) if (text.indexOf(words[i]) < 0) return false;
    return true;
  }
  function words() { return state.q.toLowerCase().split(/\s+/).filter(Boolean); }

  function drawFacets(rows) {
    var host = $("facets"), facets = facetsFor(state.tab), sel = selFor(state.tab), w = words();
    host.textContent = "";
    var searched = rows.filter(function (r) { return found(r, w); });
    facets.forEach(function (f) {
      var counts = {};
      searched.forEach(function (r) {
        if (!passes(r, facets, sel, f.key) || (f.key !== "seen" && setAside(r, sel))) return;
        values(r, f).forEach(function (v) { counts[v] = (counts[v] || 0) + 1; });
      });
      var chosen = sel[f.key] || [];
      var opts = el("div", { class: "facet-opts" });
      f.opts.forEach(function (o) {
        var n = counts[o[0]] || 0, on = chosen.indexOf(o[0]) >= 0;
        if (!n && !on && f.opts.length > 6) return;       // a long list hides what is not there
        opts.appendChild(el("button", {
          class: "opt" + (n ? "" : " is-empty"), type: "button", "aria-pressed": on ? "true" : "false",
          onclick: function () { toggle(f.key, o[0]); }
        }, o[1], el("i", { text: num(n) })));
      });
      if (opts.childNodes.length) host.appendChild(el("div", { class: "facet" }, el("span", { class: "facet-name", text: f.name }), opts));
    });
    var on = facets.reduce(function (sum, f) { return sum + (sel[f.key] || []).length; }, 0);
    $("clear").hidden = !(on || state.q);
    var switcher = $("filters-toggle");       // only shown on small screens
    switcher.hidden = !facets.length;
    switcher.textContent = (state.filters ? "Hide filters" : "Filters") + (on ? " (" + on + " on)" : "");
    switcher.setAttribute("aria-expanded", state.filters ? "true" : "false");
    host.classList.toggle("is-collapsed", !state.filters);
  }

  /* Most postings never say which term they are for, and many give only a year, so a term picked
     on its own would hide more than half of the list. The first term picked therefore brings
     "Not stated" and its bare year along as ordinary choices: they show as picked, either can be
     switched off, and they leave again with the last term unless the reader picked them too. */
  var brought = [];
  function isSeason(value) { return value.indexOf(" ") > 0; }
  function termPartners(value) {
    var year = value.split(" ")[1];
    return JOB_FACETS[3].opts.map(function (o) { return o[0]; }).filter(function (v) { return v === "none" || v === year; });
  }

  function toggle(key, value) {
    var sel = selFor(state.tab), list = sel[key] || (sel[key] = []), i = list.indexOf(value), on = i < 0;
    if (on) list.push(value); else list.splice(i, 1);
    if (key === "term" && !isSeason(value)) {
      brought = brought.filter(function (v) { return v !== value; });     // the reader's own choice from here on
    } else if (key === "term") {
      var seasons = list.filter(isSeason).length;
      if (on && seasons === 1) {
        termPartners(value).forEach(function (v) { if (list.indexOf(v) < 0) { list.push(v); brought.push(v); } });
      } else if (!on && seasons === 0) {
        sel[key] = list.filter(function (v) { return brought.indexOf(v) < 0; });
        brought = [];
      }
    }
    state.shown = PAGE;
    draw();
  }

  /* -------------------------------------------------------------- jobs */

  function jobRow(r) {
    var first = r.l[0];
    var tags = [KIND[r.k]].concat(r.f.map(function (f) { return FIELD[f] || f; }));
    (r.g || []).forEach(function (g) { tags.push(g === "phd" ? "PhD" : g === "masters" ? "Master's" : g === "mba" ? "MBA" : "Undergraduate"); });
    (r.y || []).forEach(function (y) { tags.push(YEAR[y] || y); });
    if (r.o) tags.push("Co-op");
    if (r.a) tags.push("Open all year");
    if (r.$) tags.push(r.$);
    var loc = el("span", { class: "row-loc" }, first[0] || (r.w ? "Remote" : ""));
    var li = el("li", { class: "row" + (recent(r, 3) ? " is-new" : "") },
      el("span", { class: "row-co", text: r.c }),
      el("span", { class: "row-main" }, out(first[1], r.t, "row-title"), el("span", { class: "row-tags", text: tags.join(", ") })),
      loc,
      el("span", { class: "row-term", text: r.m.join(", ") }),
      el("span", { class: "row-age", text: age(r), title: since(r) ? "Listed " + day(since(r), true) : null }));
    if (r.l.length > 1) {
      var places = null;
      loc.appendChild(document.createTextNode(" "));
      loc.appendChild(el("button", {
        class: "plain", type: "button", "aria-expanded": "false", text: "and " + (r.l.length - 1) + " more",
        onclick: function (e) {
          if (places) { places.remove(); places = null; e.target.setAttribute("aria-expanded", "false"); return; }
          places = el("ul", { class: "places" });
          r.l.forEach(function (l) { places.appendChild(el("li", null, out(l[1], l[0] || "Location not given"))); });
          li.appendChild(places);
          e.target.setAttribute("aria-expanded", "true");
        }
      }));
    }
    return li;
  }

  function drawJobs() {
    var w = words(), sel = selFor("jobs");
    var rows = D.roles.filter(function (r) { return found(r, w) && passes(r, JOB_FACETS, sel) && !setAside(r, sel); });
    if (state.sort === "company") {
      rows.sort(function (a, b) { return a.c.toLowerCase() < b.c.toLowerCase() ? -1 : a.c.toLowerCase() > b.c.toLowerCase() ? 1 : a.t < b.t ? -1 : 1; });
    }
    var list = $("list");
    list.textContent = "";
    var total = D.roles.filter(function (r) { return !setAside(r, sel); }).length;
    $("count").textContent = rows.length === total ? num(rows.length) + " roles" : num(rows.length) + " of " + num(total) + " roles";
    if (!rows.length) {
      list.appendChild(el("p", { class: "empty", text: "Nothing matches those filters today. Remove one, or clear them all to see every role." }));
      $("more").hidden = true;
      return;
    }
    list.appendChild(el("div", { class: "heads", "aria-hidden": "true" },
      el("span", { text: "Company" }), el("span", { text: "Role" }), el("span", { text: "Location" }), el("span", { text: "Term" }), el("span", { text: "Listed" })));
    var ul = el("ul", { class: "rows" });
    rows.slice(0, state.shown).forEach(function (r) { ul.appendChild(jobRow(r)); });
    list.appendChild(ul);
    var rest = rows.length - state.shown;
    $("more").hidden = rest <= 0;
    if (rest > 0) $("more").textContent = "Show " + num(Math.min(rest, PAGE * 2)) + " more";
  }

  /* ---------------------------------------------------------- programs */

  function yearsText(p) {
    var y = p.years || ["any"];
    if (y.indexOf("any") >= 0) return "Any year";
    return y.map(function (k) { return YEAR[k] || k; }).join(", ");
  }

  function when(p) {
    var st = p._st, d;
    if (st === "open" && p.deadline) {
      d = daysBetween(TODAY, p.deadline);
      return el("span", { class: "prog-when" + (d <= 7 ? " near" : "") }, el("b", { text: shortDay(p.deadline) }),
        el("small", { text: left(d) + (p.secondhand ? ", unconfirmed" : "") }));
    }
    var checked = p.verified_at ? el("small", { text: "checked " + shortDay(p.verified_at) }) : null;
    if (st === "open") return el("span", { class: "prog-when quiet" }, el("b", { text: "Open" }), el("small", { text: "no deadline given" }), checked);
    if (st === "upcoming") {
      return el("span", { class: "prog-when quiet" }, el("b", { text: "Opens " + shortDay(p.opens) }),
        p.deadline ? el("small", { text: "closes " + shortDay(p.deadline) }) : null);
    }
    if (st === "rolling") return el("span", { class: "prog-when quiet" }, el("b", { text: "Any time" }), checked);
    if (st === "tba") return el("span", { class: "prog-when quiet" }, el("b", { text: "Not yet" }), checked);
    if (st === "unconfirmed") return el("span", { class: "prog-when quiet" }, el("b", { text: "Re-check" }), p.verified_at ? el("small", { text: "last checked " + day(p.verified_at) }) : null);
    return el("span", { class: "prog-when quiet" }, el("b", { text: "Closed" }), p.deadline ? el("small", { text: "was " + day(p.deadline) }) : checked);
  }

  function fact(dl, name, value) {
    if (!value) return;
    dl.appendChild(el("dt", { text: name }));
    dl.appendChild(value.nodeType ? el("dd", null, value) : el("dd", { text: value }));
  }

  function programRow(p) {
    var more = el("div", { class: "prog-more" });
    var node = el("details", { class: "prog", id: "p-" + p.id },
      el("summary", null,
        when(p),
        el("span", { class: "prog-main" }, el("span", { class: "prog-name", text: p.name }), el("span", { class: "prog-org", text: p.org }),
          el("span", { class: "prog-sum", text: p.summary || "" })),
        el("span", { class: "prog-meta" }, el("span", { class: "who", text: yearsText(p) }), p.location ? el("span", { text: p.location }) : null),
        el("span", { class: "prog-toggle", "aria-hidden": "true" })),
      more);
    var filled = false;
    function fill() {
      if (filled) return;
      filled = true;
      var body = el("div"), dl = el("dl", { class: "facts" });
      if (p.sessions && p.sessions.length) {
        var ul = el("ul");
        p.sessions.forEach(function (s) {
          var bits = [s.where, s.dates, s.deadline ? "apply by " + day(s.deadline) : "no deadline"].filter(Boolean);
          ul.appendChild(el("li", { text: bits.join(", ") }));
        });
        fact(dl, "Sessions", ul);
      }
      fact(dl, "Who", p.audience);
      fact(dl, "Requirements", p.restrictions);
      fact(dl, "Kind", p.type);
      fact(dl, "Runs", p.program_dates || p.cycle);
      fact(dl, "Length", p.duration);
      fact(dl, "Pays", p.award);
      fact(dl, "Applications", p.opens && p._st !== "closed"
        ? (daysBetween(TODAY, p.opens) > 0 ? "open " : "opened ") + day(p.opens, true) + (p.deadline ? ", close " + day(p.deadline, true) : "") : null);
      fact(dl, "Usual timing", p.typical);
      fact(dl, "Note", p.note);
      body.appendChild(dl);
      var acts = el("p", { class: "acts" });
      var canApply = p._st === "open" || p._st === "rolling";
      if (p.apply_url && canApply) acts.appendChild(out(p.apply_url, "Apply", "go"));
      if (p.url && !(p.apply_url === p.url && canApply)) acts.appendChild(out(p.url, "Official page"));
      var how = p.live ? "Read from the organiser's site " : p.secondhand ? "Not checked against the official page text; looked at " : "Checked against the official page ";
      acts.appendChild(el("span", { class: "checked", text: how + day(p.verified_at || D.today, true) }));
      body.appendChild(acts);
      more.appendChild(body);
    }
    node.addEventListener("toggle", function () { if (node.open) fill(); });
    if (state.open === p.id) { node.open = true; fill(); }
    return node;
  }

  function drawPrograms(track) {
    var w = words(), sel = selFor(track);
    var mine = D.programs.filter(function (p) { return p.track === track; });
    var rows = mine.filter(function (p) { return found(p, w) && passes(p, PROG_FACETS, sel); });
    var list = $("list");
    list.textContent = "";
    $("more").hidden = true;
    $("count").textContent = rows.length === mine.length ? num(rows.length) + " programs" : num(rows.length) + " of " + num(mine.length) + " programs";
    if (!rows.length) {
      list.appendChild(el("p", { class: "empty", text: "No program matches those filters. Remove one, or clear them all." }));
      return;
    }
    STATUS_ORDER.forEach(function (st) {
      var group = rows.filter(function (p) { return p._st === st; });
      if (!group.length) return;
      if (st === "open") group.sort(function (a, b) {
        return (a.deadline || "9999").localeCompare(b.deadline || "9999");
      });
      list.appendChild(el("h2", { class: "group" }, STATUS[st], el("small", { text: num(group.length) })));
      if (STATUS_NOTE[st]) list.appendChild(el("p", { class: "group-note", text: STATUS_NOTE[st] }));
      group.forEach(function (p) { list.appendChild(programRow(p)); });
    });
    if (state.open) {
      var target = $("p-" + state.open);
      state.open = null;
      if (target) target.scrollIntoView({ block: "center" });
    }
  }

  /* --------------------------------------------------------- companies */

  function drawCompanies() {
    var w = words(), list = $("list"), names = Object.keys(D.companies);
    list.textContent = "";
    $("more").hidden = true;
    names = names.filter(function (n) {
      var text = (n + " " + D.companies[n].s.map(function (s) { return SECTOR[s] || s; }).join(" ")).toLowerCase();
      return w.every(function (x) { return text.indexOf(x) >= 0; });
    });
    var direct = (D.direct || []).filter(function (d) {
      var text = (d.name + " " + (SECTOR[d.sector] || "")).toLowerCase();
      return w.every(function (x) { return text.indexOf(x) >= 0; });
    });
    $("count").textContent = num(names.length) + " tracked automatically · " + num(direct.length) + " to check by hand";
    Object.keys(SECTOR).forEach(function (sector) {
      var group = names.filter(function (n) { return D.companies[n].s[0] === sector; });
      if (!group.length) return;
      group.sort(function (a, b) { return a.toLowerCase() < b.toLowerCase() ? -1 : 1; });
      var openHere = group.reduce(function (sum, n) { return sum + D.companies[n].n; }, 0);
      list.appendChild(el("h2", { class: "group" }, SECTOR[sector], el("small", { text: num(group.length) + " companies, " + num(openHere) + " roles open" })));
      var ul = el("ul", { class: "cos" });
      group.forEach(function (n) {
        var c = D.companies[n];
        var links = el("span");
        [c.u].concat(c.more || []).forEach(function (url, i) {
          var label = i ? "Board " + (i + 1) : n;
          var link = out(url, label);
          if (i) link.setAttribute("aria-label", n + ", " + label);
          links.appendChild(i ? el("small", null, link) : link);
          if (c.status && c.status[i]) links.appendChild(el("small", { text: COVERAGE[c.status[i]] }));
        });
        ul.appendChild(el("li", { class: c.n ? "has" : null }, links, el("span", { class: "n", text: c.n ? String(c.n) : "" })));
      });
      list.appendChild(ul);
    });
    if (direct.length) {
      list.appendChild(el("h2", { class: "group" }, "Check these yourself", el("small", { text: num(direct.length) + " employers" })));
      list.appendChild(el("p", { class: "group-note", text: "The tracker does not read these boards. Each link goes to the employer's student or careers page." }));
      var dl = el("ul", { class: "cos" });
      direct.forEach(function (d) { dl.appendChild(el("li", null, out(d.url, d.name), el("span", { class: "n", text: SECTOR[d.sector] || "" }))); });
      list.appendChild(dl);
    }
    if (!names.length && !direct.length) list.appendChild(el("p", { class: "empty", text: "No company by that name is tracked yet. The link at the bottom of the page explains how to add one." }));
  }

  /* --------------------------------------------------------------- top */

  function drawTop() {
    var s = D.stats, open = D.programs.filter(function (p) { return p._st === "open"; });
    var tally = $("tally");
    tally.textContent = "";
    tally.appendChild(el("b", { text: num(s.roles) }));
    tally.appendChild(document.createTextNode(" open roles at "));
    tally.appendChild(el("b", { text: num(s.hiring) }));
    tally.appendChild(document.createTextNode(" companies and "));
    tally.appendChild(el("b", { text: num(open.length) }));
    tally.appendChild(document.createTextNode(" programs taking applications, as of " + day(D.today, true) + "."));

    var soon = open.filter(function (p) { return p.deadline; }).sort(function (a, b) { return a.deadline < b.deadline ? -1 : a.deadline > b.deadline ? 1 : 0; }).slice(0, 5);
    var ol = $("soon");
    ol.textContent = "";
    soon.forEach(function (p) {
      var d = daysBetween(TODAY, p.deadline);
      ol.appendChild(el("li", { class: d <= 7 ? "near" : null },
        el("time", { datetime: p.deadline, text: shortDay(p.deadline) }),
        el("a", { href: "#tab=" + p.track + "&open=" + encodeURIComponent(p.id) }, p.name,
          el("small", { text: p.org + ", " + left(d) + (p.secondhand ? ", date unconfirmed" : "") }))));
    });
    if (!soon.length) ol.appendChild(el("li", null, el("span"), el("span", { text: "No dated deadlines in the list right now." })));

    $("n-jobs").textContent = num(listed().length);
    TRACKS.forEach(function (t) { $("n-" + t).textContent = num(D.programs.filter(function (p) { return p.track === t; }).length); });
    $("n-companies").textContent = num(Object.keys(D.companies).length + (D.direct || []).length);
    var stamp = new Date(D.checked || D.generated), coverage = s.coverage || {};
    var details = Object.keys(COVERAGE).filter(function (k) { return coverage[k]; }).map(function (k) {
      return COVERAGE[k] + " (" + num(coverage[k]) + ")";
    });
    $("stamp").textContent = (D.checked ? "Boards checked " : "Site built ") +
      stamp.toLocaleString("en-US", { dateStyle: "long", timeStyle: "short" }) + ". " +
      num(s.boards) + " job boards" + (details.length ? " · " + details.join(" · ") : "") + ".";
  }

  /* -------------------------------------------------------------- draw */

  function draw() {
    var tab = state.tab;
    var strip = $("tabs");
    Array.prototype.forEach.call(strip.children, function (b) {
      if (b.getAttribute("data-tab") !== tab) { b.removeAttribute("aria-current"); return; }
      b.setAttribute("aria-current", "true");
      // On a narrow screen the strip scrolls sideways: keep the current tab in sight.
      var left = b.offsetLeft - strip.offsetLeft;
      if (left < strip.scrollLeft || left + b.offsetWidth > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = Math.max(0, left - 24);
    });
    $("about").textContent = ABOUT[tab];
    if (tab === "insight" && D.roles.some(function (r) { return r.k === "program"; })) {
      $("about").appendChild(el("a", { href: "#tab=jobs&kind=program", text: " See programs on employer job boards." }));
    }
    $("sort-wrap").hidden = tab !== "jobs";
    $("q").placeholder = tab === "jobs" ? "Search roles, companies, cities" : tab === "companies" ? "Search companies" : "Search programs";
    if ($("q").value !== state.q) $("q").value = state.q;
    $("sort").value = state.sort;
    if (tab === "jobs") { drawFacets(D.roles); drawJobs(); }
    else if (tab === "companies") { drawFacets([]); $("clear").hidden = !state.q; drawCompanies(); }
    else { drawFacets(D.programs.filter(function (p) { return p.track === tab; })); drawPrograms(tab); }
    save();
  }

  function save() {
    var parts = ["tab=" + state.tab], sel = selFor(state.tab), key;
    if (state.q) parts.push("q=" + encodeURIComponent(state.q));
    if (state.sort !== "new" && state.tab === "jobs") parts.push("sort=" + state.sort);
    if (state.tab !== "companies") for (key in sel) if (sel[key].length) parts.push(key + "=" + sel[key].map(encodeURIComponent).join(","));
    var hash = parts.length === 1 && state.tab === "jobs" ? "" : "#" + parts.join("&");
    if (hash !== location.hash) history.replaceState(null, "", hash || location.pathname + location.search);
  }

  function load() {
    var raw = location.hash.replace(/^#/, ""), sel, known;
    state.q = ""; state.sort = "new"; state.open = null; state.shown = PAGE;
    brought = [];                       // whatever an address names was chosen on purpose
    var seen = Object.create(null);
    raw.split("&").forEach(function (pair) {
      var i = pair.indexOf("="), k = i < 0 ? pair : pair.slice(0, i), v = i < 0 ? "" : pair.slice(i + 1);
      try { v = decodeURIComponent(v); } catch (e) { return; }
      seen[k] = v;
    });
    state.tab = Object.prototype.hasOwnProperty.call(ABOUT, seen.tab || "") ? seen.tab : "jobs";
    if (seen.q) state.q = seen.q.slice(0, 80);
    if (seen.sort === "company") state.sort = "company";
    if (seen.open) state.open = seen.open;
    sel = selFor(state.tab);
    known = facetsFor(state.tab);
    known.forEach(function (f) { sel[f.key] = seen[f.key] ? seen[f.key].split(",").filter(Boolean).slice(0, 20) : []; });
  }

  function start(data) {
    D = data;
    D.programs.forEach(function (p) { p._st = statusNow(p); });
    var terms = {};
    D.roles.forEach(function (r) { r.m.forEach(function (m) { terms[m] = (terms[m] || 0) + 1; }); });
    var order = { Winter: 0, Spring: 1, Summer: 2, Fall: 3 };
    function termKey(t) {              // seasons in calendar order, then years that name no season
      var p = t.split(" ");
      return p.length > 1 ? (+p[1]) * 10 + order[p[0]] : 100000 + (+p[0]);
    }
    JOB_FACETS[3].opts = Object.keys(terms).filter(function (t) { return terms[t] >= 3; })
      .sort(function (a, b) { return termKey(a) - termKey(b); })
      .map(function (t) { return [t, /^\d+$/.test(t) ? t + " (no season)" : t]; })
      .concat([["none", "Not stated"]]);

    $("tabs").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-tab]");
      if (!b) return;
      state.tab = b.getAttribute("data-tab"); state.shown = PAGE; state.open = null; state.q = "";
      draw();
    });
    var timer = null;
    $("q").addEventListener("input", function (e) {
      clearTimeout(timer);
      timer = setTimeout(function () { state.q = e.target.value.trim(); state.shown = PAGE; draw(); }, 120);
    });
    $("sort").addEventListener("change", function (e) { state.sort = e.target.value; state.shown = PAGE; draw(); });
    $("clear").addEventListener("click", function () {
      var sel = selFor(state.tab), k;
      for (k in sel) sel[k] = [];
      brought = [];
      state.q = ""; state.shown = PAGE;
      draw();
    });
    $("more").addEventListener("click", function () { state.shown += PAGE * 2; drawJobs(); });
    $("filters-toggle").addEventListener("click", function () { state.filters = !state.filters; draw(); });
    window.addEventListener("hashchange", function () { load(); draw(); });

    load();
    drawTop();
    draw();
  }

  fetch("data.json", { cache: "no-cache" })
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(start)
    .catch(function (err) {
      $("tally").textContent = "Today's list did not load (" + err.message + "). Reload the page, or open data.json directly.";
    });
})();
