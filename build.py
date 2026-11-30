#!/usr/bin/env python3
"""Build the Forge progress site: content/roadmap.toml + content/log/*.md -> dist/.

Standard library only (Python 3.11+), so it runs anywhere without pip.
Usage: python3 build.py [--out dist] [--today YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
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
    for key in ("site", "month"):
        if key not in data:
            raise ContentError(f"roadmap: missing [{key}]")
    items = []
    for m in data["month"]:
        items += [(f"month {m.get('id')}", x) for x in m.get("milestones", [])]
        if m["start"] > m["end"]:
            raise ContentError(f"month {m.get('id')}: start after end")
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
    for m in data["month"]:
        for x in m.get("milestones", []):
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


def render(data: dict, entries: list[LogEntry], today: dt.date) -> str:
    site, months, weeks = data["site"], data["month"], data.get("week", [])
    all_ms = [x for m in months for x in m.get("milestones", [])]
    overall = pct(all_ms)
    done_n = sum(x["status"] == "done" for x in all_ms)
    cur_m, cur_w = current(months, today), current(weeks, today)
    if cur_w is None:  # next upcoming week, else the latest past one
        upcoming = [w for w in weeks if w["start"] > today]
        cur_w = min(upcoming, key=lambda w: w["start"]) if upcoming else (weeks[-1] if weeks else None)

    links = []
    if site.get("repo_url"):
        links.append(f'<a href="{esc(site["repo_url"])}" rel="noopener">Source</a>')
    if site.get("contact_url"):
        links.append(f'<a href="{esc(site["contact_url"])}" rel="noopener">Contact</a>')

    # -- now
    if cur_w:
        when = "This week" if cur_w["start"] <= today <= cur_w["end"] else (
            "Up next" if cur_w["start"] > today else "Latest week")
        tasks = cur_w.get("tasks", [])
        now_html = f"""
<section class="card now" aria-labelledby="now-h">
  <div class="card-head"><h2 id="now-h"><span class="eyebrow">{when} · {fmt_date(cur_w['start'])} – {fmt_date(cur_w['end'])}</span>{esc(cur_w['title'])}</h2>
  <span class="num">{pct(tasks)}%</span></div>
  {bar(pct(tasks), 'Week progress')}
  <ul class="items">{''.join(item_li(t) for t in tasks)}</ul>
</section>"""
    else:
        now_html = ""

    # -- roadmap
    month_cards = []
    for m in months:
        ms = m.get("milestones", [])
        state = "current" if m is cur_m else ("past" if m["end"] < today else "future")
        month_cards.append(f"""
<article class="month {state}" id="{esc(m['id'])}">
  <header><h3>{esc(m['name'])}{' <span class="tag">now</span>' if m is cur_m else ''}</h3><span class="num">{pct(ms)}%</span></header>
  <p class="focus">{esc(m['focus'])}</p>
  {bar(pct(ms), m['name'] + ' progress')}
  <ul class="items">{''.join(item_li(x) for x in ms)}</ul>
</article>""")

    # -- stack
    stack_html = "".join(
        f'<div class="stack-area"><h3>{esc(s["area"])}</h3><ul>'
        + "".join(f"<li>{esc(i)}</li>" for i in s["items"]) + "</ul></div>"
        for s in data.get("stack", []))

    # -- log
    log_html = "".join(f"""
<article class="entry" id="{esc(e.slug)}">
  <time datetime="{e.date.isoformat()}">{fmt_date(e.date)}</time>
  <h3><a href="#{esc(e.slug)}">{esc(e.title)}</a></h3>
  <div class="prose">{markdown(e.body_md)}</div>
</article>""" for e in entries) or '<p class="muted">No entries yet.</p>'

    summary = " ".join(data.get("project", {}).get("summary", "").split())
    built = os.environ.get("GITHUB_SHA", "")[:7]
    built_txt = f"Built {fmt_date(today)}" + (f" · <code>{esc(built)}</code>" if built else "")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(site['title'])} · build log</title>
<meta name="description" content="{esc(site['tagline'])}">
<meta property="og:title" content="{esc(site['title'])} · build log">
<meta property="og:description" content="{esc(site['tagline'])}">
<link rel="stylesheet" href="style.css">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Crect width='16' height='16' rx='3' fill='%23d9480f'/%3E%3C/svg%3E">
</head>
<body>
<div class="wrap">
<header class="top">
  <p class="eyebrow">{esc(site.get('author', ''))} · platform engineering build log</p>
  <h1>{esc(site['title'])}</h1>
  <p class="tagline">{esc(site['tagline'])}</p>
  <div class="overall">
    <div class="overall-num"><span class="num big">{overall}%</span><span class="muted">{done_n} of {len(all_ms)} milestones done</span></div>
    {bar(overall, 'Overall progress')}
  </div>
  <nav aria-label="Sections"><a href="#roadmap">Roadmap</a><a href="#stack">Architecture</a><a href="#log">Log</a>{''.join(links)}</nav>
</header>
<main>
{now_html}
<section id="roadmap" aria-labelledby="roadmap-h">
  <h2 id="roadmap-h">Roadmap</h2>
  <div class="months">{''.join(month_cards)}</div>
</section>
<section id="stack" aria-labelledby="stack-h">
  <h2 id="stack-h">Target architecture</h2>
  <p class="lede">{esc(summary)}</p>
  <div class="stack">{stack_html}</div>
</section>
<section id="log" aria-labelledby="log-h">
  <h2 id="log-h">Build log</h2>
  {log_html}
</section>
</main>
<footer>{built_txt} · generated from <code>roadmap.toml</code> by a small Python script</footer>
</div>
</body>
</html>
"""


# ------------------------------------------------------------------ main

def build(out: Path, today: dt.date, content: Path = ROOT / "content") -> Path:
    data = load_roadmap(content / "roadmap.toml")
    entries = load_log(content / "log")
    check_log_refs(data, entries)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "index.html").write_text(render(data, entries, today), encoding="utf-8")
    shutil.copy(ROOT / "static" / "style.css", out / "style.css")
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
