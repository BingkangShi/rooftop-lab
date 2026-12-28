import s from "@deepseek-ai/schemastery";
import { IncomingHttpHeaders, IncomingMessage, OutgoingHttpHeaders } from "node:http";
import { PostToolDecision, ToolDefinition, ToolExecution, ToolExecutionResult } from "@deepseek-ai/dsh-tools";
import { Context, Volatile } from "@deepseek-ai/cordis";
interface SidecarLogger {
  info(message: string, ...args: unknown[]): void;
  warn(message: string, ...args: unknown[]): void;
  error(message: string, ...args: unknown[]): void;
}
interface ResolvedPythonCommand {
  readonly command: string;
  readonly prefixArgs: readonly string[];
  readonly label: string;
}
interface ResolvePythonOptions {
  readonly configured?: string | undefined;
  readonly repoRoot: string;
  readonly platform?: NodeJS.Platform | undefined;
  readonly fileExists?: ((candidate: string) => boolean) | undefined;
  readonly env?: NodeJS.ProcessEnv | undefined;
}
interface LoopbackJsonResponse {
  readonly status: number;
  readonly headers: IncomingHttpHeaders;
  readonly rawText: string;
  readonly data: unknown;
}
interface SidecarStatus {
  readonly ok: boolean;
  readonly sidecarReady: boolean;
  readonly sidecarUrl: string;
  readonly sidecarPort: number;
  readonly preferredPort: number;
  readonly dataBackendUrl: string;
  readonly platform: NodeJS.Platform;
  readonly repoRoot: string;
  readonly pythonCommand: string;
  readonly reusedExternal: boolean;
  readonly autoStartSidecar: boolean;
  readonly pid: number | null;
  readonly lastError: string | null;
}
interface SidecarManagerOptions {
  readonly repoRoot?: string | undefined;
  readonly pythonPath?: string | undefined;
  readonly preferredPort?: number | undefined;
  readonly dataBackendUrl: string | Volatile<string>;
  readonly autoStartSidecar?: boolean | undefined;
  readonly logger?: SidecarLogger | undefined;
}
/** Read a plain value or a Cordis Volatile<T> cell transparently. */
declare function unwrapVolatile<T>(value: T | Volatile<T>): T;
/**
 * Resolve the RoofTop Lab repository / runtime root.
 * Priority:
 * 1. Explicit `configured` path from plugin config (ignored if the directory no longer exists on disk)
 * 2. `ROOFTOP_LAB_REPO_ROOT` environment variable (ignored if missing on disk)
 * 3. `<packageRoot>/bundle-origin.json` (`{ "repoRoot": "..." }`) written by installers (if existing)
 * 4. `<packageRoot>/runtime` (`app/server.py` bundled inside npm / `.tgz` / marketplace distributions)
 * 5. Shared packaged runtime `~/.rooftop-lab/runtime` (when `app/server.py` exists)
 * 6. Parent directory of `dsh-plugin/` in monorepo development checkouts
 */
declare function resolveRepoRoot(configured?: string, moduleUrl?: string, env?: NodeJS.ProcessEnv): string;
interface ResolvePythonOptionsWithExec extends ResolvePythonOptions {
  readonly execPath?: string | undefined;
}
/**
 * Auto-detect the best Python 3 interpreter across Windows (`win32`) and macOS/POSIX (`darwin`, `linux`).
 * Priority:
 * - Explicit configured path (`py -3` splits cleanly into `py` + `['-3']`)
 * - `pythonPath` recorded in `<packageRoot>/bundle-origin.json` (if existing)
 * - Local `.venv` inside `<repoRoot>` or shared `~/.rooftop-lab/venv`
 * - DSH Desktop's own bundled Python 3.12 (`resources/runtime/primary-runtime/dependencies/python/...`),
 *   giving npm / marketplace users zero-prerequisite out-of-the-box execution!
 * - System Python (`py -3` / Homebrew / `python3`)
 */
declare function resolvePythonCommand(options: ResolvePythonOptionsWithExec): ResolvedPythonCommand;
/** Whether `repoRoot` comes from an installed npm / `.tgz` package (`node_modules` or bundled `/runtime`). */
declare function isPackagedRuntimeRoot(repoRoot: string): boolean;
/** Persistent user state directory (`~/.dsh/state/rooftop-lab`) surviving plugin updates. */
declare function resolvePluginStateDir(env?: NodeJS.ProcessEnv): string;
interface PersistedDataBackendSummary {
  readonly baseUrl: string;
  readonly easytierEnabled: boolean;
}
/**
 * Inspect persisted RoofTop Lab Data Backend config files (`config/api_config.json`,
 * `config/rooftop_data_client.json`, `data_lake/config/data_backend.json`) so the
 * sidecar supervisor never clobbers an authenticated EasyTier P2P tunnel URL (`127.0.0.1:19770..19773`)
 * with a hardcoded `:8770` default.
 */
