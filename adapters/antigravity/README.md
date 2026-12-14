# RoofTop Lab Plugin for Antigravity

**RoofTop Lab** bundles quantitative factor & strategy mining/backtesting, causal event graph forecasting, financial evidence library search, heterogeneous Skill DAG visualization, and an interactive 5-view MCP App visual panel into one native Antigravity plugin (using the host Coding Agent's own configured LLM model).

## Included Components

- **MCP Server (`rooftop-lab`)**: Zero-dependency cross-platform Node.js supervisor (`mcp/rooftop-lab-mcp.mjs`) that automatically starts or reuses the local RoofTop Lab Python sidecar (`127.0.0.1:18765`).
- **4 Native Tools**:
  - `rooftop_quant_lab`
  - `rooftop_event_forecast`
  - `rooftop_finance_library`
  - `rooftop_open_panel` (renders `ui://rooftop-lab/panel.html` inline, in the side pane `+` menu, and in the global sidebar)
- **Bundled Heterogeneous Skills**:
  - `rooftop-lab-tutorial`: Chapter-routed interactive guide for RoofTop Lab.
  - `rooftop-skill-visualizer`: Automatic L0/L1/L2 SVG DAG visual structure generator for multi-file heterogeneous skills.
- **Always-On Rule (`rules/AGENTS.md`)**: Guides tool routing and heterogeneous Skill SVG visualization.
