window.__ModuleLoader__.load({
	id: "rooftop-lab",
	factory: (require) => {
		var module = { exports: {} };
		var exports = module.exports;
		Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
		let react = require("react");
		let react_jsx_runtime = require("react/jsx-runtime");
		// src/client/locales.ts
		/**
		* Bilingual (`[zh, en]`) UI dictionary and live sidecar status hook for the RoofTop Lab DSH Web Client.
		*/
		const TEXT = {
			panel: ["RoofTop Lab", "RoofTop Lab"],
			brandTitle: ["RoofTop Lab", "RoofTop Lab"],
			"view.overview": ["总览", "Overview"],
			"view.strategyrefs": ["因子&策略市场", "Factor & Strategy Market"],
			"view.strategy": ["回测", "Backtest"],
			"view.graphs": ["事件预测", "Event Forecast"],
			"view.reports": ["财经资料库", "Finance Library"],
			quickFindBtn: ["查找", "Find"],
			quickFindTitle: ["快速查找页面与功能 (Ctrl+K)", "Quick find views & features (Ctrl+K)"],
			mcpServerConnected: ["RoofTop MCP服务器：连接正常", "RoofTop MCP Server: Connected"],
			mcpServerDisconnected: ["RoofTop MCP服务器：连接异常", "RoofTop MCP Server: Disconnected"],
			mcpServerChecking: ["RoofTop MCP服务器：检测中…", "RoofTop MCP Server: Checking…"],
			userNotLoggedIn: ["未登录", "Not Signed In"],
			usernamePrefix: ["用户名：", "Username: "],
			userManageTitle: ["点击进入插件设置 · 用户信息", "Open Plugin Settings · User Info"],
			tierNotActivated: ["未开通会员", "No Membership"],
			tierManageTitle: ["点击进入插件设置 · 会员管理", "Open Plugin Settings · Membership Management"],
			pluginSettingsBtn: ["⚙️ 插件设置", "⚙️ Plugin Settings"],
			backToExtension: ["← 返回扩展视图", "← Back to Views"],
			openDshPluginManager: ["DSH 插件管理", "DSH Plugin Manager"],
			sidecarReady: ["运行中", "Ready"],
			sidecarStarting: ["启动中…", "Starting…"],
			sidecarOffline: ["未就绪", "Offline"],
			restartSidecar: ["重启 Sidecar", "Restart Sidecar"],
			restartingSidecar: ["正在重启…", "Restarting…"],
			runtimeCardTitle: ["RoofTop Lab Host 运行时配置", "RoofTop Lab Host Runtime Configuration"],
			runtimeCardHint: ["管理本地 Python 研究 Sidecar 进程端口、数据后端 (:8770) 连接与解释器路径；下方内嵌面板提供用户信息、盯盘通知、研究池同步、持仓、Skills 目录管理、轮询频率与红绿涨跌配色等完整插件设置。", "Manage local Python research sidecar port, Data Backend (:8770) URL, and Python interpreter path. All domain settings (User info, Watch notifications, Research Pool & DB sync, Portfolio, Skills storage, Polling, and Theme/Color convention) are embedded below."],
			fieldSidecarStatus: ["Sidecar 状态", "Sidecar Status"],
			fieldSidecarPort: ["Sidecar 端口 (默认 18765)", "Sidecar Port (default 18765)"],
			fieldDataBackendUrl: ["数据后端覆盖地址 (留空自动使用 EasyTier / 默认配置)", "Data Backend Override URL (empty = auto EasyTier / config)"],
			fieldPythonPath: ["Python 路径 (留空自动检测)", "Python Path (empty = auto-detect)"],
			fieldRepoRoot: ["仓库根目录 (留空自动定位)", "Repository Root (empty = auto-resolve)"],
			fieldAutoStart: ["随 DSH 自动启动 Python Sidecar", "Auto-start Python Sidecar with DSH"],
			placeholderAuto: ["自动检测", "Auto-detect"],
			saveConfig: ["保存运行时配置", "Save Runtime Config"],
			discardChanges: ["放弃修改", "Discard"],
			savedNotice: ["运行时配置已保存", "Runtime configuration saved"],
			saveRefused: ["配置保存被拒绝，请刷新后重试", "Configuration update refused; reload and retry"],
			readOnlyNotice: ["当前会话为只读配置模式（可在本地 DSH 桌面端修改主机参数）", "Host configuration is read-only in this browser view"],
			embeddedSettingsTitle: ["RoofTop Lab 业务与研究插件设置", "RoofTop Lab Research & Domain Settings"]
		};
		const pickLanguage = (index) => Object.fromEntries(Object.entries(TEXT).map(([key, pair]) => [key, pair[index]]));
		const zh = pickLanguage(0);
		const en = pickLanguage(1);
		const UI_LANG_STORAGE_KEY = "rooftop-ui-lang";
		const UI_LANG_SYNC_EVENT = "rooftop-lab:internal-lang-sync";
		const MEMBERSHIP_LABEL_EN = {
			"核心终端 (永久豁免)": "Core Terminal (Permanent)",
			"正式会员 (¥20/月)": "Member (¥20/mo)",
			"新用户2周免费体验": "2-Week Free Trial",
			"待立即付费 (¥20/月)": "Payment Required (¥20/mo)",
			"未开通会员": "No Membership"
		};
		const MEMBERSHIP_LABEL_ZH = {
			"Core Terminal (Permanent)": "核心终端 (永久豁免)",
			"Member (¥20/mo)": "正式会员 (¥20/月)",
			"2-Week Free Trial": "新用户2周免费体验",
			"Payment Required (¥20/mo)": "待立即付费 (¥20/月)",
			"No Membership": "未开通会员"
		};
		function normalizeUiLang(raw) {
			if (typeof raw !== "string") return null;
			const v = raw.trim().toLowerCase();
			if (v === "en" || v.startsWith("en-")) return "en";
			if (v === "zh" || v.startsWith("zh-")) return "zh";
			return null;
		}
		function readStoredUiLang() {
			try {
				return normalizeUiLang(window.localStorage.getItem(UI_LANG_STORAGE_KEY));
			} catch {
				return null;
			}
		}
		function writeStoredUiLang(next) {
			try {
				if (window.localStorage.getItem(UI_LANG_STORAGE_KEY) !== next) window.localStorage.setItem(UI_LANG_STORAGE_KEY, next);
			} catch {}
		}
		function emitInternalUiLang(next) {
			writeStoredUiLang(next);
			try {
				window.dispatchEvent(new CustomEvent(UI_LANG_SYNC_EVENT, { detail: next }));
			} catch {}
		}
		function translateMembershipLabel(rawLabel, lang) {
			const trimmed = String(rawLabel || "").trim();
			if (!trimmed) return "";
			if (lang === "en") return MEMBERSHIP_LABEL_EN[trimmed] ?? trimmed;
			if (lang === "zh") return MEMBERSHIP_LABEL_ZH[trimmed] ?? trimmed;
			return trimmed;
		}
		function useRoofTopUiLang(fallbackT) {
			const [uiLang, setUiLang] = (0, react.useState)(() => readStoredUiLang());
			(0, react.useEffect)(() => {
				let cancelled = false;
				const applyLang = (candidate) => {
					const norm = normalizeUiLang(candidate);
					if (!norm || cancelled) return;
					writeStoredUiLang(norm);
					setUiLang((prev) => prev === norm ? prev : norm);
				};
				fetch("/rooftop-lab/proxy/api/ui-preferences", { cache: "no-store" }).then(async (r) => r.ok ? await r.json().catch(() => null) : null).then((data) => {
					if (data && data.lang) applyLang(data.lang);
				}).catch(() => void 0);
				const onMessage = (event) => {
					const payload = event.data;
					if (payload && typeof payload === "object" && payload.type === "rooftop-lab:lang-changed") applyLang(payload.lang);
				};
				const onStorage = (event) => {
					if (event.key === UI_LANG_STORAGE_KEY) applyLang(event.newValue);
				};
				const onInternalSync = (event) => {
					applyLang(event.detail);
				};
				window.addEventListener("message", onMessage);
				window.addEventListener("storage", onStorage);
				window.addEventListener(UI_LANG_SYNC_EVENT, onInternalSync);
				return () => {
					cancelled = true;
					window.removeEventListener("message", onMessage);
					window.removeEventListener("storage", onStorage);
					window.removeEventListener(UI_LANG_SYNC_EVENT, onInternalSync);
				};
			}, []);
			const tr = (0, react.useCallback)((key) => {
				if (uiLang === "en") return en[key];
				if (uiLang === "zh") return zh[key];
				return fallbackT ? fallbackT(key) : zh[key];
			}, [fallbackT, uiLang]);
			return {
				uiLang: uiLang ?? "zh",
				rawUiLang: uiLang,
				tr
			};
		}
		function useSidecarStatus(pollMs = 5e3) {
			const [status, setStatus] = (0, react.useState)(null);
			const [restarting, setRestarting] = (0, react.useState)(false);
			const [error, setError] = (0, react.useState)(null);
			const refresh = (0, react.useCallback)(async () => {
				try {
					const response = await fetch("/rooftop-lab/status", { cache: "no-store" });
					if (!response.ok) throw new Error(`HTTP ${response.status}`);
					const data = await response.json();
					setStatus(data);
					setError(null);
				} catch (err) {
					setError(err instanceof Error ? err.message : String(err));
				}
			}, []);
			const triggerRestart = (0, react.useCallback)(async () => {
				if (restarting) return;
				setRestarting(true);
				try {
					const response = await fetch("/rooftop-lab/restart", {
						method: "POST",
						headers: { "content-type": "application/json" },
						body: "{}"
					});
					if (!response.ok) throw new Error(`HTTP ${response.status}`);
					const data = await response.json();
					setStatus(data);
					setError(null);
				} catch (err) {
					setError(err instanceof Error ? err.message : String(err));
				} finally {
					setRestarting(false);
				}
			}, [restarting]);
			(0, react.useEffect)(() => {
				refresh();
				const timer = setInterval(() => {
					refresh();
				}, pollMs);
				return () => clearInterval(timer);
			}, [pollMs, refresh]);
			return {
				status,
				restarting,
				error,
				refresh,
				triggerRestart
			};
		}
		const STARTUP_GRACE_MS = 12e3;
		const FAST_RETRY_POLL_MS = 1800;
		function useTopbarAccountAndBackendStatus(pollMs = 6e3) {
			const [snapshot, setSnapshot] = (0, react.useState)({
				backendConnected: null,
				backendDetail: "",
				isLoggedIn: false,
				usernameLabel: "",
				membershipTier: "NONE",
				membershipLabel: ""
			});
			const mountedAtRef = (0, react.useRef)(Date.now());
			const everResolvedBackendRef = (0, react.useRef)(false);
			const consecutiveBackendFailsRef = (0, react.useRef)(0);
			const refresh = (0, react.useCallback)(async () => {
				const [dbRes, authRes, profRes] = await Promise.allSettled([
					fetch("/rooftop-lab/proxy/api/data-backend/status", { cache: "no-store" }).then(async (r) => ({
						ok: r.ok,
						status: r.status,
						data: await r.json().catch(() => null)
					})),
					fetch("/rooftop-lab/proxy/api/auth/status", { cache: "no-store" }).then(async (r) => ({
						ok: r.ok,
						status: r.status,
						data: await r.json().catch(() => null)
					})),
					fetch("/rooftop-lab/proxy/api/account/profile", { cache: "no-store" }).then(async (r) => ({
						ok: r.ok,
						status: r.status,
						data: await r.json().catch(() => null)
					}))
				]);
				const dbFulfilled = dbRes.status === "fulfilled" ? dbRes.value : null;
				const dbPayload = dbFulfilled ? dbFulfilled.data : null;
				const dbBackend = dbPayload && typeof dbPayload.backend === "object" && dbPayload.backend !== null ? dbPayload.backend : null;
				const isConnected = Boolean(dbPayload && (dbPayload.status === "CONNECTED" || dbPayload.connected === true || dbPayload.reachable === true || dbBackend?.status === "ok"));
				if (isConnected) {
					everResolvedBackendRef.current = true;
					consecutiveBackendFailsRef.current = 0;
				} else {
					consecutiveBackendFailsRef.current += 1;
				}
				const proxyWarmingUp = !isConnected && (!dbFulfilled || dbFulfilled.status === 404 || dbFulfilled.status === 502 || dbFulfilled.status === 503 || dbFulfilled.status === 504 || dbPayload?.error === "SIDECAR_UNAVAILABLE");
				if (proxyWarmingUp) fetch("/rooftop-lab/status", { cache: "no-store" }).catch(() => void 0);
				const withinStartupGrace = !everResolvedBackendRef.current && Date.now() - mountedAtRef.current < STARTUP_GRACE_MS;
				const transientBlip = !isConnected && everResolvedBackendRef.current && consecutiveBackendFailsRef.current < 2;
				const backendConnected = isConnected ? true : transientBlip ? true : proxyWarmingUp && withinStartupGrace ? null : false;
				const backendDetail = typeof dbPayload?.base_url === "string" && dbPayload.base_url ? `${dbPayload.base_url}${isConnected ? " (CONNECTED)" : ""}` : typeof dbPayload?.error === "string" ? dbPayload.error : "";
				const authPayload = authRes.status === "fulfilled" && authRes.value.ok ? authRes.value.data : null;
				const profPayload = profRes.status === "fulfilled" && profRes.value.ok ? profRes.value.data : null;
				const serverLang = normalizeUiLang(authPayload?.ui_lang);
				if (serverLang && !readStoredUiLang()) emitInternalUiLang(serverLang);
				const rawUsername = typeof profPayload?.username === "string" && profPayload.username.trim() || typeof authPayload?.username === "string" && authPayload.username.trim() || "";
				const isLoggedIn = Boolean((authPayload?.registered === true || rawUsername) && rawUsername);
				const usernameLabel = isLoggedIn ? rawUsername : "";
				const blacklisted = Boolean(authPayload?.mac_blacklisted || profPayload?.mac_blacklisted);
				const rawTier = String((isLoggedIn ? profPayload?.membership_tier ?? authPayload?.membership_tier : blacklisted ? "UNPAID" : "NONE") || "NONE").trim().toUpperCase();
				const rawTierLabel = isLoggedIn ? String(profPayload?.membership_label ?? authPayload?.membership_label ?? "").trim() : blacklisted ? String(authPayload?.membership_label ?? "待立即付费 (¥20/月)").trim() : "";
				setSnapshot({
					backendConnected,
					backendDetail,
					isLoggedIn,
					usernameLabel,
					membershipTier: rawTier || "NONE",
					membershipLabel: rawTierLabel
				});
			}, []);
			(0, react.useEffect)(() => {
				refresh();
			}, [refresh]);
			(0, react.useEffect)(() => {
				const activeInterval = snapshot.backendConnected === true ? pollMs : Math.min(pollMs, FAST_RETRY_POLL_MS);
				const timer = setInterval(() => {
					refresh();
				}, activeInterval);
				return () => clearInterval(timer);
			}, [
				pollMs,
				refresh,
				snapshot.backendConnected
			]);
			return {
				snapshot,
				refresh
			};
		}
		// src/client/styles.css?raw
		var styles_default = "/* RoofTop Lab DSH Web Client styles using native DSH `--dsw-alias-*` tokens. */\r\n.rt-host {\r\n  box-sizing: border-box;\r\n  container-type: inline-size;\r\n  display: flex;\r\n  flex-direction: column;\r\n  width: 100%;\r\n  height: 100%;\r\n  min-height: 0;\r\n  overflow: hidden;\r\n  background: var(--dsw-alias-bg-layer-1, #0d121c);\r\n  color: var(--dsw-alias-label-primary, #e6eef8);\r\n}\r\n\r\n[data-platform='darwin'] .rt-host .rt-strip {\r\n  padding-left: calc(16px + var(--dsh-frame-left-clearance, 0px));\r\n}\r\n\r\n.rt-strip {\r\n  box-sizing: border-box;\r\n  min-height: 56px;\r\n  padding: 10px 16px;\r\n  display: flex;\r\n  align-items: center;\r\n  justify-content: space-between;\r\n  gap: 8px 10px;\r\n  border-bottom: 0.5px solid var(--dsw-alias-border-l3, #2d3b54);\r\n  background: var(--dsw-alias-bg-layer-2, #0f1726);\r\n  font-size: 13px;\r\n  line-height: 20px;\r\n  user-select: none;\r\n  overflow-x: auto;\r\n  overflow-y: hidden;\r\n  scrollbar-width: none;\r\n}\r\n\r\n.rt-strip::-webkit-scrollbar {\r\n  display: none;\r\n}\r\n\r\n.rt-strip-left,\r\n.rt-strip-right,\r\n.rt-strip-actions {\r\n  display: flex;\r\n  align-items: center;\r\n  gap: 8px;\r\n  flex-shrink: 0;\r\n}\r\n\r\n.rt-brand {\r\n  display: inline-flex;\r\n  align-items: center;\r\n  gap: 7px;\r\n  font-weight: 600;\r\n  font-size: 15.5px;\r\n  color: var(--dsw-alias-label-primary, #f8fafc);\r\n  padding-right: 4px;\r\n}\r\n\r\n.rt-divider {\r\n  width: 1px;\r\n  height: 20px;\r\n  background: var(--dsw-alias-border-l3, rgba(148, 163, 184, 0.25));\r\n}\r\n\r\n.rt-pills,\r\n.rt-nav-tabs {\r\n  display: inline-flex;\r\n  align-items: center;\r\n  gap: 6px;\r\n}\r\n\r\n.rt-pill {\r\n  appearance: none;\r\n  box-sizing: border-box;\r\n  display: inline-flex;\r\n  align-items: center;\r\n  justify-content: center;\r\n  border: 0;\r\n  border-radius: 9px;\r\n  height: 36px;\r\n  padding: 0 14px;\r\n  font: inherit;\r\n  font-size: 15.5px;\r\n  font-weight: 600;\r\n  line-height: 20px;\r\n  white-space: nowrap;\r\n  flex-shrink: 0;\r\n  color: var(--dsw-alias-label-secondary, #cbd5e1);\r\n  background: transparent;\r\n  cursor: pointer;\r\n  transition: background 120ms ease, color 120ms ease;\r\n}\r\n\r\n.rt-pill:hover {\r\n  background: var(--dsw-alias-interactive-bg-hover, rgba(148, 163, 184, 0.14));\r\n  color: var(--dsw-alias-label-primary, #f8fafc);\r\n}\r\n\r\n.rt-pill.is-active {\r\n  background: color-mix(in srgb, var(--dsw-alias-brand-primary, #38bdf8) 16%, transparent);\r\n  color: var(--dsw-alias-brand-primary, #38bdf8);\r\n  font-weight: 700;\r\n}\r\n\r\n.rt-status-badge {\r\n  display: inline-flex;\r\n  align-items: center;\r\n  gap: 5px;\r\n  padding: 2px 8px;\r\n  border-radius: 999px;\r\n  font-size: 11.5px;\r\n  font-variant-numeric: tabular-nums;\r\n  color: var(--dsw-alias-label-tertiary, #94a3b8);\r\n  background: var(--dsw-alias-interactive-bg-hover, rgba(148, 163, 184, 0.1));\r\n}\r\n\r\n.rt-dot {\r\n  width: 7px;\r\n  height: 7px;\r\n  border-radius: 50%;\r\n  background: #f59e0b;\r\n  flex-shrink: 0;\r\n}\r\n\r\n.rt-dot.is-ready {\r\n  background: #22c55e;\r\n}\r\n\r\n.rt-dot.is-offline {\r\n  background: #ef4444;\r\n}\r\n\r\n.rt-btn {\r\n  appearance: none;\r\n  box-sizing: border-box;\r\n  border: 0.5px solid var(--dsw-alias-border-l3, rgba(148, 163, 184, 0.28));\r\n  border-radius: 9px;\r\n  height: 36px;\r\n  padding: 0 13px;\r\n  font: inherit;\r\n  font-size: 13px;\r\n  line-height: 20px;\r\n  font-weight: 500;\r\n  color: var(--dsw-alias-label-primary, #e2e8f0);\r\n  background: transparent;\r\n  cursor: pointer;\r\n  display: inline-flex;\r\n  align-items: center;\r\n  gap: 6px;\r\n}\r\n\r\n.rt-btn-icon {\r\n  width: 36px;\r\n  padding: 0;\r\n  justify-content: center;\r\n}\r\n\r\n.rt-btn:hover:not(:disabled) {\r\n  background: var(--dsw-alias-interactive-bg-hover, rgba(148, 163, 184, 0.14));\r\n}\r\n\r\n.rt-btn:disabled {\r\n  opacity: 0.55;\r\n  cursor: not-allowed;\r\n}\r\n\r\n.rt-btn-primary {\r\n  border-color: transparent;\r\n  background: var(--dsw-alias-brand-primary, #0284c7);\r\n  color: #ffffff;\r\n}\r\n\r\n.rt-btn-primary:hover:not(:disabled) {\r\n  filter: brightness(1.08);\r\n  background: var(--dsw-alias-brand-primary, #0284c7);\r\n}\r\n\r\n.rt-btn-active {\r\n  border-color: var(--dsw-alias-brand-primary, #38bdf8);\r\n  color: var(--dsw-alias-brand-primary, #38bdf8);\r\n  background: color-mix(in srgb, var(--dsw-alias-brand-primary, #38bdf8) 12%, transparent);\r\n}\r\n\r\n.rt-find-btn {\r\n  gap: 6px;\r\n  padding: 0 13px;\r\n  white-space: nowrap;\r\n}\r\n\r\n.rt-find-icon {\r\n  flex-shrink: 0;\r\n  opacity: 0.86;\r\n}\r\n\r\n.rt-kbd {\r\n  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;\r\n  font-size: 10px;\r\n  line-height: 14px;\r\n  padding: 0 4px;\r\n  border-radius: 4px;\r\n  border: 0.5px solid var(--dsw-alias-border-l3, rgba(148, 163, 184, 0.3));\r\n  color: var(--dsw-alias-label-tertiary, #94a3b8);\r\n  background: var(--dsw-alias-bg-layer-1, rgba(15, 23, 42, 0.55));\r\n}\r\n\r\n.rt-status-badge {\r\n  white-space: nowrap;\r\n}\r\n\r\n.rt-mcp-status-tag,\r\n.rt-user-tag,\r\n.rt-tier-tag {\r\n  box-sizing: border-box;\r\n  display: inline-flex;\r\n  align-items: center;\r\n  gap: 6px;\r\n  height: 36px;\r\n  min-height: 36px;\r\n  padding: 0 13px;\r\n  border-radius: 9px;\r\n  font: inherit;\r\n  font-size: 12.5px;\r\n  font-weight: 500;\r\n  line-height: 20px;\r\n  white-space: nowrap;\r\n  border: 0.5px solid var(--dsw-alias-border-l3, rgba(148, 163, 184, 0.28));\r\n  background: var(--dsw-alias-interactive-bg-hover, rgba(148, 163, 184, 0.1));\r\n  color: var(--dsw-alias-label-secondary, #cbd5e1);\r\n}\r\n\r\n.rt-mcp-status-tag.is-connected {\r\n  border-color: rgba(34, 197, 94, 0.35);\r\n  background: rgba(34, 197, 94, 0.1);\r\n  color: var(--dsw-alias-label-primary, #e2e8f0);\r\n}\r\n\r\n.rt-mcp-status-tag.is-disconnected {\r\n  border-color: rgba(239, 68, 68, 0.38);\r\n  background: rgba(239, 68, 68, 0.12);\r\n  color: #fca5a5;\r\n}\r\n\r\n.rt-user-tag,\r\n.rt-tier-tag {\r\n  appearance: none;\r\n  cursor: pointer;\r\n  transition: background 120ms ease, border-color 120ms ease, color 120ms ease;\r\n}\r\n\r\n.rt-user-tag:hover,\r\n.rt-tier-tag:hover {\r\n  background: color-mix(in srgb, var(--dsw-alias-brand-primary, #38bdf8) 15%, transparent);\r\n  border-color: var(--dsw-alias-brand-primary, #38bdf8);\r\n  color: var(--dsw-alias-label-primary, #f8fafc);\r\n}\r\n\r\n.rt-user-tag.is-active,\r\n.rt-tier-tag.is-active {\r\n  background: color-mix(in srgb, var(--dsw-alias-brand-primary, #38bdf8) 18%, transparent);\r\n  border-color: var(--dsw-alias-brand-primary, #38bdf8);\r\n  color: var(--dsw-alias-brand-primary, #38bdf8);\r\n  font-weight: 600;\r\n}\r\n\r\n.rt-tier-tag[data-tier='PERMANENT'] {\r\n  border-color: rgba(245, 158, 11, 0.42);\r\n  background: rgba(245, 158, 11, 0.12);\r\n  color: #fbbf24;\r\n}\r\n\r\n.rt-tier-tag[data-tier='MEMBER'] {\r\n  border-color: rgba(56, 189, 248, 0.4);\r\n  background: rgba(56, 189, 248, 0.12);\r\n  color: var(--dsw-alias-brand-primary, #38bdf8);\r\n}\r\n\r\n.rt-tier-tag[data-tier='TRIAL'] {\r\n  border-color: rgba(34, 197, 94, 0.38);\r\n  background: rgba(34, 197, 94, 0.1);\r\n  color: #4ade80;\r\n}\r\n\r\n.rt-tier-tag[data-tier='UNPAID'] {\r\n  border-color: rgba(239, 68, 68, 0.42);\r\n  background: rgba(239, 68, 68, 0.12);\r\n  color: #f87171;\r\n}\r\n\r\n.rt-tag-icon {\r\n  flex-shrink: 0;\r\n  opacity: 0.88;\r\n}\r\n\r\n@container (max-width: 780px) {\r\n  .rt-kbd {\r\n    display: none;\r\n  }\r\n  .rt-brand > span {\r\n    display: none;\r\n  }\r\n  .rt-brand {\r\n    padding-right: 0;\r\n  }\r\n  .rt-pill {\r\n    padding: 0 11px;\r\n  }\r\n}\r\n\r\n@container (max-width: 560px) {\r\n  .rt-status-port {\r\n    display: none;\r\n  }\r\n  .rt-strip {\r\n    min-height: 52px;\r\n    padding: 8px 12px;\r\n    gap: 6px 8px;\r\n  }\r\n  .rt-strip-left,\r\n  .rt-strip-right,\r\n  .rt-strip-actions {\r\n    gap: 6px;\r\n  }\r\n  .rt-pill,\r\n  .rt-btn,\r\n  .rt-mcp-status-tag,\r\n  .rt-user-tag,\r\n  .rt-tier-tag {\r\n    height: 34px;\r\n    min-height: 34px;\r\n    padding: 0 10px;\r\n    font-size: 12px;\r\n  }\r\n  .rt-pill {\r\n    font-size: 14px;\r\n  }\r\n  .rt-btn-icon {\r\n    width: 34px;\r\n    padding: 0;\r\n  }\r\n}\r\n\r\n@media (max-width: 720px) {\r\n  .rt-kbd {\r\n    display: none;\r\n  }\r\n  .rt-strip {\r\n    min-height: 52px;\r\n    padding: 8px 12px;\r\n    gap: 6px 8px;\r\n  }\r\n  .rt-pill,\r\n  .rt-btn,\r\n  .rt-mcp-status-tag,\r\n  .rt-user-tag,\r\n  .rt-tier-tag {\r\n    height: 34px;\r\n    min-height: 34px;\r\n    padding: 0 10px;\r\n    font-size: 12px;\r\n  }\r\n  .rt-pill {\r\n    font-size: 14px;\r\n  }\r\n  .rt-btn-icon {\r\n    width: 34px;\r\n    padding: 0;\r\n  }\r\n}\r\n\r\n.rt-frame {\r\n  flex: 1 1 auto;\r\n  width: 100%;\r\n  height: 100%;\r\n  min-height: 0;\r\n  border: 0;\r\n  display: block;\r\n  background: #0d121c;\r\n}\r\n\r\n/* Plugin Manager (`plugins.row.config`) view */\r\n.rt-config-root {\r\n  box-sizing: border-box;\r\n  display: flex;\r\n  flex-direction: column;\r\n  gap: 18px;\r\n  color: var(--dsw-alias-label-primary, #e2e8f0);\r\n}\r\n\r\n.rt-card {\r\n  box-sizing: border-box;\r\n  padding: 16px 18px;\r\n  border-radius: 14px;\r\n  border: 0.5px solid var(--dsw-alias-border-l3, rgba(148, 163, 184, 0.24));\r\n  background: var(--dsw-alias-bg-layer-2, rgba(15, 23, 42, 0.55));\r\n  display: flex;\r\n  flex-direction: column;\r\n  gap: 12px;\r\n}\r\n\r\n.rt-card-head {\r\n  display: flex;\r\n  align-items: center;\r\n  justify-content: space-between;\r\n  gap: 12px;\r\n  flex-wrap: wrap;\r\n}\r\n\r\n.rt-card-title {\r\n  margin: 0;\r\n  font-size: 14px;\r\n  line-height: 20px;\r\n  font-weight: 600;\r\n}\r\n\r\n.rt-card-hint {\r\n  margin: 0;\r\n  font-size: 12.5px;\r\n  line-height: 19px;\r\n  color: var(--dsw-alias-label-tertiary, #94a3b8);\r\n}\r\n\r\n.rt-grid {\r\n  display: grid;\r\n  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));\r\n  gap: 12px 16px;\r\n}\r\n\r\n.rt-field {\r\n  display: flex;\r\n  flex-direction: column;\r\n  gap: 5px;\r\n  font-size: 12.5px;\r\n}\r\n\r\n.rt-field-label {\r\n  font-weight: 500;\r\n  color: var(--dsw-alias-label-secondary, #cbd5e1);\r\n}\r\n\r\n.rt-input {\r\n  box-sizing: border-box;\r\n  width: 100%;\r\n  padding: 6px 10px;\r\n  border-radius: 8px;\r\n  border: 0.5px solid var(--dsw-alias-border-l3, rgba(148, 163, 184, 0.3));\r\n  background: var(--dsw-alias-bg-layer-1, rgba(15, 23, 42, 0.7));\r\n  color: var(--dsw-alias-label-primary, #f8fafc);\r\n  font: inherit;\r\n  font-size: 12.5px;\r\n}\r\n\r\n.rt-input:disabled {\r\n  opacity: 0.68;\r\n}\r\n\r\n.rt-checkbox-row {\r\n  display: inline-flex;\r\n  align-items: center;\r\n  gap: 8px;\r\n  font-size: 12.5px;\r\n  cursor: pointer;\r\n}\r\n\r\n.rt-card-actions {\r\n  display: flex;\r\n  align-items: center;\r\n  justify-content: space-between;\r\n  gap: 10px;\r\n  flex-wrap: wrap;\r\n  padding-top: 4px;\r\n}\r\n\r\n.rt-notice {\r\n  font-size: 12px;\r\n  color: var(--dsw-alias-brand-primary, #38bdf8);\r\n}\r\n\r\n.rt-error {\r\n  font-size: 12px;\r\n  color: var(--dsw-alias-state-error-primary, #ef4444);\r\n}\r\n\r\n.rt-settings-embed {\r\n  border-radius: 14px;\r\n  border: 0.5px solid var(--dsw-alias-border-l3, #2d3b54);\r\n  overflow: hidden;\r\n  background: var(--dsw-alias-bg-layer-1, #0d121c);\r\n}\r\n\r\n.rt-settings-frame {\r\n  width: 100%;\r\n  min-height: 780px;\r\n  height: 82vh;\r\n  border: 0;\r\n  display: block;\r\n}\r\n";
		// src/client/panel.tsx
		/**
		* Full-height zero-chrome RoofTop Lab main workspace panel (`main` slot `rooftop-lab`).
		* Features a 56px quick-view & status strip (`总览`, `因子&策略市场`, `回测`, `事件预测`, `财经资料库`,
		* `查找`, `RoofTop MCP服务器：<连接状态>`, `<用户名>`, `<会员等级>`, and `⚙️ 插件设置` toggle)
		* above a full-bleed same-origin `/rooftop-lab/proxy/` iframe.
		*/
		const QUICK_VIEWS = [
			{
				id: "overview",
				labelKey: "view.overview"
			},
			{
				id: "strategyrefs",
				labelKey: "view.strategyrefs"
			},
			{
				id: "strategy",
				labelKey: "view.strategy"
			},
			{
				id: "graphs",
				labelKey: "view.graphs"
			},
			{
				id: "reports",
				labelKey: "view.reports"
			}
		];
		function normalizeQuickView(raw) {
			const text = typeof raw === "string" ? raw.trim().toLowerCase() : "";
			if (text === "strategyrefs" || text === "market" || text === "catalog" || text === "factor-strategy-market") return "strategyrefs";
			if (text === "strategy" || text === "backtest" || text === "models" || text === "factorskillbt") return "strategy";
			if (text === "graphs" || text === "events" || text === "event-forecast" || text === "forecast") return "graphs";
			if (text === "reports" || text === "library" || text === "finance-library") return "reports";
			return "overview";
		}
		function buildSettingsProxyUrl(subView, section = "") {
			const qs = new URLSearchParams({ mode: "plugin-settings" });
			qs.set("view", subView || "userinfo");
			if (section) qs.set("section", section);
			return `/rooftop-lab/proxy/?${qs.toString()}`;
		}
		function RoofTopPanel({ t: hostT, onOpenDshPluginSettings: _onOpenDshPluginSettings }) {
			const { uiLang, tr: t } = useRoofTopUiLang(hostT);
			const [activeView, setActiveView] = (0, react.useState)("overview");
			const [settingsMode, setSettingsMode] = (0, react.useState)(false);
			const [settingsSubView, setSettingsSubView] = (0, react.useState)("");
			const [settingsSection, setSettingsSection] = (0, react.useState)("");
			const [iframeSrc, setIframeSrc] = (0, react.useState)("/rooftop-lab/proxy/?view=overview");
			const iframeRef = (0, react.useRef)(null);
			const { snapshot, refresh: refreshTopbarStatus } = useTopbarAccountAndBackendStatus(6e3);
			const navigateExtensionView = (0, react.useCallback)((viewId) => {
				setActiveView(viewId);
				setSettingsMode(false);
				setSettingsSubView("");
				setSettingsSection("");
				const targetRoute = viewId === "strategy" ? "models" : viewId;
				try {
					const win = iframeRef.current?.contentWindow;
					if (win && typeof win.navigateWorkspace === "function") {
						win.navigateWorkspace(targetRoute);
						return;
					}
				} catch {}
				setIframeSrc(`/rooftop-lab/proxy/?view=${encodeURIComponent(targetRoute)}`);
			}, []);
			const openPluginSettingsView = (0, react.useCallback)((subView = "notifications", section = "") => {
				const targetView = subView || "notifications";
				const lowerTarget = targetView.trim().toLowerCase();
				if (lowerTarget === "strategyrefs" || lowerTarget === "market" || lowerTarget === "catalog" || lowerTarget === "factor-strategy-market") {
					navigateExtensionView("strategyrefs");
					return;
				}
				setSettingsMode(true);
				setSettingsSubView(targetView);
				setSettingsSection(section);
				const context = section ? { section } : {};
				try {
					const win = iframeRef.current?.contentWindow;
					if (win && typeof win.openPluginSettings === "function") {
						win.openPluginSettings(targetView, context);
						win.postMessage({
							type: "rooftop-lab:navigate-settings",
							view: targetView,
							section,
							context
						}, window.location.origin);
						return;
					}
				} catch {}
				setIframeSrc(buildSettingsProxyUrl(targetView, section));
			}, [navigateExtensionView]);
			const togglePluginSettings = (0, react.useCallback)(() => {
				if (settingsMode) navigateExtensionView(activeView);
				else openPluginSettingsView("userinfo", "profile");
			}, [
				activeView,
				navigateExtensionView,
				openPluginSettingsView,
				settingsMode
			]);
			const openQuickFind = (0, react.useCallback)(() => {
				const frame = iframeRef.current;
				const win = frame?.contentWindow;
				frame?.focus();
				try {
					if (win && typeof win.openWorkspaceQuickFind === "function") win.openWorkspaceQuickFind();
				} catch {}
				try {
					win?.postMessage({ type: "rooftop-lab:quick-open" }, window.location.origin);
				} catch {}
			}, []);
			(0, react.useEffect)(() => {
				const onKeyDown = (event) => {
					if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
						event.preventDefault();
						openQuickFind();
					}
				};
				window.addEventListener("keydown", onKeyDown);
				return () => window.removeEventListener("keydown", onKeyDown);
			}, [openQuickFind]);
			(0, react.useEffect)(() => {
				const onMessage = (event) => {
					if (event.origin !== window.location.origin) return;
					const payload = event.data;
					if (!payload || typeof payload !== "object") return;
					if (payload.type === "rooftop-lab:auth-changed") {
						refreshTopbarStatus();
						return;
					}
					if (payload.type === "rooftop-lab:open-settings") {
						const sub = typeof payload.view === "string" ? payload.view.trim() : "userinfo";
						const lowerSub = sub.toLowerCase();
						if (lowerSub === "strategyrefs" || lowerSub === "market" || lowerSub === "catalog" || lowerSub === "factor-strategy-market") {
							setActiveView("strategyrefs");
							setSettingsSubView("");
							setSettingsSection("");
							setSettingsMode(false);
							return;
						}
						const sec = typeof payload.section === "string" ? payload.section.trim() : typeof payload.context?.section === "string" ? payload.context.section.trim() : "";
						setSettingsSubView(sub);
						setSettingsSection(sec);
						setSettingsMode(true);
						return;
					}
					if (payload.type === "rooftop-lab:close-settings" || payload.type === "rooftop-lab:open-extension") {
						if (payload.view) setActiveView(normalizeQuickView(payload.view));
						setSettingsSubView("");
						setSettingsSection("");
						setSettingsMode(false);
						return;
					}
					if (payload.type === "rooftop-lab:view-changed") setActiveView(normalizeQuickView(payload.view ?? payload.route));
				};
				window.addEventListener("message", onMessage);
				return () => window.removeEventListener("message", onMessage);
			}, [refreshTopbarStatus]);
			const { backendConnected, backendDetail, isLoggedIn, usernameLabel, membershipTier, membershipLabel } = snapshot;
			const localizedMembershipLabel = translateMembershipLabel(membershipLabel, uiLang);
			const mcpText = backendConnected === true ? t("mcpServerConnected") : backendConnected === false ? t("mcpServerDisconnected") : t("mcpServerChecking");
			const userTooltip = isLoggedIn && usernameLabel ? `${t("usernamePrefix")}${usernameLabel}` : t("userManageTitle");
			return /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
				className: "rt-host",
				children: [
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("style", { children: styles_default }),
					/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("header", {
						className: "rt-strip",
						role: "toolbar",
						"aria-label": t("brandTitle"),
						children: [/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
							className: "rt-strip-left",
							children: [
								/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("span", {
									className: "rt-brand",
									children: [/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("svg", {
										width: 15,
										height: 15,
										viewBox: "0 0 24 24",
										fill: "none",
										stroke: "currentColor",
										strokeWidth: 2,
										strokeLinecap: "round",
										strokeLinejoin: "round",
										"aria-hidden": "true",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "M5 4v16M3 8h4v8H3zM12 6v14M10 10h4v6h-4zM18 9l3-3M18 9l3 7M18 9l-4 4" }), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("circle", {
											cx: 18,
											cy: 9,
											r: 2
										})]
									}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", { children: t("brandTitle") })]
								}),
								/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
									className: "rt-divider",
									"aria-hidden": "true"
								}),
								settingsMode ? /* @__PURE__ */ (0, react_jsx_runtime.jsx)("button", {
									type: "button",
									className: "rt-btn rt-btn-active",
									onClick: () => navigateExtensionView(activeView),
									children: t("backToExtension")
								}) : /* @__PURE__ */ (0, react_jsx_runtime.jsx)("nav", {
									className: "rt-pills rt-nav-tabs",
									"aria-label": t("brandTitle"),
									children: QUICK_VIEWS.map((item) => /* @__PURE__ */ (0, react_jsx_runtime.jsx)("button", {
										type: "button",
										className: `rt-pill${activeView === item.id ? " is-active" : ""}`,
										"aria-pressed": activeView === item.id,
										onClick: () => navigateExtensionView(item.id),
										children: t(item.labelKey)
									}, item.id))
								})
							]
						}), /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
							className: "rt-strip-right rt-strip-actions",
							children: [
								/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("button", {
									type: "button",
									className: "rt-btn rt-find-btn",
									title: t("quickFindTitle"),
									"aria-label": t("quickFindTitle"),
									onClick: openQuickFind,
									children: [
										/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("svg", {
											className: "rt-find-icon",
											width: 13,
											height: 13,
											viewBox: "0 0 24 24",
											fill: "none",
											stroke: "currentColor",
											strokeWidth: 2.1,
											strokeLinecap: "round",
											strokeLinejoin: "round",
											"aria-hidden": "true",
											children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("circle", {
												cx: 11,
												cy: 11,
												r: 7
											}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "m20 20-3.5-3.5" })]
										}),
										/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
											className: "rt-find-label",
											children: t("quickFindBtn")
										}),
										/* @__PURE__ */ (0, react_jsx_runtime.jsx)("kbd", {
											className: "rt-kbd",
											children: "Ctrl K"
										})
									]
								}),
								/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("span", {
									className: `rt-mcp-status-tag${backendConnected === true ? " is-connected" : backendConnected === false ? " is-disconnected" : ""}`,
									role: "status",
									title: backendDetail || mcpText,
									children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: `rt-dot${backendConnected === true ? " is-ready" : backendConnected === false ? " is-offline" : ""}`,
										"aria-hidden": "true"
									}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: "rt-mcp-status-text",
										children: mcpText
									})]
								}),
								/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("button", {
									type: "button",
									className: `rt-user-tag${settingsMode && settingsSubView === "userinfo" && settingsSection !== "membership" ? " is-active" : ""}`,
									title: userTooltip,
									"aria-label": userTooltip,
									onClick: () => openPluginSettingsView("userinfo", "profile"),
									children: [/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("svg", {
										className: "rt-tag-icon",
										width: 12,
										height: 12,
										viewBox: "0 0 24 24",
										fill: "none",
										stroke: "currentColor",
										strokeWidth: 2,
										strokeLinecap: "round",
										strokeLinejoin: "round",
										"aria-hidden": "true",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("circle", {
											cx: 12,
											cy: 8,
											r: 4
										}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "M4 20c0-4 3.6-7 8-7s8 3 8 7" })]
									}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: "rt-user-tag-text",
										children: isLoggedIn && usernameLabel ? usernameLabel : t("userNotLoggedIn")
									})]
								}),
								/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("button", {
									type: "button",
									className: `rt-tier-tag${settingsMode && settingsSubView === "userinfo" && settingsSection === "membership" ? " is-active" : ""}`,
									"data-tier": membershipTier,
									title: t("tierManageTitle"),
									onClick: () => openPluginSettingsView("userinfo", "membership"),
									children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("svg", {
										className: "rt-tag-icon",
										width: 12,
										height: 12,
										viewBox: "0 0 24 24",
										fill: "none",
										stroke: "currentColor",
										strokeWidth: 2,
										strokeLinecap: "round",
										strokeLinejoin: "round",
										"aria-hidden": "true",
										children: /* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "m3 8 4.5 4L12 5l4.5 7L21 8l-2 11H5L3 8z" })
									}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: "rt-tier-tag-text",
										children: localizedMembershipLabel || t("tierNotActivated")
									})]
								}),
								/* @__PURE__ */ (0, react_jsx_runtime.jsx)("button", {
									type: "button",
									className: `rt-btn${settingsMode ? " rt-btn-active" : ""}`,
									"aria-pressed": settingsMode,
									onClick: togglePluginSettings,
									children: t("pluginSettingsBtn")
								})
							]
						})]
					}),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("iframe", {
						ref: iframeRef,
						className: "rt-frame",
						src: iframeSrc,
						title: t("brandTitle")
					})
				]
			});
		}
		// src/client/settings.tsx
		/**
		* DSH Plugin Manager Config view (`plugins.row.config`, key `rooftop-lab#rooftop-lab`).
		* 1. Top card: Host runtime config (Sidecar status, port, Data Backend URL `:8770`, Python path,
		*    Repo Root, Restart Sidecar button, writable via DSH `ConfigForm` when `form` is provided).
		* 2. Main embedded area (`min-height: 780px`, full width): `/rooftop-lab/proxy/?mode=plugin-settings`
		*    exposing all RoofTop Lab research & domain settings (DSH Agent uses its own models natively).
		*/
		function readDraftFromValues(values, fallback) {
			const rawPort = values?.sidecarPort ?? fallback?.port ?? 18765;
			const rawBackend = values?.dataBackendUrl ?? "";
			const rawPython = values?.pythonPath ?? "";
			const rawRepo = values?.repoRoot ?? "";
			const rawAuto = values?.autoStartSidecar ?? fallback?.autoStart ?? true;
			return {
				sidecarPort: typeof rawPort === "number" || typeof rawPort === "string" ? String(rawPort) : "18765",
				dataBackendUrl: typeof rawBackend === "string" ? rawBackend.trim() : "",
				pythonPath: typeof rawPython === "string" ? rawPython : "",
				repoRoot: typeof rawRepo === "string" ? rawRepo : "",
				autoStartSidecar: typeof rawAuto === "boolean" ? rawAuto : true
			};
		}
		function RoofTopPluginConfig({ t, view, form }) {
			if (view !== "page") return null;
			return /* @__PURE__ */ (0, react_jsx_runtime.jsx)(RoofTopPluginConfigPage, {
				t,
				form
			});
		}
		function RoofTopPluginConfigPage({ t: hostT, form }) {
			const { tr: t } = useRoofTopUiLang(hostT);
			const { status, restarting, triggerRestart } = useSidecarStatus(4e3);
			const snapshot = form?.state;
			const editable = snapshot?.status === "ready" && snapshot.writable;
			const savedValues = editable ? snapshot.value : void 0;
			const [draft, setDraft] = (0, react.useState)(() => readDraftFromValues(savedValues, {
				port: status?.preferredPort ?? status?.sidecarPort,
				backend: status?.dataBackendUrl,
				repoRoot: status?.repoRoot,
				autoStart: status?.autoStartSidecar
			}));
			const [dirty, setDirty] = (0, react.useState)(false);
			const [saving, setSaving] = (0, react.useState)(false);
			const [notice, setNotice] = (0, react.useState)(null);
			const [saveError, setSaveError] = (0, react.useState)(null);
			const [iframeEpoch, setIframeEpoch] = (0, react.useState)(0);
			(0, react.useEffect)(() => {
				if (dirty) return;
				setDraft(readDraftFromValues(savedValues, {
					port: status?.preferredPort ?? status?.sidecarPort,
					backend: status?.dataBackendUrl,
					repoRoot: status?.repoRoot,
					autoStart: status?.autoStartSidecar
				}));
			}, [
				dirty,
				savedValues,
				snapshot?.revision,
				status?.autoStartSidecar,
				status?.dataBackendUrl,
				status?.preferredPort,
				status?.repoRoot,
				status?.sidecarPort
			]);
			const updateField = (key, value) => {
				setDraft((prev) => ({
					...prev,
					[key]: value
				}));
				setDirty(true);
				setNotice(null);
				setSaveError(null);
			};
			const onDiscard = () => {
				setDirty(false);
				setNotice(null);
				setSaveError(null);
				setDraft(readDraftFromValues(savedValues, {
					port: status?.preferredPort ?? status?.sidecarPort,
					backend: status?.dataBackendUrl,
					repoRoot: status?.repoRoot,
					autoStart: status?.autoStartSidecar
				}));
			};
			const onSubmit = async (event) => {
				event.preventDefault();
				if (!form || !editable || snapshot.status !== "ready") return;
				setSaving(true);
				setNotice(null);
				setSaveError(null);
				try {
					const portNum = Number(draft.sidecarPort.trim() || "18765");
					if (!Number.isInteger(portNum) || portNum < 1024 || portNum > 65535) throw new Error("Port must be an integer between 1024 and 65535");
					const ops = [
						{
							op: "set",
							path: ["sidecarPort"],
							value: portNum
						},
						draft.dataBackendUrl.trim() ? {
							op: "set",
							path: ["dataBackendUrl"],
							value: draft.dataBackendUrl.trim()
						} : {
							op: "set",
							path: ["dataBackendUrl"],
							value: ""
						},
						{
							op: "set",
							path: ["autoStartSidecar"],
							value: draft.autoStartSidecar
						},
						draft.pythonPath.trim() ? {
							op: "set",
							path: ["pythonPath"],
							value: draft.pythonPath.trim()
						} : {
							op: "unset",
							path: ["pythonPath"]
						},
						draft.repoRoot.trim() ? {
							op: "set",
							path: ["repoRoot"],
							value: draft.repoRoot.trim()
						} : {
							op: "unset",
							path: ["repoRoot"]
						}
					];
					if (!await form.mutate(ops, snapshot.revision)) throw new Error(t("saveRefused"));
					setDirty(false);
					setNotice(t("savedNotice"));
				} catch (err) {
					setSaveError(err instanceof Error ? err.message : String(err));
				} finally {
					setSaving(false);
				}
			};
			const ready = status?.sidecarReady === true;
			return /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
				className: "rt-config-root",
				children: [
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("style", { children: styles_default }),
					/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("form", {
						className: "rt-card",
						onSubmit: (e) => {
							onSubmit(e);
						},
						children: [
							/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
								className: "rt-card-head",
								children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("h3", {
									className: "rt-card-title",
									children: t("runtimeCardTitle")
								}), /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
									style: {
										display: "flex",
										alignItems: "center",
										gap: 8
									},
									children: [/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("span", {
										className: "rt-status-badge",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
											className: `rt-dot${ready ? " is-ready" : status === null ? "" : " is-offline"}`,
											"aria-hidden": "true"
										}), /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("span", { children: [
											t("fieldSidecarStatus"),
											": ",
											ready ? `${t("sidecarReady")} (${status?.sidecarUrl})` : t("sidecarOffline"),
											status?.platform ? ` · ${status.platform}` : ""
										] })]
									}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("button", {
										type: "button",
										className: "rt-btn",
										disabled: restarting,
										onClick: () => {
											triggerRestart().then(() => setIframeEpoch((n) => n + 1));
										},
										children: restarting ? t("restartingSidecar") : t("restartSidecar")
									})]
								})]
							}),
							/* @__PURE__ */ (0, react_jsx_runtime.jsx)("p", {
								className: "rt-card-hint",
								children: t("runtimeCardHint")
							}),
							/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
								className: "rt-grid",
								children: [
									/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("label", {
										className: "rt-field",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
											className: "rt-field-label",
											children: t("fieldSidecarPort")
										}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("input", {
											className: "rt-input",
											type: "number",
											min: 1024,
											max: 65535,
											step: 1,
											value: draft.sidecarPort,
											disabled: !editable || saving,
											onChange: (e) => updateField("sidecarPort", e.target.value)
										})]
									}),
									/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("label", {
										className: "rt-field",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
											className: "rt-field-label",
											children: t("fieldDataBackendUrl")
										}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("input", {
											className: "rt-input",
											type: "text",
											placeholder: status?.dataBackendUrl || t("placeholderAuto"),
											value: draft.dataBackendUrl,
											disabled: !editable || saving,
											onChange: (e) => updateField("dataBackendUrl", e.target.value)
										})]
									}),
									/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("label", {
										className: "rt-field",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
											className: "rt-field-label",
											children: t("fieldPythonPath")
										}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("input", {
											className: "rt-input",
											type: "text",
											placeholder: status?.pythonCommand || t("placeholderAuto"),
											value: draft.pythonPath,
											disabled: !editable || saving,
											onChange: (e) => updateField("pythonPath", e.target.value)
										})]
									}),
									/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("label", {
										className: "rt-field",
										children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
											className: "rt-field-label",
											children: t("fieldRepoRoot")
										}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("input", {
											className: "rt-input",
											type: "text",
											placeholder: status?.repoRoot || t("placeholderAuto"),
											value: draft.repoRoot,
											disabled: !editable || saving,
											onChange: (e) => updateField("repoRoot", e.target.value)
										})]
									})
								]
							}),
							/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("label", {
								className: "rt-checkbox-row",
								children: [/* @__PURE__ */ (0, react_jsx_runtime.jsx)("input", {
									type: "checkbox",
									checked: draft.autoStartSidecar,
									disabled: !editable || saving,
									onChange: (e) => updateField("autoStartSidecar", e.target.checked)
								}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", { children: t("fieldAutoStart") })]
							}),
							status?.lastError && /* @__PURE__ */ (0, react_jsx_runtime.jsx)("div", {
								className: "rt-error",
								children: status.lastError
							}),
							/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
								className: "rt-card-actions",
								children: [/* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", { children: [
									!editable && /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: "rt-card-hint",
										children: t("readOnlyNotice")
									}),
									notice && /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: "rt-notice",
										children: notice
									}),
									saveError && /* @__PURE__ */ (0, react_jsx_runtime.jsx)("span", {
										className: "rt-error",
										children: saveError
									})
								] }), editable && /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("div", {
									style: {
										display: "flex",
										gap: 8
									},
									children: [dirty && /* @__PURE__ */ (0, react_jsx_runtime.jsx)("button", {
										type: "button",
										className: "rt-btn",
										disabled: saving,
										onClick: onDiscard,
										children: t("discardChanges")
									}), /* @__PURE__ */ (0, react_jsx_runtime.jsx)("button", {
										type: "submit",
										className: "rt-btn rt-btn-primary",
										disabled: !dirty || saving,
										children: t("saveConfig")
									})]
								})]
							})
						]
					}),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("div", {
						className: "rt-settings-embed",
						"aria-label": t("embeddedSettingsTitle"),
						children: /* @__PURE__ */ (0, react_jsx_runtime.jsx)("iframe", {
							className: "rt-settings-frame",
							title: t("embeddedSettingsTitle"),
							src: "/rooftop-lab/proxy/?mode=plugin-settings"
						}, iframeEpoch)
					})
				]
			});
		}
		// src/client/index.tsx
		const NS = "rooftopLab";
		const PANEL_ID = "rooftop-lab";
		const ENTRY = "rooftop-lab";
		function RoofTopLabIcon({ size }) {
			return /* @__PURE__ */ (0, react_jsx_runtime.jsxs)("svg", {
				width: size,
				height: size,
				viewBox: "0 0 24 24",
				fill: "none",
				stroke: "currentColor",
				strokeWidth: 1.8,
				strokeLinecap: "round",
				strokeLinejoin: "round",
				"aria-hidden": "true",
				children: [
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "M5 4v15M3.2 7.5h3.6v7H3.2z" }),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "M11 6v14M9.2 9.5h3.6v6.5H9.2z" }),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("path", { d: "M16.5 9.5L20.5 6M16.5 9.5L20.2 15.5M16.5 9.5L12.8 13" }),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("circle", {
						cx: 16.5,
						cy: 9.5,
						r: 1.8
					}),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("circle", {
						cx: 20.5,
						cy: 6,
						r: 1.4
					}),
					/* @__PURE__ */ (0, react_jsx_runtime.jsx)("circle", {
						cx: 20.2,
						cy: 15.5,
						r: 1.5
					})
				]
			});
		}
		const inject = ["slots", "locale"];
		function apply(ctx) {
			ctx.effect(() => ctx.locale.register(NS, {
				zh,
				en
			}), "rooftop-lab: dictionaries");
			const t = ctx.locale.bind(NS);
			const openDshPluginSettings = () => {
				ctx.get("pluginNavigation")?.openBundle?.(ENTRY);
			};
			ctx.slots.inject("main", () => ctx.slots.register({
				name: "main",
				key: PANEL_ID,
				locale: NS,
				inject: () => ({})
			}, (props) => /* @__PURE__ */ (0, react_jsx_runtime.jsx)(RoofTopPanel, {
				t: props.t,
				onOpenDshPluginSettings: openDshPluginSettings
			})));
			ctx.slots.inject("sidebar.panellist", () => ctx.slots.register({
				name: "sidebar.panellist",
				id: PANEL_ID,
				order: 15,
				label: () => t("panel"),
				locale: NS
			}, RoofTopLabIcon));
			ctx.slots.inject("plugins.row.config", () => ctx.slots.register({
				name: "plugins.row.config",
				key: `${ENTRY}#${ENTRY}`,
				locale: NS
			}, (props) => /* @__PURE__ */ (0, react_jsx_runtime.jsx)(RoofTopPluginConfig, {
				t: props.t,
				view: props.view,
				form: props.form
			})));
		}
		exports.apply = apply;
		exports.inject = inject;
		return module.exports;
	}
});
