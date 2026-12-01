#!/usr/bin/env python3
"""Build the Forge progress site: content/roadmap.toml + content/log/*.md -> dist/.

Standard library only (Python 3.11+), so it runs anywhere without pip.
Usage: python3 build.py [--out dist] [--today YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATUSES = ("todo", "doing", "done")
STATUS_LABEL = {"todo": "Planned", "doing": "In progress", "done": "Done"}
LOG_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z0-9-]+)\.md$")


class ContentError(ValueError):
    """Raised when content files are malformed. Fails the build loudly."""


# ------------------------------------------------------------------ content

@dataclass
class LogEntry:
    slug: str
    date: dt.date
    title: str
    body_md: str
    tech: tuple[str, ...] = ()


def load_roadmap(path: Path) -> dict:
    with path.open("rb") as f:
        data = tomllib.load(f)
    validate(data)
    return data


def validate(data: dict) -> None:
    for key in ("site", "phase"):
        if key not in data:
            raise ContentError(f"roadmap: missing [{key}]")
    items = []
    for ph in data["phase"]:
        items += [(f"phase {ph.get('id')}", x) for x in ph.get("milestones", [])]
    for w in data.get("week", []):
        items += [(f"week {w.get('id')}", x) for x in w.get("tasks", [])]
        if w["start"] > w["end"]:
            raise ContentError(f"week {w.get('id')}: start after end")
    for where, item in items:
        if "title" not in item:
            raise ContentError(f"{where}: item without title")
        if item.get("status") not in STATUSES:
            raise ContentError(
                f"{where}: '{item['title']}' has status {item.get('status')!r}, "
                f"expected one of {STATUSES}")


def load_cv(path: Path) -> dict | None:
    """Optional home-page CV. Missing file means a Forge-only site."""
    if not path.exists():
        return None
    with path.open("rb") as f:
        cv = tomllib.load(f)
    for key in ("name", "role", "linkedin", "github"):
        if key not in cv:
            raise ContentError(f"cv: missing '{key}'")
    for s in cv.get("stage", []):
        if s.get("status") not in ("done", "running"):
            raise ContentError(f"cv stage {s.get('name')!r}: status must be 'done' or 'running'")
    return cv


def publish_resume(src: Path, out: Path) -> str:
    """Copy the resume PDF under a content-hashed name, so a new version never hits a stale cache."""
    if not src.is_file():
        raise ContentError(f"cv: resume_pdf {src.name!r} not found in content/")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    rel = f"pdf/resume.{digest}.pdf"
    (out / "pdf").mkdir(exist_ok=True)
    shutil.copy(src, out / rel)
    return rel


def load_log(log_dir: Path) -> list[LogEntry]:
    entries = []
    for p in sorted(log_dir.glob("*.md")):
        m = LOG_NAME.match(p.name)
        if not m:
            raise ContentError(f"log file {p.name}: name must be YYYY-MM-DD-slug.md")
        text = p.read_text(encoding="utf-8").strip()
        first, _, rest = text.partition("\n")
        if not first.startswith("# "):
            raise ContentError(f"log file {p.name}: first line must be '# Title'")
        # Optional "Tech: a, b, c" line right after the title: shown as tags on the collapsed row.
        rest, tech = rest.strip(), ()
        if rest.lower().startswith("tech:"):
            line, _, rest = rest.partition("\n")
            tech = tuple(t.strip() for t in line[5:].split(",") if t.strip())
        entries.append(LogEntry(slug=p.stem, date=dt.date.fromisoformat(m.group(1)),
                                title=first[2:].strip(), body_md=rest.strip(), tech=tech))
    return sorted(entries, key=lambda e: (e.date, e.slug), reverse=True)


def check_log_refs(data: dict, entries: list[LogEntry]) -> None:
    slugs = {e.slug for e in entries}
    for ph in data["phase"]:
        for x in ph.get("milestones", []):
            if x.get("log") and x["log"] not in slugs:
                raise ContentError(f"milestone '{x['title']}' links to missing log '{x['log']}'")


# ------------------------------------------------------------------ markdown (small subset)

def _inline(text: str) -> str:
    out, parts = [], re.split(r"(`[^`]+`)", text)
    for part in parts:
        if part.startswith("`") and part.endswith("`") and len(part) > 1:
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
            continue
        s = html.escape(part, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", s)
        s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s\"]+)\)",
                   r'<a href="\2" rel="noopener">\1</a>', s)
        out.append(s)
    return "".join(out)


def markdown(md: str) -> str:
    """Paragraphs, ##/### headings, - lists, ``` fences, `code`, **bold**, *em*, [links](https://...)."""
    html_out, para, items = [], [], []
    lines = md.splitlines()

    def flush():
        if para:
            html_out.append(f"<p>{_inline(' '.join(para))}</p>")
            para.clear()
        if items:
            html_out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("```"):
            flush()
            code, i = [], i + 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            html_out.append(f"<pre><code>{html.escape(chr(10).join(code))}</code></pre>")
        elif m := re.match(r"^(#{2,3}) (.+)$", line):
            flush()
            lvl = len(m.group(1)) + 1  # page owns h1/h2
            html_out.append(f"<h{lvl}>{_inline(m.group(2))}</h{lvl}>")
        elif m := re.match(r"^[-*] (.+)$", line):
            if para:
                flush()
            items.append(m.group(1))
        elif not line.strip():
            flush()
        elif items and line.startswith("  "):
            items[-1] += " " + line.strip()
        else:
            if items:
                flush()
            para.append(line.strip())
        i += 1
    flush()
    return "\n".join(html_out)


