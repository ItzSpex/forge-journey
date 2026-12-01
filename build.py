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
        entries.append(LogEntry(slug=p.stem, date=dt.date.fromisoformat(m.group(1)),
                                title=first[2:].strip(), body_md=rest.strip()))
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
    return f"""
<section class="pipe" aria-label="Career pipeline" data-pipeline>
  <div class="pipe-head">
    <span class="run-state"><span class="dot" aria-hidden="true"></span><span>{running} jobs running</span></span>
    <span class="pipe-file">career.yml on main</span>
    <button type="button" class="btn ghost" data-rerun>Re-run pipeline</button>
  </div>
  <ol class="stages" style="--cols:{len(cols)}">{chips}</ol>
  <pre class="term" tabindex="0" aria-label="Pipeline log"><code data-term>{term}</code></pre>
  <script type="application/json" data-pipe-json>{json_script({"stages": data})}</script>
</section>"""


def render_bench(b: dict) -> str:
    before, after = int(b["before"]), int(b["after"])
    saved = round(100 * (before - after) / before)
    return f"""
<section class="bench" id="bench" aria-labelledby="bench-h" data-bench data-before="{before}" data-after="{after}">
  <div class="bench-copy">
    <h2 id="bench-h">{fmt_minutes(before)} to {fmt_minutes(after)}</h2>
    <p>{esc(b.get('label', ''))}, before and after the Bazel migration with remote execution: {saved}% less time waiting on every full build.</p>
    <button type="button" class="btn" data-race>Race the two builds</button>
    <p class="hint">One second here is 30 minutes of real build time.</p>
  </div>
  <div class="race">
    <div class="lane before">
      <span class="lane-name">Before: legacy build system</span>
      <div class="track"><span class="fill" style="width:100%"></span></div>
      <span class="clock" data-clock="before">{fmt_minutes(before)}</span>
    </div>
    <div class="lane after">
      <span class="lane-name">After: Bazel + remote execution</span>
      <div class="track"><span class="fill" style="width:{round(100 * after / before)}%"></span></div>
      <span class="clock" data-clock="after">{fmt_minutes(after)}</span>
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
    <h2 id="cmp-h">One commit, two pipelines</h2>
    <p>The old pipeline was fixed: every stage ran for every component on every commit, and changing what ran meant editing the Jenkinsfile. The new one is generated by Python from YAML when the run starts, and bazel-diff picks only the targets a commit touched.</p>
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


def render_learning(items: list[dict]) -> str:
    if not items:
        return ""
    tiles = "".join(
        f'<li class="tech" style="--brand:{esc(x.get("color") or "var(--ink)")}" tabindex="0">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{esc(x.get("_path", ""))}"/></svg>'
        f'<span class="tech-name">{esc(x["name"])}</span>'
        f'<span class="tech-what">{esc(x["what"])}</span></li>'
        for x in items)
    return f"""
      <h3 class="learn-h">What I'm learning</h3>
      <ul class="techs">{tiles}</ul>"""


def current_phase(phases: list[dict]) -> dict | None:
    """The first phase with a milestone that is not done; None when everything is done."""
    for ph in phases:
        if any(x["status"] != "done" for x in ph.get("milestones", [])):
            return ph
    return None


# Isometric anvil, one shape per visible face, drawn back to front: (name, path).
ANVIL_FACES = [
    ("top", "M160 250L190 234H360L330 250Z"),                                         # base, top
    ("front", "M160 250H330V280H160Z"),                                               # base, front
    ("side", "M330 250L360 234V264L330 280Z"),                                        # base, right
    ("side", "M286 198L316 182C310 199 308 216 330 234L300 250C278 232 280 215 286 198Z"),  # waist, right
    ("front", "M196 198H286C280 215 278 232 300 250H180C202 232 200 215 196 198Z"),  # waist, front
    ("side", "M330 150L360 134V182L330 198Z"),                                        # face block, right
    ("top", "M150 150L180 134H360L330 150Z"),                                         # face block, top
    ("front", "M150 150H330V198H150Z"),                                               # face block, front
    ("horntop", "M150 150L180 134C136 138 88 150 42 184C78 166 116 154 150 150Z"),   # horn, top
    ("horn", "M150 150C116 154 78 166 42 184C76 192 116 196 150 198Z"),              # horn, front
]
CRACKS = ("M178 160l14 10-6 12 16 8M232 154l-6 14 12 9-4 14M286 160l10 12-8 10 12 12"
          "M214 206l8 12-6 14 10 12M262 212l-8 12 8 10")


def render_meter(phases: list[dict], cur_p: dict | None, overall: int) -> str:
    """Forge logo as a progress meter: a cold steel anvil turns molten from the base up.

    Phases stack bottom-up (base first, horn last). Hovering a phase pours the heat to the end of
    that phase. In the last phase (or when everything is done) the anvil is fully molten and burning."""
    n = len(phases) or 1
    forging = bool(phases) and (cur_p is None or cur_p is phases[-1])
    names = "".join(
        f'<li data-phase="{esc(ph["id"])}" data-level="{(i + 1) / n:.3f}" data-last="{str(i == n - 1).lower()}" tabindex="0">'
        f'<span class="mn">{esc(ph["name"])}</span>'
        f'<span class="mp">{pct(ph.get("milestones", []))}%</span></li>'
        for i, ph in reversed(list(enumerate(phases))))
    cold = "".join(f'<path class="c-{k}" d="{d}"/>' for k, d in ANVIL_FACES)
    hot = "".join(f'<path class="h-{k}" d="{d}"/>' for k, d in ANVIL_FACES)
    embers = "".join(
        f'<circle class="ember" cx="{x}" cy="{y}" r="{r}" style="--d:{d}s;--x:{dx}px"/>'
        for x, y, r, d, dx in ((196, 132, 1.8, 0, -6), (232, 128, 1.4, .5, 8), (268, 130, 2, 1.1, -4),
                               (300, 126, 1.5, .3, 10), (340, 130, 1.8, .8, -8), (214, 126, 1.2, 1.4, 4),
                               (318, 132, 1.3, 1.7, -10), (250, 124, 1.6, 2, 6)))
    flames = "".join(
        f'<path class="flame" d="M{x} 140c-6-10 2-16-2-26 8 6 12 14 6 26z" style="--d:{d}s"/>'
        for x, d in ((206, 0), (244, .4), (284, .8), (322, .2)))
    return f"""