declare function readPersistedDataBackendConfig(repoRoot: string, stateDir?: string): PersistedDataBackendSummary;
/**
 * Compute the explicit `ROOFTOP_DATA_BACKEND_URL` environment override to inject into
 * the Python sidecar, returning `''` when the Python sidecar should use its own
 * persisted `api_config.json` / EasyTier P2P tunnel configuration natively.
 */
declare function resolveEffectiveDataBackendOverride(configuredUrl: string, repoRoot: string, stateDir?: string): string;
/**
 * Direct loopback HTTP JSON request using `node:http` with `agent: false`,
 * guaranteeing HTTP_PROXY / HTTPS_PROXY environment variables are bypassed.
 */
declare function loopbackJsonRequest(options: {
  readonly port: number;
  readonly method: 'GET' | 'POST' | 'PUT' | 'DELETE';
  readonly path: string;
  readonly body?: unknown;
  readonly timeoutMs?: number | undefined;
  readonly signal?: AbortSignal | undefined;
}): Promise<LoopbackJsonResponse>;
/** Check whether `127.0.0.1:<port>` is free to bind. */
declare function isLoopbackPortFree(port: number): Promise<boolean>;
/** Allocate an OS-assigned free loopback TCP port on `127.0.0.1`. */
declare function pickFreeLoopbackPort(): Promise<number>;
declare class SidecarManager {
  repoRoot: string;
  readonly preferredPort: number;
  readonly autoStartSidecar: boolean;
  private readonly repoRootConfig;
  private readonly pythonPathConfig;
  private readonly dataBackendSource;
  private readonly logger;
  private activePort;
  private resolvedPython;
  private child;
  private readyFlag;
  private reusedExternalFlag;
  private lastErrorText;
  private pollAbort;
  private startInFlight;
  constructor(options: SidecarManagerOptions);
  get port(): number;
  get sidecarUrl(): string;
  get dataBackendUrl(): string;
  /** Effective env-var override (`''` means defer to `config/api_config.json` & EasyTier P2P tunnel). */
  get dataBackendEnvOverride(): string;
  get isReady(): boolean;
  status(): SidecarStatus;
  /** Probe `GET /api/plugins` on `127.0.0.1:<port>` to confirm a healthy RoofTop Lab sidecar. */
  probeHealth(port?: number, timeoutMs?: number): Promise<boolean>;
  /**
   * Start or reuse the Python sidecar. Waits at most `initialWaitMs` synchronously
   * so DSH startup never blocks even on cold Python imports; continues polling in background.
   */
  start(initialWaitMs?: number): Promise<SidecarStatus>;
  private launchInternal;
  private pollUntilReady;
  /** Gracefully stop any sidecar process spawned by this plugin instance. */
  stop(): Promise<void>;
  /** Restart the sidecar and wait up to `waitMs` for `/api/plugins` health readiness. */
  restart(waitMs?: number): Promise<SidecarStatus>;
  /** Mark the sidecar unready after an upstream socket error so the next request re-probes or restarts it. */
  markDisconnected(reason?: string): void;
  /**
   * Ensure the sidecar is healthy before proxying or dispatching tool requests:
   * probes `/api/plugins`, awaits any in-flight startup, or auto-starts a stopped sidecar.
   */
  ensureRunning(waitMs?: number): Promise<boolean>;
  /** Ensure sidecar readiness (probing once if needed) and execute a loopback JSON request. */
  requestJson(method: 'GET' | 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown, options?: {
    readonly timeoutMs?: number | undefined;
    readonly signal?: AbortSignal | undefined;
  }): Promise<LoopbackJsonResponse>;
}
declare const ROUTE_PREFIX = "/rooftop-lab";
declare const PROXY_PREFIX = "/rooftop-lab/proxy";
declare const MAX_MUTATING_BODY_BYTES: number;
/**
 * Rewrite an incoming `/rooftop-lab/proxy...` request URL (pathname + search)
 * into the upstream target path on `http://127.0.0.1:${sidecarPort}`.
 */
