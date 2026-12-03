#!/usr/bin/env bash
# 一次性发布脚本：仓库元数据 + Topics + 推送 + npm 打包校验
# 用法（在 Git Bash 里，仓库根目录下执行）：
#   GH_TOKEN=ghp_xxxxxxxx bash publish.sh
# 令牌只需要 repo 权限；脚本不会把它写到磁盘，也不会打日志。
set -u
cd "$(dirname "$0")" || exit 1

REPO="hyx114514/req2deck"
API="https://api.github.com/repos/$REPO"
PROXY="http://127.0.0.1:7897"
TOKEN="${GH_TOKEN:-${GITHUB_TOKEN:-}}"

step() { printf '\n== %s ==\n' "$1"; }

if [ -z "$TOKEN" ]; then
  echo "缺少 GH_TOKEN。生成： https://github.com/settings/tokens  (勾 repo)"
  exit 2
fi

step "1/4 仓库描述与主页"
curl -s -m 30 -X PATCH "$API" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -d '{"description":"Requirement -> HTML preview -> standards-compliant PPTX deck, from one shared display list. Ships as a DeepSeek Harness bundle, a CLI, and a Python library.","homepage":"https://github.com/hyx114514/req2deck"}' \
  | python -c "import json,sys;d=json.load(sys.stdin);print('description:',d.get('description') or d.get('message'))"

step "2/4 Topics"
curl -s -m 30 -X PUT "$API/topics" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -d '{"names":["pptx","powerpoint","slides","presentation","html","python","deepseek","deepseek-harness","cordis","llm","agent","ooxml"]}' \
  | python -c "import json,sys;d=json.load(sys.stdin);print('topics:',d.get('names') or d.get('message'))"

step "3/4 推送提交"
git -c http.https://github.com.proxy="$PROXY" push origin main 2>&1 | tail -3

step "4/4 npm 打包校验"
cd dsh-plugin && npm pack --dry-run 2>&1 | grep -E "total files|package size"
