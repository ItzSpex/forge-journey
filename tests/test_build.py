import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402


def roadmap(**over):
    data = {
        "site": {"title": "T", "tagline": "tag"},
        "phase": [{"id": "p1", "name": "P1", "focus": "f",
                   "milestones": [{"title": "a", "status": "done"},
                                  {"title": "b", "status": "todo"}]}],
        "week": [{"id": "w1", "title": "W1", "start": dt.date(2026, 12, 7),
                  "end": dt.date(2026, 12, 11),
                  "tasks": [{"day": "Mon", "title": "x", "status": "doing"}]}],
    }
    data.update(over)
    return data


class Validate(unittest.TestCase):
    def test_ok(self):
        build.validate(roadmap())

    def test_bad_status(self):
        d = roadmap()
        d["phase"][0]["milestones"][0]["status"] = "finished"
        with self.assertRaises(build.ContentError):
            build.validate(d)

    def test_reversed_dates(self):
        d = roadmap()
        d["week"][0]["end"] = dt.date(2026, 12, 1)
        with self.assertRaises(build.ContentError):
            build.validate(d)


class Progress(unittest.TestCase):
    def test_pct(self):
        self.assertEqual(build.pct([]), 0)
        self.assertEqual(build.pct([{"status": "done"}, {"status": "todo"}]), 50)
        self.assertEqual(build.pct([{"status": "doing"}]), 50)


class Markdown(unittest.TestCase):
    def test_escapes_html(self):
        out = build.markdown("<script>alert(1)</script>")
        self.assertNotIn("<script>", out)

    def test_rejects_js_links(self):
        out = build.markdown("[x](javascript:alert(1))")
        self.assertNotIn("href", out)

    def test_basic(self):
        out = build.markdown("## H\n\n- **a** `b`\n- c\n\npara [l](https://e.com)")
        self.assertIn("<h3>H</h3>", out)
        self.assertIn("<li><strong>a</strong> <code>b</code></li>", out)
        self.assertIn('<a href="https://e.com" rel="noopener">l</a>', out)

    def test_code_fence(self):
        out = build.markdown("```\n<b>x</b>\n```")
        self.assertIn("<pre><code>&lt;b&gt;x&lt;/b&gt;</code></pre>", out)


class Render(unittest.TestCase):
    def test_current_week_and_phase(self):
        page = build.render(roadmap(), [], dt.date(2026, 12, 8))
        self.assertIn("This week", page)
        self.assertIn('class="tl-node current"', page)
        self.assertIn("You are here", page)

    def test_current_phase_follows_progress(self):
        done = lambda *s: [{"title": str(i), "status": x} for i, x in enumerate(s)]
        p1 = {"id": "a", "milestones": done("done", "done")}
        p2 = {"id": "b", "milestones": done("done", "doing")}
        p3 = {"id": "c", "milestones": done("todo")}
        self.assertIs(build.current_phase([p1, p2, p3]), p2)
        p2["milestones"][1]["status"] = "done"
        p3["milestones"][0]["status"] = "done"
        self.assertIsNone(build.current_phase([p1, p2, p3]))

    def test_upcoming_week(self):
        page = build.render(roadmap(), [], dt.date(2026, 11, 30))
        self.assertIn("Up next", page)


