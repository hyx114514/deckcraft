#!/usr/bin/env bash
# Environment self-check. Run from Git Bash:  bash check.sh
# Prints OK/FAIL per item so a "file not found" can be traced to one line.

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fail=0

ok()   { printf '  OK    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n         -> %s\n' "$1" "$2"; fail=$((fail + 1)); }

echo "repo: $here"
echo

echo "[1] repo files"
for f in run.py README.md python/req2deck/cli.py dsh-plugin/src/index.js; do
  [ -f "$here/$f" ] && ok "$f" || bad "$f" "missing — are you in the req2deck checkout?"
done
echo

echo "[2] python"
if command -v python >/dev/null 2>&1; then
  ok "python = $(command -v python)"
  if python -c 'import pptx' >/dev/null 2>&1; then
    ok "python-pptx $(python -c 'import pptx;print(pptx.__version__)')"
  else
    bad "python-pptx" "pip install python-pptx"
  fi
  if python "$here/run.py" --help >/dev/null 2>&1; then
    ok "run.py --help"
  else
    bad "run.py --help" "python \"$here/run.py\" --help"
  fi
else
  bad "python" "not on PATH in this shell"
fi
echo

echo "[3] deepseek harness"
dsh_home="${DSH_HOME:-$HOME/.dsh}"
bin="$dsh_home/profiles/node_modules/@deepseek-ai/dsh/lib/bin.js"
if [ -f "$bin" ]; then
  ok "dsh cli"
else
  bad "dsh cli" "not at $bin — set DSH_HOME if dsh lives elsewhere"
fi
if [ -d "$dsh_home/profiles/web/node_modules/req2deck-dsh" ]; then
  ok "plugin installed in profile 'web'"
else
  bad "plugin install" "cp -r \"$here/dsh-plugin\" \"$dsh_home/profiles/web/node_modules/req2deck-dsh\""
fi
if command -v pnpm >/dev/null 2>&1 || command -v pnpm.cmd >/dev/null 2>&1; then
  ok "pnpm (needed by 'dsh plugin add')"
else
  bad "pnpm" "corepack enable, then reopen the shell — 'dsh plugin add' cannot run without it"
fi
echo

echo "[4] git remote"
cd "$here" || exit 1
if git remote get-url origin >/dev/null 2>&1; then
  ok "origin = $(git remote get-url origin)"
else
  bad "origin" "git remote add origin https://github.com/<你的用户名>/req2deck.git   (no angle brackets in the real command)"
fi
echo

if [ "$fail" -eq 0 ]; then
  echo "all checks passed"
else
  echo "$fail check(s) failed"
fi
exit "$fail"
