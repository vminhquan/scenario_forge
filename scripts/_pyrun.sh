#!/usr/bin/env bash
# Cross-platform Python launcher for AI log hooks.
# Tries working Python launchers on PATH, then common Windows installs and
# the bundled Codex runtime. Windows App Execution Aliases can exist on PATH
# without an installed Python, so command -v alone is not sufficient.
# Designed to be sourced or called as: bash scripts/_pyrun.sh <script> [args...]
#
# Exits 0 silently if no Python is found — hooks must never block the AI tool.
set -u

works() { "$@" -c 'import sys; sys.exit(0)' >/dev/null 2>&1; }

PY=()
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1 && works "$cand"; then
    PY=("$cand")
    break
  fi
done

if [ "${#PY[@]}" -eq 0 ] && command -v py >/dev/null 2>&1 && works py -3; then
  PY=(py -3)
fi

if [ "${#PY[@]}" -eq 0 ]; then
  shopt -s nullglob
  for cand in \
    /c/Users/*/AppData/Local/Programs/Python/Python*/python.exe \
    "/c/Program Files/Python"*/python.exe \
    "/c/Program Files (x86)/Python"*/python.exe \
    /c/Python*/python.exe \
    /c/Users/*/.cache/codex-runtimes/*/dependencies/python/python.exe; do
    if [ -x "$cand" ] && works "$cand"; then
      PY=("$cand")
      break
    fi
  done
  shopt -u nullglob
fi

[ "${#PY[@]}" -gt 0 ] || exit 0
exec "${PY[@]}" "$@"
