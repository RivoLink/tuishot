#!/usr/bin/env bash
# Install the skill for any AI agent that reads SKILL.md files.
#
# Usage:
#   ./install.sh                     for your user
#   ./install.sh PROJECT_DIR         for one project only
#   ./install.sh --to SKILLS_DIR...  in the skills folders of other agents
#
# The first two use .agents/skills, shared by several agents, and .claude/skills
# for Claude Code.
set -euo pipefail
skill=$(cd "$(dirname "$0")/skill/tuishot" && pwd)

usage() {
  sed -n '2,/^set /{/^#/s/^# \{0,1\}//p;}' "$0"
}
bad_usage() {
  usage >&2
  exit 2
}

# Turn the arguments into the list of skills folders.
case ${1:-} in
  -h | --help) usage; exit ;;
  --to) shift ;;
  -*) bad_usage ;;
  *) [ $# -le 1 ] || bad_usage
     base=${1:-$HOME}
     set -- "$base/.agents/skills" "$base/.claude/skills" ;;
esac
[ $# -gt 0 ] || bad_usage

for folder in "$@"; do
  target=$folder/tuishot
  mkdir -p "$target/scripts"
  cp "$skill/SKILL.md" "$target/"
  cp "$skill"/scripts/{tuishot.py,tuishot-docker{,.bat},Dockerfile{,.playwright}} "$target/scripts/"
  chmod +x "$target/scripts/tuishot-docker"
  echo "installed: $target"
done