<div class="meter{' forging' if forging else ''}" data-meter style="--p:{overall / 100:.3f}">
  <div class="forge-stage">
    <svg class="anvil" viewBox="20 92 360 246" role="img" aria-label="Forge is {overall}% forged">
      <defs>
        <clipPath id="heat"><rect class="level" x="0" y="124" width="400" height="160"/></clipPath>
        <filter id="glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
        <filter id="soft" x="-20%" y="-80%" width="140%" height="260%"><feGaussianBlur stdDeviation="6"/></filter>
        <linearGradient id="g-hf" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#ffa64d"/><stop offset="1" stop-color="#e8590c"/></linearGradient>
        <linearGradient id="g-ht" x1="0" x2="1" y1="1" y2="0"><stop offset="0" stop-color="#ffc46b"/><stop offset="1" stop-color="#ffe3a8"/></linearGradient>
        <linearGradient id="g-hs" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#e8590c"/><stop offset="1" stop-color="#a8320a"/></linearGradient>
        <linearGradient id="g-hh" x1="0" x2="1"><stop offset="0" stop-color="#ffd08a"/><stop offset="1" stop-color="#ff7a2e"/></linearGradient>
        <linearGradient id="g-cf" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#46536300"/><stop offset="0" stop-color="#465363"/><stop offset="1" stop-color="#2c3643"/></linearGradient>
        <linearGradient id="g-ct" x1="0" x2="1" y1="1" y2="0"><stop offset="0" stop-color="#5d6c7d"/><stop offset="1" stop-color="#7d8b9a"/></linearGradient>
        <linearGradient id="g-ch" x1="0" x2="1"><stop offset="0" stop-color="#5a6879"/><stop offset="1" stop-color="#36424f"/></linearGradient>
        <linearGradient id="word" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#ffe8a3"/><stop offset=".5" stop-color="#ff9a3c"/><stop offset="1" stop-color="#e8590c"/></linearGradient>
      </defs>
      <ellipse class="ground" cx="250" cy="284" rx="120" ry="8" filter="url(#soft)"/>
      <g class="cold">{cold}</g>
      <g class="hot" filter="url(#glow)"><g clip-path="url(#heat)">{hot}<path class="crack" d="{CRACKS}"/></g></g>
      <g class="fire" aria-hidden="true">{flames}{embers}</g>
      <text class="word" x="200" y="326" text-anchor="middle">FORGE</text>
    </svg>
  </div>
  <div class="meter-copy">
    <p class="meter-num"><span class="num big">{overall}%</span> forged</p>
    <ul class="meter-phases">{names}</ul>
    <p class="hint">Forged from the base up, one phase at a time. Hover a phase to heat it.</p>
  </div>