class EndToEnd(unittest.TestCase):
    def test_real_content_builds(self):
        with tempfile.TemporaryDirectory() as d:
            index = build.build(Path(d) / "dist", dt.date(2026, 12, 8))
            html = index.read_text()
            self.assertIn("<h1>Ofek Korotkin</h1>", html)
            self.assertIn('href="resume.html"', html)
            resume = (Path(d) / "dist" / "resume.html").read_text()
            self.assertRegex(resume, r'href="pdf/resume\.[0-9a-f]{64}\.pdf" download=')
            self.assertIn("Download PDF", resume)
            self.assertIn("All rights reserved", html)
            self.assertIn("contact-fab", html)
            self.assertIn('id="forge"', html)
            self.assertIn("data-pipeline", html)
            self.assertEqual(len(list((Path(d) / "dist" / "pdf").glob("resume.*.pdf"))), 1)
            for f in ("style.css", "site.js"):
                self.assertTrue((Path(d) / "dist" / f).exists(), f)

    def test_missing_resume_pdf_fails(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(build.ContentError):
                build.publish_resume(Path(d) / "nope.pdf", Path(d))

    def test_log_tech_line(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "2026-12-01-x.md").write_text("# T\n\nTech: AWS, Terraform\n\nbody\n")
            (e,) = build.load_log(Path(d))
            self.assertEqual(e.tech, ("AWS", "Terraform"))
            self.assertEqual(e.body_md, "body")
            html = build.render_log_entry(e, True)
            self.assertIn("<details", html)
            self.assertIn("<span>Terraform</span>", html)

    def test_bad_log_name(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "notes.md").write_text("# t\n")
            with self.assertRaises(build.ContentError):
                build.load_log(Path(d))


class CV(unittest.TestCase):
    def cv(self, **over):
        cv = {"name": "N", "role": "R", "linkedin": "https://l", "github": "https://g",
              "stage": [{"name": "A", "years": "1", "status": "running", "log": ["</script><b>"]}],
              "benchmark": {"before": 180, "after": 40, "label": "x"}}
        cv.update(over)
        return cv

    def test_render_with_cv(self):
        page = build.render(roadmap(), [], dt.date(2026, 12, 8), self.cv())
        self.assertIn("<h1>N</h1>", page)
        self.assertIn("3h to 40m", page)
        self.assertNotIn("</script><b>", page)  # JSON + terminal are escaped

    def test_affected_is_transitive(self):
        comps = [{"name": "a", "deps": []}, {"name": "b", "deps": ["a"]},
                 {"name": "c", "deps": ["b"]}, {"name": "d", "deps": []}]
        self.assertEqual(build.affected(comps, "a"), ["a", "b", "c"])
        self.assertEqual(build.affected(comps, "d"), ["d"])

    def test_compare_counts(self):
        cmp = {"stages": ["build", "test"], "default": "a",
               "component": [{"name": "a", "deps": []}, {"name": "b", "deps": []}]}
        html = build.render_compare(cmp)
        self.assertIn('data-count="old">4<', html)
        self.assertIn('data-count="new">2<', html)

    def test_timeline_months_label(self):
        phases = [{"id": "a", "name": "A", "focus": "f", "months": "Dec", "milestones": [{"title": "m1", "status": "todo"}]},
                  {"id": "b", "name": "B", "focus": "g", "milestones": [{"title": "m2", "status": "todo"}]}]
        html = build.render_timeline(phases, phases[0], [])
        self.assertIn("Phase 1 · Dec</span>", html)
        self.assertIn("Phase 1: A · Dec</h4>", html)
        self.assertIn("Phase 2</span>", html)

    def test_timeline_panels(self):
        phases = [{"id": "a", "name": "A", "focus": "f", "milestones": [{"title": "m1", "status": "done"}]},
                  {"id": "b", "name": "B", "focus": "g", "milestones": [{"title": "m2", "status": "todo"}]}]
        learning = [{"name": "AWS", "what": "w", "phase": "b", "color": "#FF9900", "_path": "M0 0h1"}]
        html = build.render_timeline(phases, phases[1], learning)
        self.assertIn('aria-selected="true" data-phase="b"', html)
        self.assertIn('aria-selected="false" data-phase="a"', html)
        panel_b = html.split('id="b"', 1)[1]
        self.assertIn("--brand:#FF9900", panel_b)
        self.assertIn('<path d="M0 0h1"/>', panel_b)
        self.assertEqual(build.render_timeline([], None, []), "")

    def test_learned_tiles(self):
        html = build.render_learned([{"name": "Herdr", "what": "w", "color": "", "_path": "M0 0h1"}])
        self.assertIn("--brand:var(--ink)", html)
        self.assertIn('<path d="M0 0h1"/>', html)
        self.assertEqual(build.render_learned([]), "")

    def test_bad_stage_status(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "cv.toml"
            f.write_text('name="n"\nrole="r"\nlinkedin="l"\ngithub="g"\n'
                         '[[stage]]\nname="a"\nyears="1"\nstatus="nope"\n')
            with self.assertRaises(build.ContentError):
                build.load_cv(f)

    def test_missing_cv_is_forge_only(self):
        self.assertIsNone(build.load_cv(Path("/nonexistent/cv.toml")))


if __name__ == "__main__":
    unittest.main()