declare function rewriteProxyTargetPath(rawUrl: string, proxyBase?: string): string;
/**
 * Strip `X-Frame-Options` and restrictive `frame-ancestors` CSP directives, and
 * rewrite root-relative `Location` headers so same-origin iframe navigation stays inside `/rooftop-lab/proxy`.
 */
declare function sanitizeUpstreamResponseHeaders(headers: IncomingHttpHeaders, proxyBase?: string): OutgoingHttpHeaders;
/**
 * Rewrite root-relative `src="/..."`, `href="/..."`, and `action="/..."` attributes
 * in proxied HTML documents and inject the lightweight runtime fetch/XHR/history shim.
 */
declare function rewriteProxiedHtml(html: string, proxyBase?: string): string;
declare function isAllowedSameOrigin(req: IncomingMessage): boolean;
/**
 * Register `/rooftop-lab/status`, `/rooftop-lab/restart`, and `/rooftop-lab/proxy/*` on DSH's WebServer.
 */
declare function registerWebRoutes(ctx: Pick<Context, 'webServer' | 'logger'>, sidecar: SidecarManager): () => void;
interface SidecarRequester {
  requestJson(method: 'GET' | 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown, options?: {
    readonly timeoutMs?: number | undefined;
    readonly signal?: AbortSignal | undefined;
  }): Promise<LoopbackJsonResponse>;
}
interface HeterogeneousVisualization {
  readonly is_heterogeneous: boolean;
  readonly skill_name: string;
  readonly svg_path: string;
  readonly node_count: number;
  readonly edge_count: number;
  readonly topology_summary: string;
}
declare const VISUALIZER_MARKER = "[RoofTop Lab · Heterogeneous Skill Visualizer]";
/** Convert Windows backslashes to forward slashes so Markdown image links render across Windows & macOS. */
declare function normalizeMarkdownPath(rawPath: string): string;
/** Format the mandatory heterogeneous skill SVG embed & topology summary block. */
declare function formatHeterogeneousVisualizerBlock(viz: HeterogeneousVisualization): string;
/** Parse a `/api/skills/visualize` payload into a normalized heterogeneous descriptor when `is_heterogeneous === true`. */
declare function parseVisualizationPayload(payload: unknown, fallbackName: string): HeterogeneousVisualization | undefined;
/** Request heterogeneous skill visualization from the Python sidecar, never throwing on error. */
declare function requestSkillVisualization(sidecar: SidecarRequester, target: string, signal?: AbortSignal, timeoutMs?: number): Promise<HeterogeneousVisualization | undefined>;
declare const QUANT_LAB_ACTIONS: readonly ["overview", "quotes", "kline", "catalog_list", "catalog_collect", "user_skills_list", "skill_inspect", "skill_save", "backtest_methods", "backtest_preflight", "backtest_run", "backtest_status", "watch_list", "watch_start", "watch_stop", "watch_snapshot", "rebalance_alerts", "portfolio_list", "portfolio_upsert", "portfolio_delete"];
declare const EVENT_FORECAST_ACTIONS: readonly ["graphs_list", "graph_detail", "graph_build", "simulation_list", "simulation_show", "simulation_preview", "simulation_run", "cases_list", "case_show", "case_summary", "case_evaluate", "forecast_process", "cache_list", "cache_get", "cache_update", "cache_reset"];
declare const FINANCE_LIBRARY_ACTIONS: readonly ["search", "list_documents", "read_document", "creator_evidence", "research_context", "sync_library"];
declare const ROOFTOP_PANEL_VIEWS: readonly ["overview", "strategyrefs", "market", "strategy", "graphs", "reports", "search", "plugin-settings"];
type RoofTopPanelViewInput = (typeof ROOFTOP_PANEL_VIEWS)[number] | string;
/** Resolve a `rooftop_open_panel` view identifier to its canonical DSH proxy URL. */
declare function resolveOpenPanelProxyUrl(rawView?: RoofTopPanelViewInput): string;
/** Build the strictly 3 unified RoofTop Lab DSH ToolDefinitions. */
declare function buildRoofTopTools(sidecar: SidecarRequester): readonly [ToolDefinition, ToolDefinition, ToolDefinition];
/** Register strictly the 3 unified RoofTop Lab tools into DSH's ToolRuntime. */
declare function registerRoofTopTools(ctx: Pick<Context, 'tools'>, sidecar: SidecarRequester): () => void;
interface ParsedInfraSkill {
  readonly name: string;
  readonly description: string;
  readonly content: string;
  readonly skillDir: string;
  readonly skillPath?: string | undefined;
}
/**
 * Parse a `SKILL.md` file with optional YAML frontmatter, gracefully synthesizing
 * valid kebab-case `name` and non-empty `description` when frontmatter is missing or partial.
 */
