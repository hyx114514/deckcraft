#!/usr/bin/env bash
# One-shot publish: repo description, topics, and push of any pending commits.
#
#   bash publish.sh
#
# Uses the local gh CLI in .tools/ when present, so authentication happens in the
# browser and no token is ever typed, logged, or written to disk.
set -u
cd "$(dirname "$0")" || exit 1

REPO="hyx114514/req2deck"
PROXY="http://127.0.0.1:7897"
GH="$PWD/.tools/gh.exe"
[ -x "$GH" ] || GH="$(command -v gh 2>/dev/null || true)"

step() { printf '\n== %s ==\n' "$1"; }

if [ -z "$GH" ]; then
  echo "gh not found. Put gh.exe in .tools/ or install it, or use GH_TOKEN=... bash publish.sh" >&2
  exit 2
fi

# github.com is unreachable on some networks without the local proxy; use it
# only when it is actually listening, so the script also works without one.
PUSH_ARGS=()
if (exec 3<>/dev/tcp/127.0.0.1/7897) 2>/dev/null; then
  export HTTPS_PROXY="$PROXY" HTTP_PROXY="$PROXY"
  PUSH_ARGS=(-c "http.https://github.com.proxy=$PROXY")
fi

if ! "$GH" auth status >/dev/null 2>&1; then
  step "0/4 GitHub sign-in"
  echo "A one-time code will appear below. Open the URL, paste the code, approve."
  "$GH" auth login --hostname github.com --git-protocol https --web || exit 2
fi

step "1/4 Repository description and homepage"
"$GH" repo edit "$REPO" \
  --description "Requirement -> HTML preview -> standards-compliant PPTX deck, from one shared display list. Ships as a DeepSeek Harness bundle, a CLI, and a Python library." \
  --homepage "https://github.com/$REPO" || exit 1

step "2/4 Topics"
"$GH" repo edit "$REPO" \
  --add-topic pptx,powerpoint,slides,presentation,html,python,deepseek,deepseek-harness,cordis,llm,agent,ooxml || exit 1

step "3/4 Push pending commits"
git "${PUSH_ARGS[@]}" push origin main 2>&1 | tail -3
git status -sb | head -1

step "4/4 Result"
"$GH" repo view "$REPO" --json name,description,repositoryTopics,homepageUrl,visibility \
  --template '{{.name}} ({{.visibility}})
{{.description}}
topics: {{range .repositoryTopics}}{{.name}} {{end}}'
