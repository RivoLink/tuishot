# tuishot

**Give your AI agent eyes on the terminal.**

tuishot runs any terminal program in a hidden tmux session, sends keys, saves the
screen as an image and as text, and checks what is shown.

## Install the skill

You only need [Docker](#requirements).

**With your AI agent**, paste this prompt:

```text
Install the skill https://github.com/RivoLink/tuishot
```

**By hand**, on Windows from WSL or Git Bash:

```bash
git clone https://github.com/RivoLink/tuishot
cd tuishot
./install.sh                          # Claude Code, Codex and others
./install.sh /path/to/repo            # same, for one project only
./install.sh --to ~/.my-agent/skills  # any other agent
```

Then ask your agent, for example: "Use tuishot to check that the selected menu
line is highlighted."

## Requirements

- **With Docker**: nothing else. The image is built on first use.
- **Without Docker**, on Linux, macOS or WSL: Python 3.11+, tmux, Pillow and the
  DejaVu Sans Mono font. On Debian or Ubuntu:
  `sudo apt install tmux python3-pil fonts-dejavu`

## Use it by hand

```bash
alias tuishot="$PWD/skill/tuishot/scripts/tuishot-docker"
# without Docker: alias tuishot="python3 $PWD/skill/tuishot/scripts/tuishot.py"

tuishot shot -o workspace/demo/screen -- ls --color=always /
tuishot case examples/menu-highlight
```

- `shot` saves one screen as `.png` and `.txt`.
- `case` runs the checks of a `case.toml` file. This example compares a broken
  menu with a fixed one, in `compare.png`. See the [file format](skill/tuishot/SKILL.md#casetoml).

From cmd or PowerShell, use `tuishot-docker.bat`, which needs Git for Windows.

## Renderers

Images are drawn with Pillow, which is small and fast. For a result closer to a
real terminal, use xterm.js in Chromium:

```bash
tuishot case examples/colors --renderer playwright
```

- **With Docker**, the first run builds a second, much bigger image.
- **Without Docker**, install the Python playwright package, its Chromium and
  @xterm/xterm 6.0.0, then set `XTERM_DIR` to the @xterm/xterm folder.

## Docker options

| Variable              | Use                                             |
|-----------------------|-------------------------------------------------|
| `TUISHOT_RENDERER`    | Default renderer, `pillow` or `playwright`      |
| `TUISHOT_BASE`        | Base image, such as `ubuntu:24.04`              |
| `TUISHOT_IMAGE`       | Your own image, used as is                      |
| `TUISHOT_BUILD_ARGS`  | Extra build options, such as proxy settings     |
| `TUISHOT_DOCKER_ARGS` | Extra run options, such as mounts or no network |

The container only sees the current folder, and only runs Linux programs.

- **"GLIBC not found"**: set `TUISHOT_BASE` to the system that built the program.
- **Missing program**: put its Linux binary in the current folder, for example in
  `workspace/bin/`. No new image is needed.
- **Missing packages**, such as Node.js: build an image on top of tuishot, then set
  `TUISHOT_IMAGE` to its name. Find the tag with `docker images tuishot`.

  ```dockerfile
  FROM tuishot:1234567890
  RUN apt-get update && apt-get install -y nodejs
  ```

## Limitations

- The image is redrawn from the terminal content, not photographed.
- Mouse input and inline graphics (Sixel, Kitty) are not supported.
- Emoji may be missing. Without Docker, CJK characters need a CJK font, found
  automatically or set with `FONT_WIDE`.
- This is not a sandbox. Without Docker, programs run with your rights. With
  Docker, they can still change the current folder and use the network.

## Tests

They need the "without Docker" requirements.

```bash
python3 -m unittest discover tests
```

## License

[MIT](LICENSE)
