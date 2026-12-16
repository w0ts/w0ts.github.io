"""Tests of the w0ts site builder: python3 -m unittest discover -s builder (stdlib only, Python 3.9+)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import w0ts_site as ws   # (unittest discover -s builder puts builder/ on the path)

MAN = {"site": {"name": "Demo", "prefix": "demo", "repo": "https://github.com/w0ts/demo"},
       "nav": [{"href": "", "label": "About"}, {"href": "a/", "label": "A"}, {"href": "b.html", "label": "B"},
               {"href": "a/#x", "label": "X"}, {"href": "m/", "label": "M", "match": ["m/*.html"]}]}
PAGE = "<html><head>\n<!--w0ts:switcher-->\n</head><body>\n  <!--w0ts:header-->\n</body></html>\n"


class Header(unittest.TestCase):
    def test_links_are_relative_to_the_page(self) -> None:
        self.assertEqual(ws.rel_href("", "index.html"), "./")
        self.assertEqual(ws.rel_href("", "a/b/index.html"), "../../")
        self.assertEqual(ws.rel_href("a/", "a/b/index.html"), "../")
        self.assertEqual(ws.rel_href("a/#x", "m/p.html"), "../a/#x")
        self.assertEqual(ws.rel_href("b.html", "index.html"), "b.html")
        self.assertEqual(ws.rel_href("https://x.org/", "a/i.html"), "https://x.org/")

    def test_the_current_tab(self) -> None:
        nav = MAN["nav"]
        self.assertEqual([e["label"] for e in nav if ws.is_current(e, "index.html")], ["About"])
        self.assertEqual([e["label"] for e in nav if ws.is_current(e, "a/index.html")], ["A"])
        self.assertEqual([e["label"] for e in nav if ws.is_current(e, "m/deep.html")], ["M"])

    def test_the_marks_are_filled_from_the_template(self) -> None:
        out = ws.fill_page(PAGE, "b.html", MAN)
        self.assertIn('<a href="b.html" aria-current="page">B</a>', out)
        self.assertIn("/ Demo</h1>", out)
        self.assertIn('aria-label="Demo pages"', out)
        self.assertIn('<script src="https://w0ts.github.io/site-style/switcher.js" defer></script>', out)
        self.assertNotIn("<!--w0ts:", out)
        self.assertTrue(out.startswith("<html><head>\n<script") and "\n  <header class=\"site\">" in out)

    def test_title_and_slots(self) -> None:
        page = ('<head></head><!--w0ts:header title="Demo app"--><!--w0ts:title-after--><i>T</i>'
                '<!--w0ts:nav-after--><b>N</b><!--/w0ts:header-->')
        out = ws.fill_page(page, "index.html", MAN)
        self.assertIn("/ Demo app<i>T</i></h1>", out)
        self.assertIn("<b>N</b><a href=\"https://github.com/w0ts/demo\"", out)
        self.assertIn(ws.SWITCHER_URL, out)               # a page with a header and no switcher mark gets one

    def test_a_page_with_no_nav_gets_the_bar_link(self) -> None:
        out = ws.fill_page(PAGE, "index.html", {"site": {"name": "One", "prefix": "one", "repo": "R"}})
        self.assertIn('<nav class="site on-bar" aria-label="Links"><a href="R" aria-label="One on GitHub"', out)

    def test_doubled_or_unknown_marks_stop(self) -> None:
        for bad in (PAGE + "<!--w0ts:header-->", PAGE + "<!--w0ts:footer-->", PAGE.replace("</head>", "<!--w0ts:switcher--></head>")):
            with self.assertRaises(ws.SiteError):
                ws.fill_page(bad, "p.html", MAN)


class Build(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        (self.repo / "site" / "img").mkdir(parents=True)
        (self.repo / "site" / "about.html").write_text(PAGE)
        (self.repo / "site" / "img" / "x.png").write_bytes(b"png")
        (self.repo / "lib").mkdir()
        (self.repo / "lib" / "site.json").write_text(json.dumps(
            {"site": {"prefix": "lib"}, "groups": {"parts": [{"copy": "c.js"}]}}))
        (self.repo / "lib" / "c.js").write_text("c")

    def manifest(self, build: list, **extra) -> None:
        (self.repo / "site.json").write_text(json.dumps(dict(MAN, site=dict(MAN["site"], index="about.html"), build=build, **extra)))

    def test_a_site_is_laid_out(self) -> None:
        self.manifest([{"copy": "site/about.html"}, {"copy": "site/img/", "to": "img/"},
                       {"use": "lib", "group": "parts", "to": "mt/"},
                       {"run": "echo $PREVIEW > \"$OUT/p.txt\"; test -d \"$WORK\""},
                       {"run": "echo net > \"$OUT/net.txt\"", "needs": ["network"]},
                       {"run": "echo full > \"$OUT/alt.txt\"", "needs": ["long"], "preview": "echo prev > \"$OUT/alt.txt\""},
                       {"copy": "missing/", "optional": "preview"}])
        out = self.tmp / "out"
        ws.build(self.repo, out, preview=True)
        files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
        self.assertEqual(files, [".nojekyll", "about.html", "alt.txt", "img/x.png", "index.html", "mt/c.js", "p.txt"])
        self.assertEqual((out / "p.txt").read_text(), "1\n")
        self.assertEqual((out / "alt.txt").read_text(), "prev\n")
        self.assertEqual((out / "index.html").read_text(), (out / "about.html").read_text())   # "index": a copy, filled
        self.assertIn('<a href="./">About</a>', (out / "index.html").read_text())
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["out", "repo"])   # the work folder is gone

    def test_a_failure_lays_nothing_out(self) -> None:
        self.manifest([{"copy": "site/about.html"}, {"run": "exit 3"}])
        with self.assertRaises(ws.SiteError):
            ws.build(self.repo, self.tmp / "out")
        self.assertFalse((self.tmp / "out").exists())

    def test_a_missing_source_or_unknown_key_stops(self) -> None:
        self.manifest([{"copy": "missing/", "optional": "preview"}])
        with self.assertRaises(ws.SiteError):
            ws.build(self.repo, self.tmp / "out")              # not a preview: required
        self.manifest([{"copy": "site/about.html", "too": "x"}])
        with self.assertRaises(ws.SiteError):
            ws.build(self.repo, self.tmp / "out2")
        self.assertTrue(ws.check(self.repo))

    def test_a_failed_check_stops_a_full_build_but_not_a_preview(self) -> None:
        self.manifest([{"copy": "site/about.html"}], checks=[{"run": "exit 1", "why": "the built page is its source's"}])
        with self.assertRaises(ws.SiteError):
            ws.build(self.repo, self.tmp / "out")
        ws.build(self.repo, self.tmp / "prev", preview=True)
        self.assertTrue((self.tmp / "prev" / "about.html").is_file())

    def test_a_non_empty_out_needs_replace(self) -> None:
        self.manifest([{"copy": "site/about.html"}])
        out = self.tmp / "out"
        out.mkdir()
        (out / "old").write_text("x")
        with self.assertRaises(ws.SiteError):
            ws.build(self.repo, out)
        ws.build(self.repo, out, replace=True)
        self.assertFalse((out / "old").exists())


class Serve(unittest.TestCase):
    def test_rewriting(self) -> None:
        text = ('a="https://w0ts.github.io/jank/x.html" b="https://w0ts.github.io/Launchpad95/" '
                'c="https://w0ts.github.io/projects.json" d="https://w0ts.github.io/"')
        self.assertEqual(ws.rewrite(text, {"jank", ""}, {"projects.json"}),
                         'a="/jank/x.html" b="https://w0ts.github.io/Launchpad95/" c="/projects.json" d="/"')
        self.assertEqual(ws.rewrite(text, {"jank"}, set()).count("https://w0ts.github.io/"), 3)

    def test_optimists_port_is_refused(self) -> None:
        self.assertIn("reserved", ws.port_free(8766))

    def test_types(self) -> None:
        for ext, t in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".wasm", "application/wasm"),
                       (".json", "application/json"), (".webmanifest", "application/manifest+json")):
            self.assertTrue(ws.TYPES[ext].startswith(t), ext)

    def test_every_site_is_built_afresh_and_a_failed_one_is_not_served(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        for name, build in (("good", [{"copy": "a.html"}]), ("bad", [{"run": "echo broken >&2; exit 4"}])):
            (tmp / name).mkdir()
            (tmp / name / "a.html").write_text("new")
            (tmp / name / "site.json").write_text(json.dumps({"site": {"name": name, "prefix": name}, "build": build}))
        cache = tmp / "cache"
        (cache / "good").mkdir(parents=True)
        (cache / "good" / "a.html").write_text("old")            # an earlier build: replaced
        (cache / "bad").mkdir()                                  # an earlier build of a site that now fails: not served
        roots, failed = ws.build_all({"good": tmp / "good", "bad": tmp / "bad"}, cache)
        self.assertEqual(roots, {"good": cache / "good"})
        self.assertEqual(set(failed), {"bad"})
        self.assertIn("bad", ws.Served({}, roots, {}, failed).prefixes)   # its links stay local: they show why
        self.assertEqual((cache / "good" / "a.html").read_text(), "new")
        self.assertIn("broken", (cache / "bad.log").read_text())


if __name__ == "__main__":
    unittest.main()
