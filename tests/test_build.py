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
        "month": [{"id": "dec", "name": "Dec", "focus": "f",
                   "start": dt.date(2026, 12, 1), "end": dt.date(2026, 12, 31),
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
        d["month"][0]["milestones"][0]["status"] = "finished"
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
    def test_current_week_and_month(self):
        page = build.render(roadmap(), [], dt.date(2026, 12, 8))
        self.assertIn("This week", page)
        self.assertIn('class="month current"', page)

    def test_upcoming_week(self):
        page = build.render(roadmap(), [], dt.date(2026, 11, 30))
        self.assertIn("Up next", page)


class EndToEnd(unittest.TestCase):
    def test_real_content_builds(self):
        with tempfile.TemporaryDirectory() as d:
            index = build.build(Path(d) / "dist", dt.date(2026, 12, 8))
            html = index.read_text()
            self.assertIn("<h1>Forge</h1>", html)
            self.assertTrue((Path(d) / "dist" / "style.css").exists())

    def test_bad_log_name(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "notes.md").write_text("# t\n")
            with self.assertRaises(build.ContentError):
                build.load_log(Path(d))


if __name__ == "__main__":
    unittest.main()