# ------------------------------------------------------------------ rendering

def esc(s) -> str:
    return html.escape(str(s))


def fmt_date(d: dt.date) -> str:
    return f"{d.day} {d:%b %Y}"


def pct(items: list[dict]) -> int:
    if not items:
        return 0
    score = sum(1 if x["status"] == "done" else 0.5 if x["status"] == "doing" else 0 for x in items)
    return round(100 * score / len(items))


def current(blocks: list[dict], today: dt.date) -> dict | None:
    for b in blocks:
        if b["start"] <= today <= b["end"]:
            return b
    return None


def status_pill(status: str) -> str:
    return f'<span class="pill {status}">{STATUS_LABEL[status]}</span>'


def item_li(x: dict) -> str:
    title = esc(x["title"])
    if x.get("link"):
        title = f'<a href="{esc(x["link"])}" rel="noopener">{title}</a>'
    elif x.get("log"):
        title = f'<a href="#{esc(x["log"])}">{title}</a>'
    day = f'<span class="day">{esc(x["day"])}</span>' if x.get("day") else ""
    return (f'<li class="item {x["status"]}"><span class="mark" aria-hidden="true"></span>'
            f'{day}<span class="t">{title}</span>{status_pill(x["status"])}</li>')


def bar(p: int, label: str) -> str:
    return (f'<div class="bar" role="progressbar" aria-label="{esc(label)}" aria-valuenow="{p}" '
            f'aria-valuemin="0" aria-valuemax="100"><span style="width:{p}%"></span></div>')


def fmt_minutes(m: int) -> str:
    h, mm = divmod(int(m), 60)
    return (f"{h}h {mm:02d}m" if mm else f"{h}h") if h else f"{mm}m"


