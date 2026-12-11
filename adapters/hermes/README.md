# RoofTop Lab Adapter for Hermes Agent

Provides native integration with Hermes Agent (CLI, Gateway, and Hermes Desktop App):

1. **Hermes Desktop UI Plugin (`desktop-plugins/rooftop-lab/plugin.js`)**:
   - Contributes a draggable right-hand `RoofTop Lab` workspace pane (`width: 560px`) with a 7-tab top toolbar (`总览`, `回测`, `事件预测`, `财经资料库`, `查找`, `运行中`, `插件设置`), live `:18765` health badge, and full-height interactive view, plus a statusbar indicator chip (`statusBar.right`).
2. **Hermes Native Skills (`skills/finance/`)**:
   - `rooftop-lab-tutorial`
   - `rooftop-skill-visualizer`
3. **Hermes Native MCP Server (`config.yaml` -> `mcp_servers.rooftop_lab`)**:
   - Registers `mcp_rooftop_lab_rooftop_quant_lab`, `mcp_rooftop_lab_rooftop_event_forecast`, `mcp_rooftop_lab_rooftop_finance_library`, and `mcp_rooftop_lab_rooftop_open_panel`.