</div>"""


def render_pods(phases: list[dict]) -> str:
    pods = []
    for ph in phases:
        for x in ph.get("milestones", []):
            label = f"{ph['name']}: {x['title']} ({STATUS_LABEL[x['status']]})"
            pods.append(f'<li class="pod {x["status"]}" title="{esc(label)}"><span class="sr">{esc(label)}</span></li>')
    return f"""
<div class="pods-wrap">
  <ul class="pods" aria-label="Milestones as pods">{''.join(pods)}</ul>
  <p class="pods-key"><span class="pod done" aria-hidden="true"></span>Done <span class="pod doing" aria-hidden="true"></span>In progress <span class="pod todo" aria-hidden="true"></span>Planned</p>
  <p class="pods-key">Each square is one milestone.</p>
</div>"""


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

    # -- roadmap: phases run in order, so they render as numbered stages
    phase_cards = []
    cur_i = phases.index(cur_p) if cur_p else len(phases)
    for n, ph in enumerate(phases, 1):
        ms = ph.get("milestones", [])
        state = "current" if n - 1 == cur_i else ("past" if n - 1 < cur_i else "future")
        phase_cards.append(f"""
<article class="phase {state}" id="{esc(ph['id'])}" data-phase="{esc(ph['id'])}">
  <header><span class="step">{n}</span><h4>{esc(ph['name'])}</h4>
    <p class="meta"><span class="num">{pct(ms)}%</span>{' <span class="tag">now</span>' if ph is cur_p else ''}</p></header>
  <p class="focus">{esc(ph['focus'])}</p>
  {bar(pct(ms), ph['name'] + ' progress')}
  <ul class="items">{''.join(item_li(x) for x in ms)}</ul>
</article>""")

    stack_html = "".join(
        f'<div class="stack-area"><h4>{esc(s["area"])}</h4><ul>'
        + "".join(f"<li>{esc(i)}</li>" for i in s["items"]) + "</ul></div>"
        for s in data.get("stack", []))

    log_html = "".join(f"""
<article class="entry" id="{esc(e.slug)}">
  <time datetime="{e.date.isoformat()}">{fmt_date(e.date)}</time>
  <h4><a href="#{esc(e.slug)}">{esc(e.title)}</a></h4>
  <div class="prose">{markdown(e.body_md)}</div>
</article>""" for e in entries) or '<p class="muted">No entries yet.</p>'

    summary = " ".join(data.get("project", {}).get("summary", "").split())
    built = os.environ.get("GITHUB_SHA", "")[:7]
    built_txt = f"Built {fmt_date(today)}" + (f" from <code>{esc(built)}</code>" if built else "")
    forge_line = forge_status(cur_w, today, overall)

    if cv:
        name, role = cv["name"], cv["role"]
        title = f"{name}, {role}"
        description = cv.get("pitch", "")
        resume = cv.get("resume_href")
        resume_btn = f'<a class="btn" href="{esc(resume)}">Resume (PDF)</a>' if resume else ""
        hero = f"""
