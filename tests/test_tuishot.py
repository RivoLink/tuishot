import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skill/tuishot/scripts/tuishot.py"
sys.path.insert(0, str(SCRIPT.parent))
import tuishot  # noqa: E402


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


def style_of(codes):
    return tuishot.parse_screen(f"\x1b[{codes}mA")[0][0][1]


class ParserTest(unittest.TestCase):
    def test_styles_and_colors(self):
        row = tuishot.parse_screen("\x1b[1;38;5;196mA\x1b[0;4mB")[0]
        self.assertTrue(row[0][1].bold)
        self.assertEqual(row[0][1].fg, (255, 0, 0))
        self.assertTrue(row[1][1].underline)
        self.assertFalse(row[1][1].bold)

    def test_underline_variants_do_not_change_other_styles(self):
        self.assertEqual(style_of("4:3"), tuishot.Style(underline=True))
        self.assertEqual(style_of("4;58;5;1"), tuishot.Style(underline=True))
        self.assertEqual(style_of("4;4:0"), tuishot.Style())

    def test_colors_with_colons(self):
        for codes in ("38:2::1:2:3", "38:2:1:2:3", "38;2;1;2;3"):
            self.assertEqual(style_of(codes).fg, (1, 2, 3))

    def test_style_is_found_after_an_accent(self):
        cells = tuishot.parse_screen("e\u0301 \x1b[1mbold\x1b[0m")
        self.assertTrue(tuishot.has_style(cells, {"text": "bold", "bold": True}))
        self.assertFalse(tuishot.has_style(cells, {"text": "bold", "bold": False}))

    def test_alternate_charset_is_translated_for_xterm(self):
        self.assertIn("┌─", tuishot.unshift("\x0elq\x0f"))

    def test_wide_characters_take_two_cells(self):
        self.assertEqual(tuishot.parse_screen("東a")[0][0][2], 2)


class CaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def copy(self, name):
        folder = self.tmp / name
        shutil.copytree(ROOT / "examples" / name, folder)
        return folder

    def test_examples(self):
        for name in ("colors", "menu-highlight"):
            result = run("case", str(self.copy(name)))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_failed_check_returns_1(self):
        folder = self.copy("menu-highlight")
        result = run("case", str(folder), "--after", "buggy")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("style not found", result.stdout)

    def test_before_without_the_problem_gives_a_warning(self):
        folder = str(self.copy("menu-highlight"))
        self.assertNotIn("warning", run("case", folder).stdout)
        result = run("case", folder, "--before", "fixed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("does not show the problem", result.stdout)

    def test_moving_screen_gives_a_warning(self):
        def shot(*steps):
            args = ["tuishot", "shot", "-o", str(self.tmp / "x"), *steps, "--",
                    "sh", "-c", "while :; do date +%N; sleep 0.05; done"]
            output = io.StringIO()
            with (mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(output),
                  mock.patch.object(tuishot.Terminal, "timeout", 2.0)):  # 10 s is long here
                self.assertEqual(tuishot.main(), 0)
            return output.getvalue()

        self.assertIn("never stopped", shot())
        self.assertNotIn("never stopped", shot("--wait", "1"))

    def test_semicolons_are_kept(self):
        out = self.tmp / "x"
        for args, text in ((["--type", "a;", "--type", "b", "--", "sh", "-c", "echo ready; cat"],
                            "ready\na;b"),
                           (["--", "echo", "x;", "y\\;"], "x; y\\;")):
            result = run("shot", "-o", str(out), *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(f"{out}.txt").read_text().strip(), text)

    def test_invalid_case_returns_2(self):
        for line in ('expects = ["x"]', 'style = [{ text = "x", blod = true }]', "cols = 'x'"):
            (self.tmp / "case.toml").write_text(f'command = ["echo", "x"]\n{line}\n')
            result = run("case", str(self.tmp))
            self.assertEqual(result.returncode, 2, line + result.stdout + result.stderr)

    def test_unknown_program_returns_2(self):
        self.assertEqual(run("shot", "-o", str(self.tmp / "x"), "--", "no-such-program").returncode, 2)


if __name__ == "__main__":
    unittest.main()