def json_script(obj) -> str:
    """JSON safe to embed in <script type=application/json>."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


# -- home-page widgets (only when content/cv.toml exists)

def forge_status(cur_w: dict | None, today: dt.date, overall: int) -> str:
    """Plain-text one-liner (caller escapes)."""
    done = f"{overall}% of milestones done"
    if not cur_w:
        return done
    week = cur_w["title"].split("—")[0].strip()
    if cur_w["start"] <= today <= cur_w["end"]:
        return f"{week} in progress, {done}"
    if cur_w["start"] > today:
        return f"{week} up next, {done}"
    return done


def render_pipeline(cv: dict, forge_line: str) -> str:
    stages = cv.get("stage", [])
    notes = [s.get("note") or forge_line for s in stages]
    # Group stages into columns: a `parallel` stage shares the previous stage's column.
    cols: list[list[int]] = []
    for i, s in enumerate(stages):
        if s.get("parallel") and cols:
            cols[-1].append(i)
        else:
            cols.append([i])
    chip = lambda i: (
        f'<div class="stage {esc(stages[i]["status"])}" data-i="{i}">'
        f'<span class="st-icon" aria-hidden="true"></span>'
        f'<span class="st-name">{esc(stages[i]["name"])}</span>'
        f'<span class="st-years">{esc(stages[i]["years"])}</span></div>')
    par, one = ' class="col par" aria-label="Running in parallel"', ' class="col"'
    chips = "".join(
        f"<li{par if len(c) > 1 else one}>" + "".join(chip(i) for i in c) + "</li>"
        for c in cols)
    # Static terminal = the finished run; JS replays it when motion is allowed.
    lines = ["$ forge-ci run career.yml"]
    for s, note in zip(stages, notes):
        lines.append(f"▸ {s['name']} ({s['years']})" + ("  [parallel]" if s.get("parallel") else ""))
        lines += [f"  {x}" for x in s.get("log", [])]
        lines.append("  ✓ passed" if s["status"] == "done" else f"  ● running: {note}")
    term = "\n".join(esc(x) for x in lines)
    data = [{"name": s["name"], "years": s["years"], "status": s["status"],
             "parallel": bool(s.get("parallel")), "note": note, "log": s.get("log", [])}
            for s, note in zip(stages, notes)]
    running = sum(s["status"] == "running" for s in stages)
    shell = {"name": cv["name"], "role": cv["role"], "linkedin": cv["linkedin"], "github": cv["github"],
             "resume": "resume.html" if cv.get("resume_href") else ""}
    cmds = ["help", "whoami"] + (["resume"] if shell["resume"] else []) + ["contact", "rerun"]
    cmd_btns = "".join(f'<button type="button" class="cmd" data-cmd="{c}">{c}</button>' for c in cmds)
    return f"""
<section class="pipe" aria-label="My career as a CI pipeline" data-pipeline>
  <div class="pipe-head">
    <span class="run-state"><span class="dot" aria-hidden="true"></span><span>{running} jobs running</span></span>
    <span class="pipe-file">My CV, as a CI pipeline</span>
    <button type="button" class="btn ghost" data-rerun>Re-run</button>
  </div>
  <ol class="stages" style="--cols:{len(cols)}">{chips}</ol>
  <div class="term-wrap">
    <pre class="term" tabindex="0" aria-label="Pipeline log. Focus it, type a command and press Enter"><code data-term>{term}</code></pre>
    <button type="button" class="type-hint" data-type-hint><kbd>⌨</kbd> Type to enter <kbd>⏎</kbd></button>
  </div>
  <p class="cmds"><span class="cmds-l">Try a command:</span>{cmd_btns}</p>
  <script type="application/json" data-pipe-json>{json_script({"stages": data, "shell": shell})}</script>
</section>"""


def render_bench(b: dict) -> str:
    """Build-time drop. The HTML shows the end state; site.js adds a switch that runs the build
    with and without Bazel remote execution, animating the bar and clock between the two."""
    before, after = int(b["before"]), int(b["after"])
    saved = round(100 * (before - after) / before)
    return f"""
<section class="bench" id="bench" aria-labelledby="bench-h" data-bench data-before="{before}" data-after="{after}">
  <div class="bench-copy">
    <p class="kicker">Build time</p>
    <h2 id="bench-h">{fmt_minutes(before)} to {fmt_minutes(after)}</h2>
    <p>{esc(b.get('label', ''))}, before and after the Bazel migration with remote execution I co-led: {saved}% less time waiting on every full build.</p>
  </div>
  <div class="shrink">
    <div class="shrink-head">
      <span class="lane-name" data-bench-label>After: Bazel + remote execution</span>
      <span class="clock big" data-bench-clock>{fmt_minutes(after)}</span>
    </div>
    <div class="track">
      <span class="ghost-fill" aria-hidden="true"></span>
      <span class="fill" data-bench-fill style="width:{round(100 * after / before)}%"></span>
    </div>
    <div class="shrink-scale"><span>0</span><span class="was">Before: {fmt_minutes(before)}</span></div>
    <p class="saved" data-bench-saved>&minus;{saved}%</p>
    <div class="bench-ctl" data-bench-ctl hidden>
      <button type="button" class="switch" role="switch" aria-checked="false" aria-labelledby="sw-l" data-bench-switch><span class="knob"></span></button>
      <span id="sw-l" class="sw-label">Bazel + remote execution</span>
      <span class="sw-hint" data-bench-hint>Flip it and watch the build</span>
    </div>
  </div>
