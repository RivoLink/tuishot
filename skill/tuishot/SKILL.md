---
name: tuishot
description: See and test what a terminal program displays (TUI or CLI). Use it to reproduce or verify a display bug, check a UI change, compare two builds, or take screenshots of a terminal app for a report.
---

# tuishot

**Give your AI agent eyes on the terminal.**

Run a program in a hidden terminal, send keys, and save the screen as PNG and
text. `SKILL_DIR` is the folder of this file.

## How to run it

**Use Docker when it is available.** Below, `tuishot` means one of:

- With Docker: `bash SKILL_DIR/scripts/tuishot-docker`
- With Docker, from cmd or PowerShell: `SKILL_DIR\scripts\tuishot-docker.bat`,
  which needs Git for Windows
- Without Docker: `python3 SKILL_DIR/scripts/tuishot.py`, which needs Python 3.11+,
  tmux, Pillow and the DejaVu Sans Mono font. If one is missing, give the user the
  install command and ask before installing it.

With Docker:

- Run it from the project root and keep programs, inputs and outputs inside: only
  the current folder is visible. For another path, set
  `TUISHOT_DOCKER_ARGS="-v /path:/path:ro"`.
- The program must be a Linux build, not a macOS or Windows one.
- "GLIBC not found": set `TUISHOT_BASE` to the system that built the program, for
  example `ubuntu:24.04`.
- **Do not build an image for a missing program.** Put its Linux binary in
  `workspace/bin/` and run it from there, for example `workspace/bin/glow`. Most Go
  and Rust programs are a single file in their official releases. If you must
  download it, ask the user once, and reuse it afterwards.
- Build an image only when the program cannot run without system packages, such as
  Node.js. First look for one already made (`docker images`). If there is none, ask
  the user, build it `FROM` a tuishot image, and set `TUISHOT_IMAGE` to its name.
- If you built an image for a test, ask the user at the end whether to delete it,
  giving its name and size. If yes, run `docker rmi NAME`. Never delete an image you
  did not build, and keep `tuishot` and `tuishot-playwright`: every test reuses them.

## Look at a screen

```bash
tuishot shot -o workspace/try/screen \
  --cols 100 --rows 30 --wait "Ready" --key Down --key Enter -- ./myapp --flag
```

Read `screen.txt` for the content and open `screen.png` for colors and layout.

- Steps (`--wait`, `--key`, `--type`, `--sleep`) run in the order given.
- Keys use tmux names: `Enter`, `Escape`, `Tab`, `BSpace`, `Up`, `C-c`, `M-x`, `F1`.
- If box drawing, symbols or wide characters look wrong, add
  `--renderer playwright` before `--` (it also works with `case`). It draws with
  xterm.js in Chromium. The first run is a big download, so tell the user before.
  A custom `TUISHOT_IMAGE` must already contain Playwright.

## Fix a bug or check a feature

1. Create `workspace/<name>/` with a `case.toml` and the input files.
2. **Before changing any code**, run it on the current program. The check must fail
   for the reported reason. If it does not, say so and ask for details.
3. Keep a copy of the old build, or use a released version.
4. Change the code, add a unit test, and build.
5. Run the case with both programs, then open `compare.png`:

   ```bash
   tuishot case workspace/<name> --before path/to/old --after path/to/new
   ```

6. Write `workspace/<name>/readme.md`: problem or request, cause or result, and
   the two images.

## case.toml

```toml
command = ["{program}", "input.md"]  # runs inside the case folder
cols = 80
rows = 24
steps = [{ wait = "Guide" }, { key = "t" }]  # also type, sleep

# Checks on "after": the wanted behavior
expect = ["TABLE OF CONTENTS"]
reject = ["error"]
style = [{ text = "Total", bold = true, fg = "#50a0ff" }]
# exit_status = 0  # for programs that end by themselves

[before]  # optional, replaces shared settings for the old program
steps = [{ key = "t" }]
reject = ["panic"]
```

- Styles: `bold`, `dim`, `italic`, `underline`, `reverse`, `strike`, `fg`, `bg`.
- Put shared keys above the first table. Unknown keys are refused.
- "before" runs only with `--before` or a `[before]` table.
- The program gets an empty `HOME`, so local settings do not change the result.
  Set `real_home = true` to use the real one.
- A `config/` folder in the case is used as `XDG_CONFIG_HOME`.

## Results

Exit status: `0` all checks pass, `1` a check failed, `2` the case is invalid or
the capture failed. `case` also writes a summary to `result.json`.

Warnings do not change the exit status, but never ignore them:

- `"before" passes the checks of "after"`: the problem was not reproduced, so the
  case proves nothing. Fix the steps or the checks.
- `the screen never stopped changing`: something is animated. End the steps with
  `wait` to capture the right moment.

## Rules

- Never claim a fix from a passing check alone: open the images.
- The image is redrawn from the terminal content: it does not show problems of a
  font or of one terminal. Mouse input and inline graphics are not supported.
- Run only programs the user asked you to test. This is not a sandbox: they run
  with the user's rights. In Docker, they can still change the current folder and
  use the network.
