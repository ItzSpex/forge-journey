# Forge build log

Public progress site for **Forge**, an elastic Bazel remote-execution farm on AWS EKS built with Terraform.

The site is generated from plain files by a dependency-free Python script and deployed to GitHub Pages by GitHub Actions. In February it moves to S3 + CloudFront, provisioned with Terraform and deployed via GitHub OIDC (no static keys), as part of the Forge project itself.

## Updating progress

| To… | Edit |
| --- | --- |
| Tick a task / milestone | `content/roadmap.toml`: set `status` to `todo`, `doing` or `done` |
| Plan a new week | `content/roadmap.toml`: add a `[[week]]` block |
| Write a log entry | `content/log/YYYY-MM-DD-short-slug.md`, first line `# Title`, optional `Tech: a, b` line, then `## What I did` / `## What I learned` |
| Link a milestone to an entry | add `log = "YYYY-MM-DD-short-slug"` to the milestone |
| Update the resume | replace `content/resume.pdf` (published as `pdf/resume.<sha256>.pdf`, shown on `resume.html`) |
| Change the "focused on now" techs | `content/roadmap.toml`: each `[[learning]]` has a `phase`; the current phase's techs are featured |
| Update the hero pipeline / build-time bar | `content/cv.toml` |

Push to `main` and the site rebuilds. It also rebuilds daily so the "this week" section follows the calendar.

## Local preview

```bash
python3 build.py                      # writes dist/
python3 build.py --today 2026-12-08   # preview as of a given date
python3 -m http.server -d dist 8000   # open http://localhost:8000
python3 -m unittest discover -s tests # tests
```

Requires Python 3.11+ (uses `tomllib`). No third-party packages.

## Layout

```
content/roadmap.toml   roadmap, milestones, weekly tasks, Forge stack
content/log/*.md       build-log entries (small Markdown subset)
content/cv.toml        hero: career pipeline stages, build-time benchmark
content/resume.pdf     resume, embedded on resume.html with a download button
build.py               generator: validates content, renders dist/index.html + dist/resume.html
static/style.css       styles (light + dark)
static/site.js         widget motion (pipeline replay + shell, scroll-driven build-time bar); page works without it
tests/                 unittest suite
.github/workflows/     test → build → deploy to GitHub Pages
```