</section>"""


def affected(components: list[dict], changed: str) -> list[str]:
    """`changed` plus every component that depends on it, transitively (what bazel-diff reports)."""
    hit, grew = {changed}, True
    while grew:
        grew = False
        for c in components:
            if c["name"] not in hit and hit & set(c.get("deps", [])):
                hit.add(c["name"])
                grew = True
    return [c["name"] for c in components if c["name"] in hit]


def render_compare(cmp: dict) -> str:
    stages, comps = cmp["stages"], cmp["component"]
    changed = cmp.get("default", comps[0]["name"])
    hit = affected(comps, changed)
    jobs = lambda c: c.get("stages", stages)

    def grid(new: bool) -> str:
        rows = []
        for c in comps:
            cells = "".join(
                f'<span class="job {"run" if st in jobs(c) and (not new or c["name"] in hit) else "skip"}"'
                f' data-c="{esc(c["name"])}" data-s="{esc(st)}">{esc(st)}</span>' for st in stages)
            rows.append(f'<div class="jrow"><span class="jname">{esc(c["name"])}</span>{cells}</div>')
        return "".join(rows)

    old_n = sum(len(jobs(c)) for c in comps)
    new_n = sum(len(jobs(c)) for c in comps if c["name"] in hit)
    picks = "".join(
        f'<button type="button" class="chip" aria-pressed="{str(c["name"] == changed).lower()}" data-pick="{esc(c["name"])}">{esc(c["name"])}/</button>'
        for c in comps)
    toggles = "".join(
        f'<label class="tog"><input type="checkbox" checked data-stage="{esc(st)}"> {esc(st)}</label>' for st in stages)
    yaml = (f"# pipeline.yml: read when the run starts\n"
            f"changed: {changed}/\n"
            f"targets: bazel-diff   # {', '.join(hit)}\n"
            f"stages: [{', '.join(stages)}]")
    data = {"stages": stages, "components": comps}
    return f"""
<section class="compare" id="pipelines" aria-labelledby="cmp-h" data-compare>
  <div class="cmp-copy">
    <p class="kicker">Smarter CI</p>
    <h2 id="cmp-h">Only test what changed</h2>
    <p class="lede">Before: every commit rebuilt and retested everything. After: CI checks which parts of the code a commit touched, and runs jobs only for those.</p>
    <p><strong>Try it:</strong> pick the part of the code a commit changes, and compare how many jobs each pipeline runs.</p>
    <p class="muted">Under the hood: the new pipeline is generated by Python from YAML when the run starts, and bazel-diff finds the affected targets.</p>
  </div>
  <div class="cmp-controls">
    <p class="ctl-label" id="pick-l">Change a component</p>
    <div class="chips" role="group" aria-labelledby="pick-l">{picks}</div>
    <p class="ctl-label" id="stage-l">Stages in pipeline.yml</p>
    <div class="toggles" role="group" aria-labelledby="stage-l">{toggles}</div>
    <pre class="yaml" aria-label="pipeline.yml"><code data-yaml>{esc(yaml)}</code></pre>
  </div>
  <div class="cmp-old">
    <div class="cmp-head"><h3>Before: fixed Jenkins pipeline</h3><span class="count"><span data-count="old">{old_n}</span> jobs</span></div>
    <div class="jgrid" data-grid="old">{grid(False)}</div>
    <p class="hint">Ignores the change and the YAML: its stage list is hard-coded.</p>
  </div>
  <div class="cmp-new">
    <div class="cmp-head"><h3>After: generated pipeline</h3><span class="count"><span data-count="new">{new_n}</span> jobs</span></div>
    <div class="jgrid" data-grid="new">{grid(True)}</div>
    <p class="hint">Runs only affected targets, with the stages the YAML asks for.</p>
  </div>
  <script type="application/json" data-compare-json>{json_script(data)}</script>
