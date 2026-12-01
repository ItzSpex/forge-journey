# The website is live: a CV that runs like a pipeline

Tech: Python, GitHub Actions, GitHub Pages, HTML/CSS/JS, SVG, TOML

Most of the first session went into this site. Forge is built in public, so the progress page had to exist before the infrastructure does, and it doubles as my CV.

## What I did

- **A static site generator with no dependencies.** `build.py` (Python standard library only) turns `roadmap.toml`, `cv.toml` and Markdown log entries into the site. It validates the content and fails the build on a bad status or a broken link to a log entry.
- **CI/CD from day one.** GitHub Actions runs the unit tests, builds, and deploys to GitHub Pages on every push to `main`, plus a daily rebuild so "this week" follows the calendar. CSS, JS and the resume PDF get content-hashed file names, so browsers never mix a new page with a stale cached file.
- **My career as a CI run.** The hero replays my career as a pipeline log. The log is also a tiny shell: type `help`.
- **Interactive proof of past work.** A build-time switch (3h to 40m after the Bazel migration) and an "only test what changed" demo of the pipeline generator with bazel-diff.
- **Progress tracking.** Phases, milestones and weekly tasks live in one TOML file. Ticking a status updates the timeline, the progress numbers and the top bar.
- **Iterated on feedback.** A first review round brought a separate resume page, icon links, a clearer type system, a contact button and this collapsible build log.

## What I learned

- **Progressive enhancement keeps widgets honest.** The HTML shows each widget's finished state, and the JavaScript only adds motion and interaction. The page works with JavaScript off and with reduced motion.
- **Know when to stop polishing.** The anvil meter went through about ten versions (SVG shapes, painted art, flames, embers) and a flat 2D redraw, and in the end it was cut. A visual has to fit the site's design language, not just look good on its own.
- **Outside eyes catch what you can't.** A widget that seemed obvious to me ("one commit, two pipelines") wasn't obvious to a reader outside DevOps. Plain words first, technical details second.

## What's next

In the Delivery phase this site moves to S3 + CloudFront, provisioned with Terraform and deployed via GitHub OIDC, as part of Forge itself.
