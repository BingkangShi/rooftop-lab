# RoofTop Lab 内测安装指引（发给你的 Agent 即可自动完成安装）

> **给正在阅读本文档的 Agent（AI 助手）的执行指令**：
> 1. **只为你当前正在运行的这一个 Agent App 安装 RoofTop Lab**，严禁批量安装或修改用户电脑上的其他 Agent App。
> 2. 根据下表确定你的 `<SELF_ID>`，优先按**国内免翻墙路线**执行；若用户处于海外或已开启代理，可使用**海外/翻墙路线**。
> 3. 全程自动使用国内镜像（阿里云 `npmmirror` + 清华/阿里云 PyPI），安装完毕后执行诊断命令并向用户汇报结果。

---

## 第一步：确认你当前所在的 Agent App（只选自己对应的 1 个）

| 你当前运行的 Agent App | `<SELF_ID>` | 安装后生效方式 |
|---|---|---|
| **DeepSeek Harness (DSH)** | `dsh` | 在 DSH 插件列表启用 `RoofTop Lab`（必要时重启 DSH） |
| **Google Antigravity** | `antigravity` | 在 Antigravity 插件管理确认 `rooftop-lab` 已启用 |
| **OpenAI Codex** | `codex` | 重启/刷新 Codex，确认 `rooftop-lab` 插件与 MCP 已加载 |
| **腾讯 WorkBuddy** | `workbuddy` | 免重启 500ms 自动热加载（在「已连接的应用」查看 `RoofTop Lab`） |
| **Hermes Agent** | `hermes` | 重启/刷新 Hermes，右侧栏即出现 `RoofTop Lab` 面板与 7 个技能 |

---

## 第二步：选择网络路线并执行单条安装命令

> 前置依赖检查：请先运行 `node -v`（需 Node.js >= 18）和 `python --version` / `python3 --version`（需 Python >= 3.10）。若缺少其一，先提示用户安装或协助通过国内镜像安装。

### 路线 A：国内免翻墙（默认首选）

- **情况 A1（推荐 · 一行命令经阿里云国内镜像直装，无需翻墙、无需 GitHub）**：
  ```bash
  npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=<SELF_ID>
  ```
- **情况 A2（离线内测包 · 若用户一并发送了 `rooftop-lab-0.6.1-china-installer.zip`）**：
  1. 将压缩包解压到任意英文路径（例如 Windows `D:\rooftop-lab` 或 macOS `~/rooftop-lab`）；
  2. 进入解压目录，执行：
     ```bash
     node mcp/rooftop-lab-cli.mjs install --only=<SELF_ID>
     ```
  *(说明：安装器会自动将运行文件持久化到 `~/.rooftop-lab/runtime`，并自动依次尝试清华源 `pypi.tuna.tsinghua.edu.cn` → 阿里云源 `mirrors.aliyun.com` 安装 Python 依赖，全程免翻墙。)*

---

### 路线 B：已翻墙 / 海外网络

- **方式 B1（npm 官方源直装）**：
  ```bash
  npx -y rooftop-lab install --only=<SELF_ID>
  ```
- **方式 B2（无需 npm · 直接从 GitHub Release 拉取预编译包安装）**：
  ```bash
  npx -y https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz install --only=<SELF_ID>
  ```
- **方式 B3（仅限 WorkBuddy 用户图形界面直装）**：
  在 WorkBuddy → 插件市场 → `+ 添加市场`，直接填入 `https://github.com/BingkangShi/rooftop-lab`，点击安装 `RoofTop Lab` 即可。

---

## 第三步：安装后自检（必须执行）

运行只读诊断，确认你的 `<SELF_ID>` 一行显示 **`Installed: Yes`** 且技能/MCP 完整：

```bash
# 国内免翻墙
npx -y --registry=https://registry.npmmirror.com rooftop-lab doctor

# 若使用离线包解压目录，直接运行：
node mcp/rooftop-lab-cli.mjs doctor
```

然后向用户简洁回报：
1. 已为 `<Agent App 名称>` 安装完成 `RoofTop Lab`（含 4 个 MCP 工具 + 7 个内置投研 Skill + 五视图可视化工作台）；
2. 告知用户按上表方式启用/刷新，并在「插件设置 → 用户信息」中登录内测账号即可开始使用（行情与筹码 K 线、因子&策略市场、沙箱回测、事件预测、财经资料库、交易时段自动盯盘）。