</section>"""


def icon_svg(path: str) -> str:
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{esc(path)}"/></svg>'


def render_timeline(phases: list[dict], cur_p: dict | None, learning: list[dict]) -> str:
    """Forge as an interactive timeline: one tab per phase (its progress as a segment of the rail),
    and a panel per phase with the tech it puts to work and its milestones.
    Without JS every panel shows; site.js turns the rail into tabs."""
    if not phases:
        return ""
    n = len(phases)
    cur_i = phases.index(cur_p) if cur_p else n
    tabs, panels = [], []
    for i, ph in enumerate(phases):
        ms, pid = ph.get("milestones", []), esc(ph["id"])
        state = "current" if i == cur_i else ("past" if i < cur_i else "future")
        sel = str(i == min(cur_i, n - 1)).lower()
        here = '<span class="tl-here">You are here</span>' if i == cur_i else ""
        tabs.append(
            f'<li><button type="button" role="tab" class="tl-node {state}" id="tab-{pid}" aria-controls="{pid}" '
            f'aria-selected="{sel}" data-phase="{pid}" data-level="{(i + 1) / n:.3f}">'
            f'<span class="tl-seg"><span style="width:{pct(ms)}%"></span></span>'
            f'<span class="tl-dot" aria-hidden="true"></span>{here}'
            f'<span class="tl-step">Phase {i + 1}</span><span class="tl-name">{esc(ph["name"])}</span>'
            f'<span class="tl-pct num">{pct(ms)}%</span></button></li>')
        techs = [x for x in learning if x.get("phase") == ph["id"]]
        tiles = "".join(
            f'<li class="tech" style="--brand:{esc(x.get("color") or "var(--ink)")}">{icon_svg(x.get("_path", ""))}'
            f'<span><span class="tech-name">{esc(x["name"])}</span><span class="tech-what">{esc(x["what"])}</span></span></li>'
            for x in techs)
        tech_col = (f'<div><p class="learn-h">Tech it puts to work</p><ul class="techs">{tiles}</ul></div>'
                    if tiles else "")
        panels.append(f"""
  <div class="tl-panel {state}" role="tabpanel" id="{pid}" aria-labelledby="tab-{pid}" data-phase="{pid}">
    <div class="tl-panel-head"><h4>Phase {i + 1}: {esc(ph['name'])}</h4><span class="num">{pct(ms)}%</span></div>
    <p class="focus">{esc(ph['focus'])}</p>
    <div class="tl-cols">{tech_col}
      <div><p class="learn-h">Milestones</p><ul class="items">{''.join(item_li(x) for x in ms)}</ul></div>
    </div>
  </div>""")
    return f"""
<div class="timeline" data-timeline style="--n:{n}">
  <ol class="tl-rail" role="tablist" aria-label="Forge phases">{''.join(tabs)}</ol>
  {''.join(panels)}
</div>"""


ANVIL = ("M30 10H112V24H98C90 26 84 32 84 42V52L100 64V72H34V64L50 52V42C50 32 42 26 30 24"
         "C18 22 10 18 4 14C12 11 20 10 30 10Z")


def render_anvil(overall: int) -> str:
    """Flat 2D anvil in the site's ink and ember: heat rises from the base to the overall progress.
    Hovering a timeline phase heats it to that phase's end (site.js sets --fill)."""
    sparks = "".join(f'<circle class="spark" cx="{x}" cy="9" r="1.6" style="--d:{d}s;--x:{dx}px"/>'
                     for x, d, dx in ((48, 0, -6), (64, .4, 5), (80, .9, -4), (96, .2, 7), (72, 1.3, 2)))
    return f"""
<svg class="anvil" viewBox="0 0 116 78" role="img" aria-label="Forge is {overall}% forged" data-anvil style="--p:{overall / 100:.3f}">
  <defs>
    <clipPath id="anvil-clip"><path d="{ANVIL}"/></clipPath>
    <linearGradient id="anvil-heat" x1="0" x2="0" y1="1" y2="0"><stop offset="0" stop-color="#c9410b"/><stop offset=".6" stop-color="#ff7438"/><stop offset="1" stop-color="#ffc94a"/></linearGradient>
  </defs>
  <path class="a-body" d="{ANVIL}"/>
  <g clip-path="url(#anvil-clip)"><rect class="a-heat" x="0" y="10" width="116" height="62" fill="url(#anvil-heat)"/></g>
  <path class="a-line" d="{ANVIL}"/>
  <path class="a-shine" d="M34 14H108"/>
  <g class="sparks" aria-hidden="true">{sparks}</g>
</svg>"""


