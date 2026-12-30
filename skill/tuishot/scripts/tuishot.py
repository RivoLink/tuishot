#!/usr/bin/env python3
"""Drive any terminal program in tmux, then save and check what it displays.

  tuishot.py shot -o NAME [--cols N] [--rows N] [--wait TEXT] [--key KEY]
                  [--type TEXT] [--sleep SECONDS] [--renderer NAME]
                  -- COMMAND [ARG...]
  tuishot.py case DIR [--before PROGRAM] [--after PROGRAM] [--renderer NAME]

Writes NAME.png (image) and NAME.txt (plain text).
Exit status: 0 success, 1 a check failed, 2 bad usage or no capture.
Needs: Python 3.11+, tmux, Pillow and the DejaVu Sans Mono font.
Renderers: pillow (default) or playwright, which draws with xterm.js in Chromium
and also needs the playwright package and @xterm/xterm (see XTERM_DIR).
TUISHOT_RENDERER sets the default.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import traceback
import unicodedata
from dataclasses import dataclass, fields, replace
from pathlib import Path

FONT_SIZE = 20
LINE_HEIGHT = 26
DEFAULT_FG = (208, 210, 218)
DEFAULT_BG = (24, 24, 30)
BASIC_COLORS = [  # the 16 standard terminal colors
    (0, 0, 0), (205, 49, 49), (13, 188, 121), (229, 229, 16),
    (36, 114, 200), (188, 63, 188), (17, 168, 205), (229, 229, 229),
    (102, 102, 102), (241, 76, 76), (35, 209, 139), (245, 245, 67),
    (59, 142, 234), (214, 112, 214), (41, 184, 219), (255, 255, 255),
]
# Line drawing characters some programs send with the alternate charset
ACS = str.maketrans("jklmnqtuvwxa`~", "┘┐┌└┼─├┤┴┬│▒◆·")
TOKEN = re.compile(
    r"\x1b\[([\d;:]*)m"               # 1: colors and styles
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # titles and hyperlinks, ignored
    r"|\x1b\[[\d;?]*[A-Za-z]|\x1b.?"  # other escapes, ignored
    r"|([\x0e\x0f])"                  # 2: alternate charset on / off
    r"|([^\x1b\x0e\x0f]+)"            # 3: text
)


class CaptureError(Exception):
    pass


@dataclass(frozen=True)
class Style:
    fg: tuple = DEFAULT_FG
    bg: tuple = DEFAULT_BG
    bold: bool = False
    dim: bool = False
    italic: bool = False
    underline: bool = False
    reverse: bool = False
    strike: bool = False

    def colors(self):
        fg, bg = (self.bg, self.fg) if self.reverse else (self.fg, self.bg)
        if self.dim:
            fg = tuple((a + b) // 2 for a, b in zip(fg, bg))
        return fg, bg


# --- ANSI parsing ------------------------------------------------------------

def color_256(n):
    if n < 16:
        return BASIC_COLORS[n]
    if n < 232:
        levels = (0, 95, 135, 175, 215, 255)
        n -= 16
        return levels[n // 36], levels[n // 6 % 6], levels[n % 6]
    return (8 + (n - 232) * 10,) * 3


# What each SGR code changes in the style
SGR = {
    1: {"bold": True}, 2: {"dim": True}, 3: {"italic": True},
    7: {"reverse": True}, 9: {"strike": True},
    22: {"bold": False, "dim": False}, 23: {"italic": False}, 24: {"underline": False},
    27: {"reverse": False}, 29: {"strike": False},
    39: {"fg": DEFAULT_FG}, 49: {"bg": DEFAULT_BG},
}
for i in range(8):
    SGR[30 + i], SGR[90 + i] = {"fg": BASIC_COLORS[i]}, {"fg": BASIC_COLORS[i + 8]}
    SGR[40 + i], SGR[100 + i] = {"bg": BASIC_COLORS[i]}, {"bg": BASIC_COLORS[i + 8]}


def apply_sgr(params, style):
    """Apply codes such as "1;38;5;196". A ":" adds details to a code, as in "4:3"."""
    items = iter(params.split(";"))
    for item in items:
        code, *details = (int(n or 0) for n in item.split(":"))
        if code == 0:
            style = Style()
        elif code == 4:  # 4:0 is off, 4:3 is a curly underline
            style = replace(style, underline=details != [0])
        elif code in SGR:
            style = replace(style, **SGR[code])
        elif code in (38, 48, 58):  # text, background and underline color
            if not details:  # the color is in the next items: 5;N or 2;R;G;B
                mode = int(next(items, 0) or 0)
                count = {5: 1, 2: 3}.get(mode, 0)
                details = [mode, *(int(next(items, 0) or 0) for _ in range(count))]
            color = color_256(details[-1]) if details[0] == 5 else tuple(details[-3:])
            if details[0] in (2, 5) and code != 58:  # underline color is not drawn
                style = replace(style, **{"fg" if code == 38 else "bg": color})
    return style


def cell_width(char):
    if unicodedata.combining(char) or char in "\u200d\ufe0f":
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def parse_screen(ansi):
    """Turn captured output into rows of cells: [text, style, width]."""
    rows, style, alternate = [], Style(), False
    for line in ansi.split("\n"):
        cells = []
        for sgr, shift, text in (m.groups() for m in TOKEN.finditer(line)):
            if sgr is not None:
                style = apply_sgr(sgr, style)
            elif shift:
                alternate = shift == "\x0e"
            elif text:
                for char in text.translate(ACS) if alternate else text:
                    width = cell_width(char)
                    if width:
                        cells.append([char, style, width])
                    elif cells:
                        cells[-1][0] += char
        rows.append(cells)
    return rows


# --- Rendering ---------------------------------------------------------------

def load_fonts():
    from PIL import ImageFont

    folders = [
        os.environ.get("FONT_DIR", ""),
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/TTF",
        "/usr/share/fonts/dejavu-sans-mono-fonts",
        os.environ.get("PREFIX", "/usr") + "/share/fonts/TTF",
        "/Library/Fonts",
        str(Path.home() / "Library/Fonts"),
    ]
    for folder in map(Path, filter(None, folders)):
        regular = folder / "DejaVuSansMono.ttf"
        if regular.is_file():
            def font(suffix):
                path = folder / f"DejaVuSansMono{suffix}.ttf"
                return ImageFont.truetype(str(path if path.is_file() else regular), FONT_SIZE)
            return {(False, False): font(""), (True, False): font("-Bold"),
                    (False, True): font("-Oblique"), (True, True): font("-BoldOblique")}
    raise CaptureError("DejaVu Sans Mono not found: install it or set FONT_DIR")


def load_wide_font():
    """A font for CJK characters, which DejaVu does not have. None if not found."""
    from PIL import ImageFont

    path = os.environ.get("FONT_WIDE", "")
    if not path and shutil.which("fc-match"):
        path = subprocess.run(["fc-match", "-f", "%{file}", "monospace:lang=ja"],
                              capture_output=True, text=True).stdout
    return ImageFont.truetype(path, FONT_SIZE) if os.path.isfile(path) else None


def render(rows, cols, height):
    from PIL import Image, ImageDraw

    fonts = load_fonts()
    has_wide = any(width == 2 for cells in rows for _, _, width in cells)
    wide_font = load_wide_font() if has_wide else None
    cell = round(fonts[False, False].getlength("M"))
    image = Image.new("RGB", ((cols + 2) * cell, (height + 2) * LINE_HEIGHT), DEFAULT_BG)
    draw = ImageDraw.Draw(image)
    for row, cells in enumerate(rows[:height], 1):
        x, y = cell, row * LINE_HEIGHT
        for text, style, width in cells:
            fg, bg = style.colors()
            end = x + width * cell
            draw.rectangle([x, y, end - 1, y + LINE_HEIGHT - 1], fill=bg)
            if text != " ":
                font = fonts[style.bold, style.italic]
                if width == 2 and wide_font:
                    font = wide_font
                draw.text((x, y), text, font=font, fill=fg)
            if style.underline:
                draw.line([x, y + LINE_HEIGHT - 3, end - 1, y + LINE_HEIGHT - 3], fill=fg)
            if style.strike:
                draw.line([x, y + LINE_HEIGHT // 2, end - 1, y + LINE_HEIGHT // 2], fill=fg)
            x = end
    return image


# --- Rendering with xterm.js -------------------------------------------------

def unshift(ansi):
    """Replace alternate charset text by real line characters for xterm.js."""
    out, alternate = [], False
    for match in TOKEN.finditer(ansi.replace("\n", "\x1b[E")):
        if match[2]:
            alternate = match[2] == "\x0e"
        elif match[3] and alternate:
            out.append(match[3].translate(ACS))
        else:
            out.append(match[0])
    return "".join(out)


def find_xterm():
    here = Path(__file__).resolve().parent
    for folder in (os.environ.get("XTERM_DIR", ""), "/opt/xterm",
                   here / "node_modules/@xterm/xterm", "node_modules/@xterm/xterm"):
        if folder and (Path(folder) / "lib/xterm.js").is_file():
            return Path(folder)
    raise CaptureError("xterm.js not found: npm install @xterm/xterm@6.0.0 or set XTERM_DIR")


def render_playwright(ansi, cols, rows, path):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise CaptureError("the playwright package is not installed")
    xterm = find_xterm()
    names = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")
    theme = {"background": hex_color(DEFAULT_BG), "foreground": hex_color(DEFAULT_FG)}
    for i, name in enumerate(names):
        theme[name] = hex_color(BASIC_COLORS[i])
        theme["bright" + name.title()] = hex_color(BASIC_COLORS[i + 8])
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 4000, "height": 4000})
            page.set_content(f'<body style="margin:0"><div id="frame" style="display:inline-block;'
                             f'padding:{LINE_HEIGHT}px 12px;background:{theme["background"]}">'
                             '<div id="terminal"></div></div>')
            page.add_style_tag(path=xterm / "css/xterm.css")
            page.add_script_tag(path=xterm / "lib/xterm.js")
            page.evaluate("""async ([ansi, options]) => {
                await document.fonts.ready;
                const terminal = new Terminal(options);
                terminal.open(document.getElementById("terminal"));
                await new Promise((done) => terminal.write("\\x1b[?25l" + ansi, done));
                await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
            }""", [unshift(ansi), {"cols": cols, "rows": rows, "theme": theme, "fontSize": FONT_SIZE,
                                   "fontFamily": '"DejaVu Sans Mono", monospace'}])
            page.locator("#frame").screenshot(path=path)
            browser.close()
    except Error as error:
        raise CaptureError(f"playwright: {error}")


# --- tmux session ------------------------------------------------------------

UNSTABLE = "warning: the screen never stopped changing, the image is one moment of it"


class Terminal:
    """One program in its own tmux server, with a throwaway HOME."""

    timeout = 10.0  # seconds to wait for a text or for a still screen

    def __init__(self, command, cols, rows, cwd=None, env=None, real_home=False):
        if not shutil.which("tmux"):
            raise CaptureError("tmux is not installed")
        self.command, self.cols, self.rows, self.cwd = command, cols, rows, cwd
        self.extra_env, self.real_home = env or {}, real_home
        self.stable = True  # False when the last wait for a still screen timed out

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tuishot-")
        root = Path(self.tmp.name)
        self.status = root / "status"
        self.socket = str(root / "tmux.sock")
        env = dict(os.environ)
        env.pop("TMUX", None)
        if not self.real_home:  # the user's own settings must not change the result
            env["HOME"] = str(root)
            for name in ("config", "cache", "data", "state"):
                env[f"XDG_{name.upper()}_HOME"] = str(root / name)
        env.update(COLORTERM="truecolor", LANG=env.get("LANG") or "C.UTF-8")
        env.update(self.extra_env)
        env["TUISHOT_STATUS"] = str(self.status)
        # Keep the pane open after the program ends, so plain commands work too.
        wrapper = '"$@"; echo $? > "$TUISHOT_STATUS"; exec sleep 86400'
        self.tmux("new-session", "-d", "-x", str(self.cols), "-y", str(self.rows),
                  "sh", "-c", wrapper, "tuishot", *self.command, env=env, cwd=self.cwd)
        self.tmux("set-option", "status", "off")
        self.tmux("resize-window", "-x", str(self.cols), "-y", str(self.rows))
        return self

    def __exit__(self, *_):
        subprocess.run(["tmux", "-S", self.socket, "kill-server"], capture_output=True)
        self.tmp.cleanup()

    def tmux(self, *args, **options):
        # tmux ends a command at an argument that ends with ";", unless escaped.
        args = [a[:-1] + "\\;" if a.endswith(";") else a for a in args]
        done = subprocess.run(["tmux", "-S", self.socket, "-u", "-f", "/dev/null", *args],
                              capture_output=True, text=True, errors="replace", **options)
        if done.returncode:
            raise CaptureError(f"tmux: {done.stderr.strip()}")
        return done.stdout

    def text(self):
        return self.tmux("capture-pane", "-p")

    def ansi(self):
        return self.tmux("capture-pane", "-p", "-e", "-N").removesuffix("\n")

    def exit_status(self):
        try:
            return int(self.status.read_text())
        except (OSError, ValueError):
            return None

    def settle(self, quiet=0.5):
        """Wait until something is shown and stops changing, and set self.stable."""
        last, since = None, time.monotonic()
        deadline = since + self.timeout
        while time.monotonic() < deadline:
            screen, now = self.ansi(), time.monotonic()
            if screen != last:
                last, since = screen, now
            elif now - since >= quiet and (self.text().strip() or self.exit_status() is not None):
                self.stable = True
                return
            time.sleep(0.05)
        self.stable = False

    def wait_for(self, expected):
        deadline = time.monotonic() + self.timeout
        while expected not in self.text():
            if time.monotonic() > deadline:
                raise CaptureError(f"never appeared: {expected!r}\n{self.text().rstrip()}")
            time.sleep(0.05)
        self.stable = True  # the screen asked for is there, even if it still moves

    def run(self, step):
        (kind, value), = step.items()
        if kind == "wait":
            return self.wait_for(value)
        if kind == "sleep":
            time.sleep(float(value))
        elif kind == "key":
            self.tmux("send-keys", "--", value)
        elif kind == "type":
            self.tmux("send-keys", "-l", "--", value)
        else:
            raise CaptureError(f"unknown step: {kind}")
        time.sleep(0.1)
        self.settle()


def capture(command, out, *, cols=80, rows=24, steps=(), renderer="pillow", **options):
    """Run the steps, write OUT.png and OUT.txt, return what was on screen."""
    with Terminal(command, cols, rows, **options) as terminal:
        terminal.settle()
        for step in steps:
            terminal.run(step)
        text, ansi = terminal.text(), terminal.ansi()
        cells = parse_screen(ansi)
        status = terminal.exit_status()
    if status in (126, 127):
        raise CaptureError(f"cannot run: {command[0]}\n{text.strip()}")
    out.parent.mkdir(parents=True, exist_ok=True)
    Path(f"{out}.txt").write_text(text, encoding="utf-8")
    if renderer == "playwright":
        render_playwright(ansi, cols, rows, f"{out}.png")
    else:
        render(cells, cols, rows).save(f"{out}.png")
    return {"text": text, "cells": cells, "exit_status": status, "stable": terminal.stable}


# --- Checks ------------------------------------------------------------------

def hex_color(color):
    return "#%02x%02x%02x" % color


def has_style(cells, rule):
    """True if one occurrence of rule["text"] has all the requested styles."""
    text = rule["text"]
    wanted = {k: v.lower() if k in ("fg", "bg") else v for k, v in rule.items() if k != "text"}

    def matches(style):
        actual = {**vars(style), "fg": hex_color(style.fg), "bg": hex_color(style.bg)}
        return all(actual[k] == v for k, v in wanted.items())

    for row in cells:
        line = "".join(chars for chars, _, _ in row)
        # One style per character: a cell has several when it holds an accent.
        styles = [style for chars, style, _ in row for _ in chars]
        start = line.find(text)
        while start >= 0:
            if all(map(matches, styles[start:start + len(text)])):
                return True
            start = line.find(text, start + 1)
    return False


def check(screen, rules):
    failures = [f"missing text: {t!r}" for t in rules.get("expect", []) if t not in screen["text"]]
    failures += [f"unwanted text: {t!r}" for t in rules.get("reject", []) if t in screen["text"]]
    failures += [f"style not found: {r}" for r in rules.get("style", [])
                 if not has_style(screen["cells"], r)]
    if "exit_status" in rules and screen["exit_status"] != rules["exit_status"]:
        failures.append(f"exit status is {screen['exit_status']}, not {rules['exit_status']}")
    return failures


# --- Cases -------------------------------------------------------------------

def side_by_side(folder):
    from PIL import Image

    images = [Image.open(folder / f"{name}.png") for name in ("before", "after")]
    gap = 12
    sheet = Image.new("RGB", (sum(i.width for i in images) + gap,
                              max(i.height for i in images)), (200, 60, 60))
    sheet.paste(images[0], (0, 0))
    sheet.paste(images[1], (images[0].width + gap, 0))
    sheet.save(folder / "compare.png")


CHECK_KEYS = {"expect", "reject", "style", "exit_status"}
CASE_KEYS = CHECK_KEYS | {"command", "program", "cols", "rows", "steps", "env", "real_home"}
STYLE_KEYS = {"text"} | {field.name for field in fields(Style)}


def load_case(folder):
    """Read case.toml and refuse unknown keys: a typo must not skip a check."""
    try:
        case = tomllib.loads((folder / "case.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CaptureError(f"cannot read case.toml: {error}")
    shared = {k: v for k, v in case.items() if k not in ("before", "after")}
    unknown = set()
    for table in (shared, case.get("before", {}), case.get("after", {})):
        unknown |= set(table) - CASE_KEYS
        for rule in table.get("style", []):
            unknown |= set(rule) - STYLE_KEYS
            if "text" not in rule:
                raise CaptureError(f"case.toml: style without text: {rule}")
    if unknown:
        raise CaptureError(f"case.toml: unknown keys: {', '.join(sorted(unknown))}")
    return case


def build_command(side, settings, program):
    """The command of one side, with {program} replaced."""
    if program and os.sep in program:
        program = str(Path(program).resolve())  # given relative to the caller
    program = program or settings.get("program", "")
    command = [a.replace("{program}", program) for a in settings.get("command", ["{program}"])]
    if not all(command):
        raise CaptureError(f"no program for '{side}': set it in case.toml or use --{side}")
    return command


def run_side(folder, side, case, program, renderer):
    """Capture and check "before" or "after". Return its part of the report."""
    own = case.get(side, {})
    settings = {**case, **own}  # keys of [before] and [after] replace the shared ones
    command = build_command(side, settings, program)
    env = {k: str(v) for k, v in settings.get("env", {}).items()}
    if (folder / "config").is_dir():
        env["XDG_CONFIG_HOME"] = str(folder / "config")
    options = {k: settings[k] for k in ("cols", "rows", "steps", "real_home") if k in settings}
    screen = capture(command, folder / side, cwd=folder, env=env, renderer=renderer, **options)

    # Shared checks describe the wanted behavior, so they apply to "after" only.
    failures = check(screen, settings if side == "after" else own)
    result = {"command": command, "exit_status": screen["exit_status"],
              "stable": screen["stable"], "failures": failures}
    warnings = [] if screen["stable"] else [UNSTABLE]
    wanted = {**case, **case.get("after", {})}
    if side == "before" and CHECK_KEYS & set(wanted):
        result["shows_problem"] = bool(check(screen, wanted))
        if not result["shows_problem"]:
            warnings.append('warning: "before" passes the checks of "after", '
                            "so it does not show the problem")

    print(f"{side}: {'FAIL' if failures else 'ok'} -> {folder / side}.png")
    for line in failures + warnings:
        print(f"  {line}")
    return result


def run_case(folder, programs, renderer):
    folder = folder.resolve()
    case = load_case(folder)
    for stale in ("before.png", "before.txt", "after.png", "after.txt", "compare.png", "result.json"):
        (folder / stale).unlink(missing_ok=True)

    sides = ["before", "after"] if "before" in case or programs["before"] else ["after"]
    report = {side: run_side(folder, side, case, programs[side], renderer) for side in sides}
    if len(sides) == 2:
        side_by_side(folder)
    (folder / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 1 if any(side["failures"] for side in report.values()) else 0


# --- Command line ------------------------------------------------------------

class AddStep(argparse.Action):
    """Keep --key, --type, --wait and --sleep in the order they were given."""

    def __call__(self, parser, namespace, value, option=None):
        namespace.steps = [*namespace.steps, {option.lstrip("-"): value}]


def main():
    parser = argparse.ArgumentParser(prog="tuishot", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    shot = commands.add_parser("shot", help="capture one screen")
    shot.add_argument("-o", "--out", required=True, type=Path)
    shot.add_argument("--cols", type=int, default=80)
    shot.add_argument("--rows", type=int, default=24)
    shot.add_argument("--real-home", action="store_true", help="use your own configuration")
    for name, kind in (("--key", str), ("--type", str), ("--wait", str), ("--sleep", float)):
        shot.add_argument(name, type=kind, action=AddStep, dest="steps", default=[])
    shot.add_argument("command", nargs="+", help="program and arguments, after --")
    case = commands.add_parser("case", help="run DIR/case.toml")
    case.add_argument("dir", type=Path)
    case.add_argument("--before")
    case.add_argument("--after")
    for command in (shot, case):
        command.add_argument("--renderer", choices=("pillow", "playwright"),
                             default=os.environ.get("TUISHOT_RENDERER") or "pillow")
    args = parser.parse_args()

    try:
        if args.action == "case":
            return run_case(args.dir, {"before": args.before, "after": args.after},
                            args.renderer)
        screen = capture(args.command, args.out, cols=args.cols, rows=args.rows,
                         steps=args.steps, real_home=args.real_home, renderer=args.renderer)
        print(f"ok -> {args.out}.png, {args.out}.txt")
        if not screen["stable"]:
            print(UNSTABLE)
        return 0
    except (CaptureError, ImportError) as error:
        print(f"error: {error}", file=sys.stderr)
    except Exception:  # Python would exit with 1, which means "a check failed"
        traceback.print_exc()
    return 2


if __name__ == "__main__":
    sys.exit(main())
