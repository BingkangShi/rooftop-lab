@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title RoofTop Lab v0.6.10 - 一键免翻墙跨端安装器
echo.
echo ========================================================================
echo   RoofTop Lab v0.6.10 · 中国大陆免翻墙一键安装 (5 大 Agent 客户端)
echo   支持: DSH / Google Antigravity / OpenAI Codex / 腾讯 WorkBuddy / Hermes
echo ========================================================================
echo.
where node >nul 2>nul
if errorlevel 1 (
  echo [错误] 未检测到 Node.js！请先安装 Node.js 20/22 LTS: https://nodejs.org/zh-cn/download
  pause
  exit /b 1
)
set "SCRIPT_DIR=%~dp0"
if exist "%SCRIPT_DIR%mcp\rooftop-lab-cli.mjs" (
  echo [信息] 使用本地离线包启动安装器...
  node "%SCRIPT_DIR%mcp\rooftop-lab-cli.mjs" install %*
) else (
  echo [信息] 使用国内 npmmirror 镜像启动安装器 (rooftop-lab)...
  npx -y --registry=https://registry.npmmirror.com rooftop-lab install %*
)
set EXIT_CODE=%errorlevel%
echo.
if not %EXIT_CODE%==0 (
  echo [警告] 安装过程返回非零状态码 (%EXIT_CODE%)，请查看上方日志。
) else (
  echo [完成] RoofTop Lab 已完成部署！您可以关闭此窗口并打开您的 Agent 客户端。
)
pause
exit /b %EXIT_CODE%