def social_links(cv: dict, cls: str = "social") -> str:
    """LinkedIn + GitHub as icon links (paths filled in by build())."""
    links = [("LinkedIn", cv["linkedin"], cv.get("_icon_linkedin", "")),
             ("GitHub", cv["github"], cv.get("_icon_github", ""))]
    return f'<span class="{cls}">' + "".join(
        f'<a href="{esc(url)}" rel="noopener" aria-label="{name}" title="{name}">{icon_svg(path)}</a>'
        for name, url, path in links) + "</span>"


def current_phase(phases: list[dict]) -> dict | None:
    """The first phase with a milestone that is not done; None when everything is done."""
    for ph in phases:
        if any(x["status"] != "done" for x in ph.get("milestones", [])):
            return ph
    return None


FONTS = ("https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,300..900"
         "&family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;0,700;1,400"
         "&family=JetBrains+Mono:wght@400;600&display=swap")


def page_shell(*, title: str, description: str, brand: str, nav_links: str, status: str,
               body: str, footer: str, contact: str = "") -> str:
    """Shared <head>, top bar and footer for every page."""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<link rel="stylesheet" href="style.css">
<link rel="icon" href="logo.svg" type="image/svg+xml">
<script src="site.js" defer></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<nav class="topbar" aria-label="Sections">
  <a class="brand" href="index.html#top"><img src="logo.svg" width="26" height="26" alt="">{brand}</a>
  <span class="links">{nav_links}</span>
  {status}
</nav>
<div class="wrap" id="top">
{body}
<footer>{footer}</footer>
</div>
{contact}
</body>
</html>
"""


def render_footer(cv: dict | None, site: dict, today: dt.date) -> str:
    built = os.environ.get("GITHUB_SHA", "")[:7]
    built_txt = f"Built {fmt_date(today)}" + (f" from <code>{esc(built)}</code>" if built else "")
    repo = (f' <a href="{esc(site["repo_url"])}" rel="noopener">Source on GitHub</a>.'
            if site.get("repo_url") else "")
    owner = cv["name"] if cv else site.get("author", site["title"])
    social = social_links(cv) if cv else ""
    return f"""
  <div class="foot-main">
    <p class="foot-name">{esc(owner)}{f'<span class="foot-role">{esc(cv["role"])}</span>' if cv else ''}</p>
    {social}
  </div>
  <div class="foot-fine">
    <p>&copy; {today.year} {esc(owner)}. All rights reserved.</p>
    <p class="muted">{built_txt}. Generated from plain TOML and Markdown by <code>build.py</code>.{repo}</p>
  </div>"""


def contact_button(cv: dict | None) -> str:
    """Floating "Contact me" link that stays in view while scrolling."""
    if not cv:
        return ""
    href = cv.get("contact") or cv["linkedin"]
    rel = "" if href.startswith("mailto:") else ' rel="noopener"'
    return (f'<a class="contact-fab" href="{esc(href)}"{rel}>'
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zm0 2v.4l8 5.1 8-5.1V6H4zm16 2.8-8 5.1-8-5.1V18h16V8.8z"/></svg>'
            '<span>Contact me</span></a>')


def render_log_entry(e: LogEntry, open_: bool) -> str:
    tags = "".join(f'<span>{esc(t)}</span>' for t in e.tech)  # <summary> allows phrasing content only
    return f"""
<details class="entry" id="{esc(e.slug)}"{' open' if open_ else ''}>
  <summary>
    <time datetime="{e.date.isoformat()}">{fmt_date(e.date)}</time>
    <span class="entry-t"><span class="entry-title">{esc(e.title)}</span>{f'<span class="tags"><span class="sr">Tech used: </span>{tags}</span>' if tags else ''}</span>
    <span class="chev" aria-hidden="true"></span>
  </summary>
  <div class="prose">{markdown(e.body_md)}</div>
