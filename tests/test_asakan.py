import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "asakan.py"

CONFIG = {
    "title": "飲食業界 朝刊",
    "theme": "飲食業界",
    "sections": [{"key": "trend", "chip": "TREND", "title": "業界の動き"}],
    "indicators": [],
}


def edition(date, headline="見出し", body="本文"):
    return {
        "date": date,
        "weekday": "月",
        "headline": headline,
        "hitokoto": "ひとこと",
        "sections": [{"key": "trend", "stories": [{"title": "記事", "body": body}]}],
    }


def run(*args):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
    )


class Base(unittest.TestCase):
    folder_name = "paper"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name) / self.folder_name
        self.folder.mkdir()
        (self.folder / "config.json").write_text(
            json.dumps(CONFIG, ensure_ascii=False), encoding="utf-8"
        )
        self.addCleanup(self._tmp.cleanup)

    def add(self, ed):
        f = Path(self._tmp.name) / "new-edition.json"
        f.write_text(json.dumps(ed, ensure_ascii=False), encoding="utf-8")
        return run("add", self.folder, f)

    def editions(self):
        return json.loads((self.folder / "editions.json").read_text(encoding="utf-8"))

    def embedded(self):
        html = (self.folder / "index.html").read_text(encoding="utf-8")
        start = html.index('<script id="asakan-data" type="application/json">')
        start = html.index(">", start) + 1
        end = html.index("</script>", start)
        return html, json.loads(html[start:end])


class AddTests(Base):
    def test_add_creates_files_when_none_exist(self):
        r = self.add(edition("2026-12-07"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([e["date"] for e in self.editions()], ["2026-12-07"])
        self.assertTrue((self.folder / "index.html").exists())

    def test_add_inserts_newest_first(self):
        for d in ["2026-12-05", "2026-12-07", "2026-12-06"]:
            self.assertEqual(self.add(edition(d)).returncode, 0)
        self.assertEqual(
            [e["date"] for e in self.editions()],
            ["2026-12-07", "2026-12-06", "2026-12-05"],
        )

    def test_add_replaces_same_date(self):
        self.add(edition("2026-12-07", headline="古い"))
        self.add(edition("2026-12-07", headline="新しい"))
        eds = self.editions()
        self.assertEqual(len(eds), 1)
        self.assertEqual(eds[0]["headline"], "新しい")

    def test_add_caps_at_60(self):
        eds = [edition("2026-%02d-%02d" % (m, d)) for m in (9, 10) for d in range(1, 31)]
        (self.folder / "editions.json").write_text(json.dumps(eds), encoding="utf-8")
        self.assertEqual(self.add(edition("2026-12-07")).returncode, 0)
        out = self.editions()
        self.assertEqual(len(out), 60)
        self.assertEqual(out[0]["date"], "2026-12-07")
        self.assertNotIn("2026-09-01", [e["date"] for e in out])

    def test_add_rejects_bad_date(self):
        r = self.add(edition("12/7"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("date", r.stderr)
        self.assertFalse((self.folder / "editions.json").exists())

    def test_add_rejects_edition_without_headline(self):
        ed = edition("2026-12-07")
        del ed["headline"]
        r = self.add(ed)
        self.assertEqual(r.returncode, 1)
        self.assertIn("headline", r.stderr)


class BuildTests(Base):
    def test_build_embeds_config_and_editions(self):
        self.add(edition("2026-12-07"))
        _, data = self.embedded()
        self.assertEqual(data["config"]["title"], "飲食業界 朝刊")
        self.assertEqual(data["editions"][0]["date"], "2026-12-07")

    def test_build_escapes_script_close(self):
        evil = "</script><script>alert(1)</script>"
        self.add(edition("2026-12-07", body=evil))
        html, data = self.embedded()
        self.assertNotIn(evil, html)
        self.assertNotIn("<script>alert(1)", html)
        self.assertEqual(data["editions"][0]["sections"][0]["stories"][0]["body"], evil)

    def test_build_missing_editions_fails_and_keeps_index(self):
        (self.folder / "index.html").write_text("KEEP", encoding="utf-8")
        r = run("build", self.folder)
        self.assertEqual(r.returncode, 1)
        self.assertIn("editions.json", r.stderr)
        self.assertEqual((self.folder / "index.html").read_text(encoding="utf-8"), "KEEP")

    def test_build_bad_json_fails_and_keeps_index(self):
        (self.folder / "index.html").write_text("KEEP", encoding="utf-8")
        (self.folder / "editions.json").write_text("[{broken", encoding="utf-8")
        r = run("build", self.folder)
        self.assertEqual(r.returncode, 1)
        self.assertIn("editions.json", r.stderr)
        self.assertEqual((self.folder / "index.html").read_text(encoding="utf-8"), "KEEP")

    def test_build_missing_config_fails(self):
        (self.folder / "config.json").unlink()
        (self.folder / "editions.json").write_text("[]", encoding="utf-8")
        r = run("build", self.folder)
        self.assertEqual(r.returncode, 1)
        self.assertIn("config.json", r.stderr)

    def test_build_config_without_sections_fails(self):
        (self.folder / "config.json").write_text(
            json.dumps({"title": "t", "theme": "t", "sections": []}), encoding="utf-8"
        )
        (self.folder / "editions.json").write_text("[]", encoding="utf-8")
        r = run("build", self.folder)
        self.assertEqual(r.returncode, 1)
        self.assertIn("sections", r.stderr)

    def test_build_with_zero_editions_succeeds(self):
        (self.folder / "editions.json").write_text("[]", encoding="utf-8")
        r = run("build", self.folder)
        self.assertEqual(r.returncode, 0, r.stderr)
        _, data = self.embedded()
        self.assertEqual(data["editions"], [])


class PathTests(Base):
    folder_name = "わたしの 朝刊"

    def test_paths_with_space_and_japanese(self):
        r = self.add(edition("2026-12-07"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.folder / "index.html").exists())


if __name__ == "__main__":
    unittest.main()