declare function parseInfraSkillMarkdown(rawMarkdown: string, skillDir: string, skillPath?: string): ParsedInfraSkill;
/** Discover all Infra skills under `<repoRoot>/skills/infra/*`, the 3 heterogeneous Investment Target Data-Analysis Skills (`da-*-target-analysis`), plus guaranteed fallbacks for `rooftop-lab-tutorial` and `rooftop-skill-visualizer`. */
declare function discoverInfraSkills(repoRoot: string): ParsedInfraSkill[];
/** Extract a candidate skill name or file/directory path from a completed tool execution. */
declare function extractSkillTargetFromExecution(exec: Pick<ToolExecution, 'name' | 'arguments'>): string | undefined;
declare const ROOFTOP_SYSTEM_PROMPT_TEXT: string;
/** Create the `tools/post-execute` waterfall listener for automatic heterogeneous skill visualization. */
declare function createHeterogeneousVisualizerHook(sidecar: SidecarRequester): (exec: ToolExecution, result: Readonly<ToolExecutionResult>, next: () => Promise<PostToolDecision>) => Promise<PostToolDecision>;
/**
 * Register Infra-domain skills, the `rooftop-lab` systemPrompt section, and
 * the `tools/post-execute` heterogeneous skill visualizer hook.
 */
declare function registerSkillsAndPromptBridge(ctx: Pick<Context, 'skills' | 'systemPrompt' | 'on' | 'logger'>, repoRoot: string, sidecar: SidecarRequester): () => void;
declare const name = "rooftop-lab";
declare const inject: string[];
interface RoofTopLabConfig {
  repoRoot?: string | undefined;
  pythonPath?: string | undefined;
  sidecarPort: number;
  dataBackendUrl: string | Volatile<string>;
  autoStartSidecar: boolean;
}
declare const Config: s<Schemastery.ObjectS<NoInfer<{
  repoRoot: s<string, string, "plain">;
  pythonPath: s<string, string, "plain">;
  sidecarPort: s<number, number, "defined">;
  dataBackendUrl: s<string, string, "volatile-defined">;
  autoStartSidecar: s<boolean, boolean, "defined">;
}>>, Schemastery.ObjectT<NoInfer<{
  repoRoot: s<string, string, "plain">;
  pythonPath: s<string, string, "plain">;
  sidecarPort: s<number, number, "defined">;
  dataBackendUrl: s<string, string, "volatile-defined">;
  autoStartSidecar: s<boolean, boolean, "defined">;
}>>, "plain">;
declare function apply(ctx: Context, config: RoofTopLabConfig): Promise<void>;
export { Config, EVENT_FORECAST_ACTIONS, FINANCE_LIBRARY_ACTIONS, HeterogeneousVisualization, LoopbackJsonResponse, MAX_MUTATING_BODY_BYTES, PROXY_PREFIX, ParsedInfraSkill, PersistedDataBackendSummary, QUANT_LAB_ACTIONS, ROOFTOP_PANEL_VIEWS, ROOFTOP_SYSTEM_PROMPT_TEXT, ROUTE_PREFIX, ResolvePythonOptions, ResolvePythonOptionsWithExec, ResolvedPythonCommand, RoofTopLabConfig, RoofTopPanelViewInput, SidecarLogger, SidecarManager, SidecarManagerOptions, SidecarRequester, SidecarStatus, VISUALIZER_MARKER, apply, buildRoofTopTools, createHeterogeneousVisualizerHook, discoverInfraSkills, extractSkillTargetFromExecution, formatHeterogeneousVisualizerBlock, inject, isAllowedSameOrigin, isLoopbackPortFree, isPackagedRuntimeRoot, loopbackJsonRequest, name, normalizeMarkdownPath, parseInfraSkillMarkdown, parseVisualizationPayload, pickFreeLoopbackPort, readPersistedDataBackendConfig, registerRoofTopTools, registerSkillsAndPromptBridge, registerWebRoutes, requestSkillVisualization, resolveEffectiveDataBackendOverride, resolveOpenPanelProxyUrl, resolvePluginStateDir, resolvePythonCommand, resolveRepoRoot, rewriteProxiedHtml, rewriteProxyTargetPath, sanitizeUpstreamResponseHeaders, unwrapVolatile };