<header class="hero">
  <div class="hero-copy">
    <h1>{esc(name)}</h1>
    <p class="role">{esc(role)}</p>
    <p class="pitch">{esc(cv.get('pitch', ''))}</p>
    <p class="cta">{resume_btn}<a class="btn ghost" href="#forge">See Forge, in progress</a></p>
    <p class="elsewhere"><a href="{esc(cv['linkedin'])}" rel="noopener">LinkedIn</a><a href="{esc(cv['github'])}" rel="noopener">GitHub</a></p>
  </div>
  {render_pipeline(cv, forge_line)}
</header>"""
        body_top = render_bench(cv["benchmark"]) if cv.get("benchmark") else ""
        body_top += render_compare(cv["compare"]) if cv.get("compare") else ""
        nav_links = '<a href="#forge">Forge</a><a href="#log">Build log</a>' + (
            f'<a href="{esc(resume)}">Resume</a>' if resume else "")
        brand = esc(name)
    else:
        title = f"{site['title']} build log"
        description = site["tagline"]
        hero = f'<header class="hero plain"><h1>{esc(site["title"])}</h1><p class="pitch">{esc(site["tagline"])}</p></header>'
        body_top = ""
        nav_links = '<a href="#forge">Roadmap</a><a href="#log">Build log</a>'
        brand = esc(site["title"])

    repo = (f'<a href="{esc(site["repo_url"])}" rel="noopener">Source on GitHub</a>'
            if site.get("repo_url") else "")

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
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,300..900&family=JetBrains+Mono:wght@400;600&display=swap">
<link rel="stylesheet" href="style.css">
<link rel="icon" href="logo.svg" type="image/svg+xml">
<script src="site.js" defer></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<nav class="topbar" aria-label="Sections">
  <a class="brand" href="#top"><img src="logo.svg" width="26" height="26" alt="">{brand}</a>
  <span class="links">{nav_links}</span>
  <a class="status" href="#forge"><span class="dot" aria-hidden="true"></span>Forge: {esc(forge_line)}</a>
</nav>
<div class="wrap" id="top">
{hero}
<main id="main">
{body_top}
<section id="forge" class="forge" aria-labelledby="forge-h">
  <div class="forge-head">
    <div>
      <h2 id="forge-h">Forge</h2>
      <p class="lede">{esc(site['tagline'])}</p>
      {render_learning(data.get("learning", []))}
      <p>{esc(summary)}</p>
      <p>{repo}</p>
    </div>
    <div class="gauge">
      <span class="num big">{overall}%</span>
      <span class="muted">{done_n} of {len(all_ms)} milestones done</span>
      {bar(overall, 'Overall progress')}
      {render_pods(phases)}
    </div>
  </div>
  {now_html}
  <h3 class="sub" id="roadmap">Roadmap</h3>
  {render_meter(phases, cur_p, overall)}
  <div class="phases">{''.join(phase_cards)}</div>
  <h3 class="sub" id="stack">Target architecture</h3>
  <div class="stack">{stack_html}</div>
</section>
<section id="log" class="log" aria-labelledby="log-h">
  <h2 id="log-h">Build log</h2>
  {log_html}
</section>
</main>
<footer>{built_txt}. Generated from plain TOML and Markdown by <code>build.py</code>. {repo}</footer>
</div>
</body>
</html>
"""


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
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    if cv and cv.get("resume_pdf"):
        cv["resume_href"] = publish_resume(content / cv["resume_pdf"], out)
    page = render(data, entries, today, cv)
    for f in (ROOT / "static").iterdir():
        if f.is_file():
            shutil.copy(f, out / f.name)
    # Content-hashed CSS/JS names: browsers never mix a new page with a cached old stylesheet.
    for name in ("style.css", "site.js"):
        src = ROOT / "static" / name
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
        hashed = f"{src.stem}.{digest}{src.suffix}"
        shutil.copy(src, out / hashed)
        page = page.replace(f'"{name}"', f'"{hashed}"')
    (out / "index.html").write_text(page, encoding="utf-8")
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
