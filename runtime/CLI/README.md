# RoofTop Lab CLI 说明

`rooftop-lab` CLI 作为跨平台（Windows + macOS）命令行客户端，支持连接本地 RoofTop Lab Sidecar（默认读取 `ROOFTOP_LAB_URL` 或自动探测 `http://127.0.0.1:18765` / `8765`），并对 `tutorial`、`skill-graph`、`skills` 等子命令提供零延迟离线直调能力。

## 跨平台启动器

- **macOS / Linux**：`./CLI/rooftop-lab --json ...`
- **Windows PowerShell**：`.\CLI\rooftop-lab.ps1 --json ...`
- **Windows CMD**：`CLI\rooftop-lab.cmd --json ...`
- **Python 模块直调**：`python -m app.cli --json ...`

## 常用示例

```bash
./CLI/rooftop-lab --json tutorial list
./CLI/rooftop-lab --json tutorial show 01
./CLI/rooftop-lab --json skill-graph inspect rooftop-official-strategy-skill-1-original
./CLI/rooftop-lab --json quant backtest_methods
./CLI/rooftop-lab --json event-forecast cases_list
./CLI/rooftop-lab --json finance-library search --query "半导体"
```
