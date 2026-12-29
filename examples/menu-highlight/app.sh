#!/usr/bin/env bash
# A tiny menu. Run with "buggy" to lose the highlight of the selected line.
items=(Open Save Quit)
selected=0
while true; do
  printf '\033[H\033[2J\033[1mMenu\033[0m\n'
  for i in "${!items[@]}"; do
    if [ "$i" = "$selected" ] && [ "${1:-}" != buggy ]; then
      printf '\033[7m> %s\033[0m\n' "${items[$i]}"
    else
      printf '  %s\n' "${items[$i]}"
    fi
  done
  IFS= read -rsn1 key || exit 0
  case $key in
    j) selected=$(((selected + 1) % 3)) ;;
    q) exit 0 ;;
  esac
done