</details>"""


def render(data: dict, entries: list[LogEntry], today: dt.date, cv: dict | None = None) -> str:
    site, phases, weeks = data["site"], data["phase"], data.get("week", [])
    all_ms = [x for ph in phases for x in ph.get("milestones", [])]
    overall = pct(all_ms)
    done_n = sum(x["status"] == "done" for x in all_ms)
    cur_p, cur_w = current_phase(phases), current(weeks, today)
    if cur_w is None:  # next upcoming week, else the latest past one
        upcoming = [w for w in weeks if w["start"] > today]
        cur_w = min(upcoming, key=lambda w: w["start"]) if upcoming else (weeks[-1] if weeks else None)

    # -- now
    if cur_w:
        when = "This week" if cur_w["start"] <= today <= cur_w["end"] else (
            "Up next" if cur_w["start"] > today else "Latest week")
        tasks = cur_w.get("tasks", [])
        now_html = f"""
<section class="card now" aria-labelledby="now-h">
  <div class="card-head"><h3 id="now-h"><span class="when">{when}</span>{esc(cur_w['title'])}</h3>
  <span class="num">{pct(tasks)}%</span></div>
  {bar(pct(tasks), 'Week progress')}
  <ul class="items">{''.join(item_li(t) for t in tasks)}</ul>
</section>"""
    else:
        now_html = ""

    cur_i = phases.index(cur_p) if cur_p else len(phases)

    log_html = "".join(render_log_entry(e, False) for e in entries) \
        or '<p class="muted">No entries yet.</p>'

    summary = " ".join(data.get("project", {}).get("summary", "").split())
    forge_line = forge_status(cur_w, today, overall)
    repo = (f'<a href="{esc(site["repo_url"])}" rel="noopener">Source on GitHub</a>'
            if site.get("repo_url") else "")
    cur_line = (f'Phase {cur_i + 1} of {len(phases)}: <strong>{esc(cur_p["name"])}</strong>, '
                f'{pct(cur_p.get("milestones", []))}% done' if cur_p else "All phases done")

    if cv:
        name, role = cv["name"], cv["role"]
        title = f"{name}, {role}"
        description = cv.get("pitch", "")
        has_resume = bool(cv.get("resume_href"))
        resume_btn = '<a class="btn" href="resume.html">Resume</a>' if has_resume else ""
        hero = f"""
<header class="hero">
  <div class="hero-copy">
    <h1>{esc(name)}</h1>
    <p class="role">{esc(role)}</p>
    <p class="pitch">{esc(cv.get('pitch', ''))}</p>
    <p class="cta">{resume_btn}<a class="btn ghost" href="#forge">See Forge, in progress</a></p>
    {social_links(cv, "social elsewhere")}
  </div>
  {render_pipeline(cv, forge_line)}
</header>"""
        body_top = render_bench(cv["benchmark"]) if cv.get("benchmark") else ""
        body_top += render_compare(cv["compare"]) if cv.get("compare") else ""
        nav_links = '<a href="#forge">Forge</a><a href="#log">Build log</a>' + (
            '<a href="resume.html">Resume</a>' if has_resume else "")
        brand = esc(name)
        forge_intro = ('<p class="lede">My current side project: a build farm in the cloud that makes big '
                       'builds fast and cheap. I am building it step by step, in public.</p>')
    else:
        title = f"{site['title']} build log"
        description = site["tagline"]
        hero = f'<header class="hero plain"><h1>{esc(site["title"])}</h1><p class="pitch">{esc(site["tagline"])}</p></header>'
        body_top = ""
        nav_links = '<a href="#forge">Roadmap</a><a href="#log">Build log</a>'
        brand = esc(site["title"])
        forge_intro = f'<p class="lede">{esc(site["tagline"])}</p>'

    body = f"""{hero}
<main id="main">
{body_top}
<section id="forge" class="forge" aria-labelledby="forge-h">
  <div class="forge-head">
    <div>
      <p class="kicker">Side project</p>
      <h2 id="forge-h" class="forge-title"><img src="logo.svg" width="48" height="48" alt="">Forge</h2>
      {forge_intro}
      <p class="muted">{esc(summary)}</p>
      <p>{repo}</p>
    </div>
    <div class="gauge">
      {render_anvil(overall)}
      <div class="gauge-copy">
        <p class="gauge-now">{cur_line}</p>
        <span class="num big">{overall}%</span>
        <span class="muted">of the whole project: {done_n} of {len(all_ms)} milestones done</span>
      </div>
    </div>
  </div>
  <h3 class="sub" id="roadmap">The road to Forge</h3>
  <p class="muted tl-intro">Four phases, in order. Pick one to see what it builds and the tech it puts to work.</p>
  {render_timeline(phases, cur_p, data.get("learning", []))}
  {now_html}
