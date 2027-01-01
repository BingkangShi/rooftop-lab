#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo ""
echo "========================================================================"
echo "  RoofTop Lab v0.6.10 · 中国大陆免翻墙一键安装 (5 大 Agent 客户端)"
echo "  支持: DSH / Google Antigravity / OpenAI Codex / 腾讯 WorkBuddy / Hermes"
echo "========================================================================"
echo ""

if ! command -v node >/dev/null 2>&1; then
  echo "[错误] 未检测到 Node.js！请先安装 Node.js 20/22 LTS: https://nodejs.org/zh-cn/download"
  read -r -p "按回车键退出..." _ || true
  exit 1
fi

if [[ -f "$SCRIPT_DIR/mcp/rooftop-lab-cli.mjs" ]]; then
  echo "[信息] 使用本地安装包启动安装器..."
  node "$SCRIPT_DIR/mcp/rooftop-lab-cli.mjs" install "$@"
else
  echo "[信息] 使用国内 npmmirror 镜像启动安装器 (rooftop-lab)..."
  npx -y --registry=https://registry.npmmirror.com rooftop-lab install "$@"
fi

echo ""
echo "[完成] RoofTop Lab 已完成部署！"
read -r -p "按回车键关闭窗口..." _ || true