</section>
<section id="log" class="log" aria-labelledby="log-h">
  <h2 id="log-h">Build log</h2>
  <p class="muted">What I did, what I learned, and the tech I used. Open an entry for the details.</p>
  {log_html}
</section>
</main>"""
    status = f'<a class="status" href="#forge"><span class="dot" aria-hidden="true"></span>Forge: {esc(forge_line)}</a>'
    return page_shell(title=title, description=description, brand=brand, nav_links=nav_links,
                      status=status, body=body, footer=render_footer(cv, site, today),
                      contact=contact_button(cv))


def render_resume(cv: dict, site: dict, today: dt.date) -> str:
    """Second page: the resume PDF embedded, with a download button."""
    pdf = esc(cv["resume_href"])
    file_name = esc(cv["name"].replace(" ", "-") + "-Resume.pdf")
    body = f"""
<main id="main" class="resume-page">
  <header class="resume-head">
    <div>
      <p class="kicker">Resume</p>
      <h1>{esc(cv['name'])}</h1>
      <p class="role">{esc(cv['role'])}</p>
    </div>
    <p class="cta"><a class="btn" href="{pdf}" download="{file_name}">Download PDF</a><a class="btn ghost" href="{pdf}" target="_blank" rel="noopener">Open in a new tab</a></p>
  </header>
  <object class="pdf-frame" data="{pdf}" type="application/pdf" aria-label="Resume PDF">
    <p class="pdf-fallback">This browser can't show the PDF here. <a href="{pdf}" download="{file_name}">Download the PDF</a> instead.</p>
  </object>
</main>"""
    nav_links = '<a href="index.html#forge">Forge</a><a href="index.html#log">Build log</a><a href="resume.html" aria-current="page">Resume</a>'
    return page_shell(title=f"{cv['name']}, resume", description=cv.get("pitch", ""), brand=esc(cv["name"]),
                      nav_links=nav_links, status="", body=body,
                      footer=render_footer(cv, site, today), contact=contact_button(cv))


# ------------------------------------------------------------------ main

def build(out: Path, today: dt.date, content: Path = ROOT / "content") -> Path:
    data = load_roadmap(content / "roadmap.toml")
    entries = load_log(content / "log")
    check_log_refs(data, entries)
    cv = load_cv(content / "cv.toml")
    for x in data.get("learning", []):
        icon = content / "icons" / f"{x['icon']}.path"
        if not icon.is_file():
            raise ContentError(f"learning {x['name']!r}: missing icon {icon.name}")
        x["_path"] = icon.read_text().strip()
    if cv:
        for net in ("linkedin", "github"):
            cv[f"_icon_{net}"] = (content / "icons" / f"{net}.path").read_text().strip()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    if cv and cv.get("resume_pdf"):
        cv["resume_href"] = publish_resume(content / cv["resume_pdf"], out)
    pages = {"index.html": render(data, entries, today, cv)}
    if cv and cv.get("resume_href"):
        pages["resume.html"] = render_resume(cv, data["site"], today)
    for f in (ROOT / "static").iterdir():
        if f.is_file():
            shutil.copy(f, out / f.name)
    # Content-hashed CSS/JS names: browsers never mix a new page with a cached old stylesheet.
    for name in ("style.css", "site.js"):
        src = ROOT / "static" / name
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
        hashed = f"{src.stem}.{digest}{src.suffix}"
        shutil.copy(src, out / hashed)
        pages = {k: v.replace(f'"{name}"', f'"{hashed}"') for k, v in pages.items()}
    for fname, page in pages.items():
        (out / fname).write_text(page, encoding="utf-8")
    return out / "index.html"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--today", type=dt.date.fromisoformat, default=dt.date.today())
    args = ap.parse_args(argv)
    try:
        path = build(args.out, args.today)
    except ContentError as e:
        print(f"content error: {e}", file=sys.stderr)
        return 1
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
