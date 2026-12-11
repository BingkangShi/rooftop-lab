import s from "@deepseek-ai/schemastery";
import { LlmAdapter, LlmError, ReasoningEffortId, ToolCallId } from "@deepseek-ai/dsh-llm";
import { request } from "node:http";
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, watch } from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { basename, delimiter, dirname, join, posix, resolve, win32 } from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import { isSkillName } from "@deepseek-ai/dsh-skill";
import { defineTool } from "@deepseek-ai/dsh-tools";
// src/llm-provider.ts
const ROOFTOP_LLM_PROVIDER_ID = "rooftop-backend";
const ROOFTOP_LLM_PROVIDER_NAME = "RoofTop Lab (数据后端)";
const FALLBACK_BACKEND_MODELS = [
	{
		id: "deepseek-flash",
		label: "DeepSeek V4.1 Flash",
		vendor: "DeepSeek",
		description: "RoofTop 数据后端 · DeepSeek V4.1 Flash 高速推理与工具调用模型",
		context_window: 131072,
		max_output_tokens: 131072,
		supports_reasoning: true,
		reasoning_efforts: [
			{
				id: "off",
				name: "Off",
				description: "关闭深度思考，极速响应"
			},
			{
				id: "low",
				name: "Low",
				description: "轻量推理"
			},
			{
				id: "high",
				name: "High",
				description: "标准深度思考"
			},
			{
				id: "max",
				name: "Max",
				description: "最大推理预算 (128K 输出)"
			}
		],
		default_effort: "high",
		enabled: true,
		is_default: true
	},
	{
		id: "gpt-6.2-sol",
		label: "GPT-6.2 Sol",
		vendor: "OpenAI",
		description: "RoofTop 数据后端 · OpenAI GPT-6.2 Sol 旗舰编码与量化研究模型",
		context_window: 262144,
		max_output_tokens: 128e3,
		supports_reasoning: true,
		reasoning_efforts: [
			{
				id: "low",
				name: "Low",
				description: "低推理强度"
			},
			{
				id: "medium",
				name: "Medium",
				description: "均衡推理强度"
			},
			{
				id: "high",
				name: "High",
				description: "高推理强度"
			},
			{
				id: "xhigh",
				name: "X-High",
				description: "超高推理强度"
			}
		],
		default_effort: "high",
		enabled: true
	},
	{
		id: "gpt-6.2-astra",
		label: "GPT-6.2 Astra",
		vendor: "OpenAI",
		description: "RoofTop 数据后端 · OpenAI GPT-6.2 Astra 深度规划与多步推演模型",
		context_window: 262144,
		max_output_tokens: 128e3,
		supports_reasoning: true,
		reasoning_efforts: [
			{
				id: "low",
				name: "Low",
				description: "低推理强度"
			},
			{
				id: "medium",
				name: "Medium",
				description: "均衡推理强度"
			},
			{
				id: "high",
				name: "High",
				description: "高推理强度"
			},
			{
				id: "xhigh",
				name: "X-High",
				description: "超高推理强度"
			}
		],
		default_effort: "high",
		enabled: true
	},
	{
		id: "gemini-4-argon",
		label: "Gemini 4 Argon",
		vendor: "Google",
		description: "RoofTop 数据后端 · Google Gemini 4 Argon 长上下文分析模型",
		context_window: 262144,
		max_output_tokens: 65536,
		supports_reasoning: true,
		reasoning_efforts: [
			{
				id: "low",
				name: "Low",
				description: "快速推理"
			},
			{
				id: "medium",
				name: "Medium",
				description: "标准推理"
			},
			{
				id: "high",
				name: "High",
				description: "深度推理"
			}
		],
		default_effort: "high",
		enabled: true
	},
	{
		id: "gemini-4-carbon",
		label: "Gemini 4 Carbon",
		vendor: "Google",
		description: "RoofTop 数据后端 · Google Gemini 4 Carbon 高吞吐低延迟模型",
		context_window: 262144,
		max_output_tokens: 65536,
		supports_reasoning: true,
		reasoning_efforts: [
			{
				id: "low",
				name: "Low",
				description: "快速推理"
			},
			{
				id: "medium",
				name: "Medium",
				description: "标准推理"
			},
			{
				id: "high",
				name: "High",
				description: "深度推理"
			}
		],
		default_effort: "medium",
		enabled: true
	}
];
function buildDefaultSettingsSnapshot(backendUrl = "http://127.0.0.1:8770") {
	return {
		ok: true,
		provider_id: ROOFTOP_LLM_PROVIDER_ID,
		provider_name: ROOFTOP_LLM_PROVIDER_NAME,
		provider_enabled: true,
		default_model: "deepseek-flash",
		enabled_models: FALLBACK_BACKEND_MODELS.map((m) => m.id),
		models: FALLBACK_BACKEND_MODELS,
		backend_url: backendUrl,
		backend_connected: false,
		catalog_source: "bootstrap"
	};
}
function safeParseJsonObject(raw) {
	try {
		const parsed = JSON.parse(raw);
		if (parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)) return parsed;
	} catch {}
	return {};
}
/** Build the deterministic XML+JSON tool-calling instruction block for Data Backend `/v1/models/invoke`. */
function formatToolProtocolPrompt(tools) {
	if (!tools || tools.length === 0) return "";
	return [
		"## DSH Tool Invocation Protocol",
		"You have access to the tools listed below. Whenever you need to invoke a tool, emit a `<rooftop_tool_call>` block containing a strict JSON object with `\"name\"` (exact tool name) and `\"arguments\"` (JSON object matching Parameters JSON Schema):",
		"<rooftop_tool_call>",
		"{\"name\": \"tool_name\", \"arguments\": {\"key\": \"value\"}}",
		"</rooftop_tool_call>",
		"Rules:",
		"1. Emit valid JSON inside `<rooftop_tool_call>...</rooftop_tool_call>`. Do NOT wrap `<rooftop_tool_call>` inside markdown code fences.",
		"2. You may emit multiple `<rooftop_tool_call>` blocks in a single response to run independent tool calls in parallel.",
		"3. When invoking tools, stop after the closing `</rooftop_tool_call>` tag and wait for the `<rooftop_tool_result>` user turn. Never fabricate tool outputs.",
		"",
		"Available Tools:",
		...tools.map((tool) => {
			const schemaJson = JSON.stringify(tool.parameters ?? {
				type: "object",
				properties: {}
			});
			return `- \`${tool.name}\`: ${tool.description || "No description"}\n  Parameters JSON Schema: ${schemaJson}`;
		})
	].join("\n");
}
function extractBlocksText(blocks, includeToolCalls) {
	const parts = [];
	for (const block of blocks) if (block.type === "text") {
		if (block.text) parts.push(block.text);
	} else if (block.type === "tool-call" && includeToolCalls) {
		const parsedArgs = safeParseJsonObject(block.arguments);
		const payload = JSON.stringify({
			id: block.id,
			name: block.name,
			arguments: parsedArgs
		});
		parts.push(`<rooftop_tool_call>\n${payload}\n</rooftop_tool_call>`);
	} else if (block.type === "image") parts.push("[Image attachment]");
	else if (block.type === "file") parts.push("[File attachment]");
	return parts.join("\n");
}
/**
* Project DSH `GenerateOptions` (`system`, `messages`, `tools`) into Data Backend
* `/v1/models/invoke` messages using strictly allowed roles (`system`, `developer`, `user`, `assistant`).
*/
function projectGenerateOptionsToGatewayMessages(options) {
	const toolPrompt = formatToolProtocolPrompt(options.tools);
	const out = [];
	let injectedToolProtocol = false;
	if (options.system && options.system.trim().length > 0) {
		const content = toolPrompt ? `${options.system.trim()}\n\n${toolPrompt}` : options.system.trim();
		out.push({
			role: "system",
			content
		});
		injectedToolProtocol = Boolean(toolPrompt);
	}
	let pendingToolResults = [];
	const flushToolResults = () => {
		if (pendingToolResults.length === 0) return;
		out.push({
			role: "user",
			content: pendingToolResults.join("\n\n")
		});
		pendingToolResults = [];
	};
	for (const msg of options.messages) {
		if (msg.role === "tool") {
			const resultText = extractBlocksText(msg.content, false);
			const status = msg.isError ? "error" : "ok";
			pendingToolResults.push(`<rooftop_tool_result call_id="${String(msg.toolCallId)}" status="${status}">\n${resultText}\n</rooftop_tool_result>`);
			continue;
		}
		flushToolResults();
		if (msg.role === "system") {
			let text = extractBlocksText(msg.content, false).trim();
			if (toolPrompt && !injectedToolProtocol) {
				text = text ? `${text}\n\n${toolPrompt}` : toolPrompt;
				injectedToolProtocol = true;
			}
			if (text) out.push({
				role: "system",
				content: text
			});
			continue;
		}
		if (msg.role === "developer") {
			const text = extractBlocksText(msg.content, false).trim();
			if (text) out.push({
				role: "developer",
				content: text
			});
			continue;
		}
		if (msg.role === "assistant") {
			const text = extractBlocksText(msg.content, true);
			out.push({
				role: "assistant",
				content: text
			});
			continue;
		}
		const text = extractBlocksText(msg.content, false);
		if (text.trim().length > 0) out.push({
			role: "user",
			content: text
		});
	}
	flushToolResults();
	if (toolPrompt && !injectedToolProtocol) out.unshift({
		role: "system",
		content: toolPrompt
	});
	if (out.length === 0) out.push({
		role: "user",
		content: "Hello"
	});
	return out;
}
/**
* Parse raw assistant output from Data Backend `/v1/models/invoke` into optional
* reasoning text, user-visible text, and structured `<rooftop_tool_call>` invocations.
*/
function parseGatewayAssistantOutput(rawContent, explicitReasoning = "", stopSequences) {
	let content = rawContent ?? "";
	if (stopSequences && stopSequences.length > 0) {
		let cutAt = -1;
		for (const seq of stopSequences) {
			if (!seq) continue;
			const idx = content.indexOf(seq);
			if (idx !== -1 && (cutAt === -1 || idx < cutAt)) cutAt = idx;
		}
		if (cutAt !== -1) content = content.slice(0, cutAt);
	}
	const reasoningParts = [];
	if (explicitReasoning.trim().length > 0) reasoningParts.push(explicitReasoning.trim());
	content = content.replace(/<think>([\s\S]*?)<\/think>/gi, (_full, inner) => {
		if (inner.trim().length > 0) reasoningParts.push(inner.trim());
		return "";
	});
	const toolCalls = [];
	const parseCandidateJson = (rawJson) => {
		const trimmed = rawJson.trim();
		if (!trimmed) return false;
		try {
			const parsed = JSON.parse(trimmed);
			if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) return false;
			const obj = parsed;
			const name = typeof obj.name === "string" ? obj.name.trim() : "";
			if (!name) return false;
			const rawArgs = obj.arguments ?? obj.parameters ?? {};
			let argumentsJson = "{}";
			if (typeof rawArgs === "string") try {
				JSON.parse(rawArgs);
				argumentsJson = rawArgs;
			} catch {
				argumentsJson = JSON.stringify({ value: rawArgs });
			}
			else if (rawArgs !== null && typeof rawArgs === "object" && !Array.isArray(rawArgs)) argumentsJson = JSON.stringify(rawArgs);
			const id = typeof obj.id === "string" && obj.id.trim().length > 0 ? obj.id.trim() : void 0;
			toolCalls.push(id ? {
				id,
				name,
				argumentsJson
			} : {
				name,
				argumentsJson
			});
			return true;
		} catch {
			return false;
		}
	};
	content = content.replace(/(?:```(?:xml|json|rooftop_tool_call)?\s*)?<rooftop_tool_call>([\s\S]*?)<\/rooftop_tool_call>(?:\s*```)?/gi, (full, inner) => parseCandidateJson(inner) ? "" : full);
	return {
		reasoningText: reasoningParts.join("\n\n"),
		visibleText: content,
		toolCalls
	};
}
var RoofTopBackendLlmAdapter = class extends LlmAdapter {
	sidecar;
	snapshot;
	lastSyncAt = 0;
	constructor(sidecar, initialSnapshot) {
		super();
		this.sidecar = sidecar;
		this.snapshot = initialSnapshot ?? buildDefaultSettingsSnapshot(sidecar.status().dataBackendUrl);
	}
	get currentSettings() {
		return this.snapshot;
	}
	updateSnapshot(next) {
		this.snapshot = next;
		this.lastSyncAt = Date.now();
	}
	async ensureFreshSnapshot(maxAgeMs = 15e3, forceRefresh = false) {
		if (!forceRefresh && this.lastSyncAt > 0 && Date.now() - this.lastSyncAt < maxAgeMs) return this.snapshot;
		try {
			const path = forceRefresh ? "/api/dsh-llm/settings?refresh=1" : "/api/dsh-llm/settings";
			const res = await this.sidecar.requestJson("GET", path, void 0, { timeoutMs: 8e3 });
			if (res.status === 200 && res.data && typeof res.data === "object") {
				const candidate = res.data;
				if (candidate.ok === true && Array.isArray(candidate.models)) this.updateSnapshot(candidate);
			}
		} catch {}
		return this.snapshot;
	}
	providerInfo(provider) {
		return {
			id: provider,
			name: provider === "rooftop-backend" ? ROOFTOP_LLM_PROVIDER_NAME : provider
		};
	}
	async listModels(provider) {
		if (provider !== "rooftop-backend") return [];
		const settings = await this.ensureFreshSnapshot(12e3, false);
		if (!settings.provider_enabled) return [];
		const enabledSet = new Set(settings.enabled_models);
		return settings.models.filter((model) => model.enabled || enabledSet.has(model.id)).map((model) => ({
			provider: ROOFTOP_LLM_PROVIDER_ID,
			id: model.id,
			name: model.label,
			description: model.description,
			inputModalities: ["text"]
		}));
	}
	async resolveModel(provider, model, _signal) {
		const found = (await this.ensureFreshSnapshot(3e4, false)).models.find((m) => m.id === model) ?? FALLBACK_BACKEND_MODELS.find((m) => m.id === model);
		if (!found) return {
			provider,
			id: model,
			name: model,
			inputModalities: ["text"],
			context: { contextWindow: 131072 },
			defaultMaxTokens: 65536
		};
		const efforts = found.reasoning_efforts.map((e) => ({
			id: ReasoningEffortId(e.id),
			name: e.name,
			...e.description ? { description: e.description } : {}
		}));
		return {
			provider,
			id: found.id,
			name: found.label,
			description: found.description,
			inputModalities: ["text"],
			context: { contextWindow: found.context_window },
			defaultMaxTokens: found.max_output_tokens,
			...found.supports_reasoning && efforts.length > 0 ? { reasoning: {
				efforts,
				defaultEffort: ReasoningEffortId(found.default_effort || efforts[0].id)
			} } : {}
		};
	}
	async *stream(options) {
		if (options.signal?.aborted) throw new LlmError("Request aborted before dispatch", "ABORTED");
		const gatewayMessages = projectGenerateOptionsToGatewayMessages(options);
		const invokeBody = {
			model: options.model,
			messages: gatewayMessages
		};
		if (options.reasoningEffort) invokeBody.reasoning_effort = String(options.reasoningEffort);
		if (typeof options.maxTokens === "number" && Number.isFinite(options.maxTokens) && options.maxTokens > 0) invokeBody.max_output_tokens = Math.floor(options.maxTokens);
		const response = await this.sidecar.requestJson("POST", "/api/dsh-llm/invoke", invokeBody, {
			timeoutMs: 3e5,
			signal: options.signal
		});
		if (response.status < 200 || response.status >= 300) {
			const errObj = response.data && typeof response.data === "object" ? response.data : {};
			const msg = typeof errObj.error === "string" && errObj.error || typeof errObj.message === "string" && errObj.message || `RoofTop Data Backend LLM HTTP ${response.status}`;
			const code = typeof errObj.code === "string" && errObj.code || (response.status === 401 || response.status === 403 ? "AUTH" : response.status === 429 ? "RATE_LIMIT" : "PROVIDER_ERROR");
			throw new LlmError(msg, code, { ...response.status >= 100 && response.status <= 599 ? { status: response.status } : {} });
		}
		const payload = response.data && typeof response.data === "object" ? response.data : {};
		const parsed = parseGatewayAssistantOutput(typeof payload.content === "string" ? payload.content : "", typeof payload.reasoning === "string" ? payload.reasoning : "", options.stop);
		let blockIndex = 0;
		if (parsed.reasoningText.trim().length > 0) {
			yield {
				type: "block-start",
				index: blockIndex,
				blockType: "reasoning"
			};
			yield {
				type: "reasoning-delta",
				index: blockIndex,
				text: parsed.reasoningText.trim()
			};
			blockIndex += 1;
		}
		const visibleText = parsed.toolCalls.length > 0 ? parsed.visibleText.trim() : parsed.visibleText;
		if (visibleText.length > 0 || parsed.toolCalls.length === 0 && blockIndex === 0) {
			yield {
				type: "block-start",
				index: blockIndex,
				blockType: "text"
			};
			yield {
				type: "text-delta",
				index: blockIndex,
				text: visibleText
			};
			blockIndex += 1;
		}
		const callBatchPrefix = `rtcall_${Date.now().toString(36)}`;
		for (let i = 0; i < parsed.toolCalls.length; i += 1) {
			const call = parsed.toolCalls[i];
			const callId = ToolCallId(call.id ?? `${callBatchPrefix}_${i}`);
			yield {
				type: "block-start",
				index: blockIndex,
				blockType: "tool-call"
			};
			yield {
				type: "tool-call-delta",
				index: blockIndex,
				id: callId,
				name: call.name,
				argumentsDelta: call.argumentsJson
			};
			blockIndex += 1;
		}
		const usageObj = payload.usage && typeof payload.usage === "object" ? payload.usage : {};
		const inputTokens = typeof usageObj.prompt_tokens === "number" ? usageObj.prompt_tokens : 0;
		const outputTokens = typeof usageObj.completion_tokens === "number" ? usageObj.completion_tokens : 0;
		const totalTokens = typeof usageObj.total_tokens === "number" ? usageObj.total_tokens : inputTokens + outputTokens;
		const reasoningTokens = typeof usageObj.reasoning_tokens === "number" && usageObj.reasoning_tokens > 0 ? usageObj.reasoning_tokens : void 0;
		yield {
			type: "usage",
			usage: {
				inputTokens,
				outputTokens,
				totalTokens,
				...reasoningTokens !== void 0 ? { reasoningTokens } : {}
			}
		};
		yield {
			type: "finish",
			reason: parsed.toolCalls.length > 0 ? { kind: "tool-calls" } : { kind: "stop" }
		};
	}
};
/**
* Register the `rooftop-backend` `LlmAdapter` on `ctx.llm` and synchronize its
* live route visibility & model catalog with the Python Sidecar's persisted settings.
*/
function registerRoofTopLlmProvider(ctx, sidecar) {
	const adapter = new RoofTopBackendLlmAdapter(sidecar);
	let handle = null;
	let disposed = false;
	try {
		handle = ctx.llm.registerAdapter([ROOFTOP_LLM_PROVIDER_ID], adapter);
	} catch (err) {
		ctx.logger.warn("rooftop-lab: failed to register LlmAdapter \"%s\": %s", ROOFTOP_LLM_PROVIDER_ID, err instanceof Error ? err.message : String(err));
	}
	const applyRoutesForSnapshot = (snapshot) => {
		adapter.updateSnapshot(snapshot);
		if (!handle || disposed) return;
		const hasEnabledModels = snapshot.provider_enabled && snapshot.models.some((m) => m.enabled || snapshot.enabled_models.includes(m.id));
		try {
			handle.replace(hasEnabledModels ? [ROOFTOP_LLM_PROVIDER_ID] : []);
		} catch (err) {
			ctx.logger.warn("rooftop-lab: failed to update LlmAdapter routes: %s", err instanceof Error ? err.message : String(err));
		}
	};
	const syncFromSidecar = async (forceRefresh = false) => {
		const snapshot = await adapter.ensureFreshSnapshot(0, forceRefresh);
		applyRoutesForSnapshot(snapshot);
		return snapshot;
	};
	return {
		adapter,
		syncFromSidecar,
		applySettingsSnapshot: applyRoutesForSnapshot,
		dispose: () => {
			if (disposed) return;
			disposed = true;
			if (handle) {
				try {
					handle();
				} catch {}
				handle = null;
			}
		}
	};
}
// src/proxy.ts
/**
* Same-origin DSH WebServer reverse proxy for RoofTop Lab (`/rooftop-lab`).
* Routes:
* - `GET /rooftop-lab/status` -> runtime & sidecar health JSON
* - `POST /rooftop-lab/restart` -> restart Python sidecar and re-probe health
* - `/rooftop-lab/proxy` and `/rooftop-lab/proxy/*` -> stream/proxy HTTP requests
*   to `http://127.0.0.1:${sidecarPort}/*`, stripping `X-Frame-Options` and
*   rewriting root-relative asset/API paths in HTML documents so same-origin
*   DSH iframes work out-of-the-box.
*/
const ROUTE_PREFIX = "/rooftop-lab";
const PROXY_PREFIX = "/rooftop-lab/proxy";
const HOP_BY_HOP_HEADERS = /* @__PURE__ */ new Set([
	"connection",
	"keep-alive",
	"proxy-authenticate",
	"proxy-authorization",
	"proxy-connection",
	"te",
	"trailer",
	"transfer-encoding",
	"upgrade"
]);
const MUTATING_METHODS = /* @__PURE__ */ new Set([
	"POST",
	"PUT",
	"PATCH",
	"DELETE"
]);
/**
* Rewrite an incoming `/rooftop-lab/proxy...` request URL (pathname + search)
* into the upstream target path on `http://127.0.0.1:${sidecarPort}`.
*/
function rewriteProxyTargetPath(rawUrl, proxyBase = PROXY_PREFIX) {
	const parsed = new URL(rawUrl || "/", "http://127.0.0.1");
	const pathname = parsed.pathname;
	let stripped = "/";
	if (pathname === proxyBase || pathname === `${proxyBase}/`) stripped = "/";
	else if (pathname.startsWith(`${proxyBase}/`)) stripped = pathname.slice(proxyBase.length) || "/";
	else stripped = pathname;
	if (!stripped.startsWith("/")) stripped = `/${stripped}`;
	return `${stripped}${parsed.search}`;
}
/**
* Strip `X-Frame-Options` and restrictive `frame-ancestors` CSP directives, and
* rewrite root-relative `Location` headers so same-origin iframe navigation stays inside `/rooftop-lab/proxy`.
*/
function sanitizeUpstreamResponseHeaders(headers, proxyBase = PROXY_PREFIX) {
	const cleaned = {};
	for (const [rawKey, value] of Object.entries(headers)) {
		if (value === void 0) continue;
		const key = rawKey.toLowerCase();
		if (HOP_BY_HOP_HEADERS.has(key)) continue;
		if (key === "x-frame-options") continue;
		if (key === "content-security-policy" && typeof value === "string") {
			const filtered = value.split(";").map((part) => part.trim()).filter((part) => part.length > 0 && !part.toLowerCase().startsWith("frame-ancestors")).join("; ");
			if (filtered) cleaned[rawKey] = filtered;
			continue;
		}
		if (key === "location" && typeof value === "string" && value.startsWith("/") && !value.startsWith("//")) {
			cleaned[rawKey] = value.startsWith(`/rooftop-lab/`) ? value : `${proxyBase}${value}`;
			continue;
		}
		cleaned[rawKey] = value;
	}
	return cleaned;
}
function buildHtmlProxyShim(proxyBase) {
	return `<script data-rooftop-proxy-shim="1">(function(){var B=${JSON.stringify(proxyBase)},R=${JSON.stringify(ROUTE_PREFIX)};window.__ROOFTOP_DSH_PROXY_BASE__=B;function rw(u){if(typeof u!=="string")return u;if(u.startsWith("//")||u.startsWith(R+"/")||u===R)return u;if(u.startsWith("/?"))return B+u;if(u.startsWith("/"))return B+u;return u;}var ofetch=window.fetch;if(typeof ofetch==="function"){window.fetch=function(input,init){if(typeof input==="string")return ofetch.call(this,rw(input),init);if(input instanceof URL&&input.origin===location.origin&&!input.pathname.startsWith(R+"/")){return ofetch.call(this,new URL(B+input.pathname+input.search+input.hash,location.origin),init);}if(typeof Request!=="undefined"&&input instanceof Request){try{var u=new URL(input.url,location.origin);if(u.origin===location.origin&&!u.pathname.startsWith(R+"/")){return ofetch.call(this,new Request(new URL(B+u.pathname+u.search+u.hash,location.origin),input),init);}}catch(_){}}return ofetch.call(this,input,init);};}if(typeof XMLHttpRequest!=="undefined"){var oopen=XMLHttpRequest.prototype.open;XMLHttpRequest.prototype.open=function(m,u){var args=Array.prototype.slice.call(arguments);args[1]=typeof u==="string"?rw(u):u;return oopen.apply(this,args);};}if(typeof EventSource!=="undefined"){var OES=EventSource;window.EventSource=function(u,cfg){return new OES(typeof u==="string"?rw(u):u,cfg);};window.EventSource.prototype=OES.prototype;}if(typeof history!=="undefined"){["pushState","replaceState"].forEach(function(k){var fn=history[k];if(typeof fn==="function"){history[k]=function(s,t,u){return fn.call(this,s,t,typeof u==="string"?rw(u):u);};}});}})();<\/script>`;
}
/**
* Rewrite root-relative `src="/..."`, `href="/..."`, and `action="/..."` attributes
* in proxied HTML documents and inject the lightweight runtime fetch/XHR/history shim.
*/
function rewriteProxiedHtml(html, proxyBase = PROXY_PREFIX) {
	const attrRewritten = html.replace(/\b(href|src|action)=(["'])\/(?!\/|rooftop-lab\/)([^"']*)\2/gi, (_full, attr, quote, rest) => {
		if (attr.toLowerCase() === "href" && rest.startsWith("?")) return `${attr}=${quote}${rest}${quote}`;
		return `${attr}=${quote}${proxyBase}/${rest}${quote}`;
	});
	if (attrRewritten.includes("data-rooftop-proxy-shim=\"1\"")) return attrRewritten;
	const shim = buildHtmlProxyShim(proxyBase);
	if (/<head(\s[^>]*)?>/i.test(attrRewritten)) return attrRewritten.replace(/<head(\s[^>]*)?>/i, (match) => `${match}${shim}`);
	return `${shim}${attrRewritten}`;
}
function sendJson(res, status, payload) {
	const body = Buffer.from(JSON.stringify(payload), "utf8");
	res.writeHead(status, {
		"content-type": "application/json; charset=utf-8",
		"content-length": String(body.byteLength),
		"cache-control": "no-store",
		"x-content-type-options": "nosniff"
	});
	res.end(body);
}
function isAllowedSameOrigin(req) {
	const origin = req.headers.origin;
	if (!origin) return true;
	const host = req.headers.host;
	if (!host) return false;
	return origin === `http://${host}` || origin === `https://${host}`;
}
function renderStartingHtml(sidecar) {
	const status = sidecar.status();
	const escapedError = status.lastError ? status.lastError.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;") : "";
	return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>RoofTop Lab · Starting</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; font: 13px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0b1120; color: #e2e8f0; }
  .card { max-width: 480px; padding: 24px 28px; border-radius: 14px; background: #111827; border: 1px solid rgba(148,163,184,0.2); box-shadow: 0 12px 32px rgba(0,0,0,0.35); }
  h2 { margin: 0 0 8px; font-size: 16px; color: #f8fafc; }
  p { margin: 0 0 8px; color: #94a3b8; }
  code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; color: #38bdf8; }
  .err { margin-top: 10px; padding: 8px 10px; border-radius: 8px; background: rgba(239,68,68,0.12); color: #fca5a5; font-size: 12px; white-space: pre-wrap; word-break: break-word; }
</style>
</head>
<body>
  <div class="card">
    <h2>RoofTop Lab Sidecar Starting…</h2>
    <p>Connecting to local Python research sidecar on <code>${status.sidecarUrl}</code> (Data Backend: <code>${status.dataBackendUrl}</code>).</p>
    <p>This view will load automatically as soon as <code>/api/plugins</code> responds.</p>
    ${escapedError ? `<div class="err">${escapedError}</div>` : ""}
  </div>
  <script>
    setInterval(function () {
      fetch('/rooftop-lab/status', { cache: 'no-store' })
        .then(function (r) { return r.json(); })
        .then(function (s) { if (s && s.sidecarReady) location.reload(); })
        .catch(function () {});
    }, 1200);
  <\/script>
</body>
</html>`;
}
async function proxyToSidecar(req, res, sidecar) {
	const method = (req.method ?? "GET").toUpperCase();
	if (MUTATING_METHODS.has(method) && !isAllowedSameOrigin(req)) {
		sendJson(res, 403, {
			ok: false,
			error: "Cross-origin mutating request denied"
		});
		return;
	}
	const targetPath = rewriteProxyTargetPath(req.url ?? "/");
	const port = sidecar.port;
	const sidecarOrigin = `http://127.0.0.1:${port}`;
	const forwardHeaders = {};
	for (const [rawKey, value] of Object.entries(req.headers)) {
		if (value === void 0) continue;
		const key = rawKey.toLowerCase();
		if (HOP_BY_HOP_HEADERS.has(key)) continue;
		if (key === "host" || key === "origin" || key === "referer") continue;
		forwardHeaders[rawKey] = value;
	}
	forwardHeaders.host = `127.0.0.1:${port}`;
	if (req.headers.origin || MUTATING_METHODS.has(method)) forwardHeaders.origin = sidecarOrigin;
	if (typeof req.headers.referer === "string") try {
		const refUrl = new URL(req.headers.referer);
		forwardHeaders.referer = `${sidecarOrigin}${rewriteProxyTargetPath(`${refUrl.pathname}${refUrl.search}`)}`;
	} catch {
		forwardHeaders.referer = `${sidecarOrigin}/`;
	}
	const acceptHeader = String(req.headers.accept ?? "");
	if (method === "GET" && (acceptHeader.includes("text/html") || targetPath === "/" || targetPath.startsWith("/?"))) forwardHeaders["accept-encoding"] = "identity";
	await new Promise((resolvePromise) => {
		const upstreamReq = request({
			hostname: "127.0.0.1",
			port,
			method,
			path: targetPath,
			agent: false,
			headers: forwardHeaders
		}, (upstreamRes) => {
			const statusCode = upstreamRes.statusCode ?? 502;
			const contentType = String(upstreamRes.headers["content-type"] ?? "").toLowerCase();
			const contentEncoding = String(upstreamRes.headers["content-encoding"] ?? "").toLowerCase();
			const sanitizedHeaders = sanitizeUpstreamResponseHeaders(upstreamRes.headers);
			if (contentType.includes("text/html") && !contentEncoding) {
				const chunks = [];
				upstreamRes.on("data", (chunk) => {
					chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
				});
				upstreamRes.on("end", () => {
					const rawHtml = Buffer.concat(chunks).toString("utf8");
					const rewritten = Buffer.from(rewriteProxiedHtml(rawHtml), "utf8");
					delete sanitizedHeaders["content-length"];
					delete sanitizedHeaders["Content-Length"];
					sanitizedHeaders["content-length"] = String(rewritten.byteLength);
					res.writeHead(statusCode, sanitizedHeaders);
					res.end(rewritten);
					resolvePromise();
				});
				upstreamRes.on("error", () => {
					if (!res.headersSent) sendJson(res, 502, {
						ok: false,
						error: "Sidecar HTML stream failed"
					});
					else res.destroy();
					resolvePromise();
				});
				return;
			}
			res.writeHead(statusCode, sanitizedHeaders);
			upstreamRes.pipe(res);
			upstreamRes.on("end", () => resolvePromise());
			upstreamRes.on("error", () => {
				res.destroy();
				resolvePromise();
			});
		});
		upstreamReq.on("error", () => {
			if (res.headersSent) {
				res.destroy();
				resolvePromise();
				return;
			}
			if (method === "GET" && !targetPath.startsWith("/api/") && (acceptHeader.includes("text/html") || targetPath === "/" || targetPath.startsWith("/?"))) {
				const html = Buffer.from(renderStartingHtml(sidecar), "utf8");
				res.writeHead(503, {
					"content-type": "text/html; charset=utf-8",
					"content-length": String(html.byteLength),
					"cache-control": "no-store"
				});
				res.end(html);
			} else sendJson(res, 503, {
				ok: false,
				error: "SIDECAR_UNAVAILABLE",
				message: `RoofTop Lab Python sidecar is not reachable on ${sidecar.sidecarUrl}`,
				status: sidecar.status()
			});
			resolvePromise();
		});
		req.on("aborted", () => {
			upstreamReq.destroy();
		});
		req.pipe(upstreamReq);
	});
}
async function readJsonRequestBody(req, maxBytes = 256e3) {
	const chunks = [];
	let total = 0;
	for await (const chunk of req) {
		const buf = typeof chunk === "string" ? Buffer.from(chunk) : chunk;
		total += buf.byteLength;
		if (total > maxBytes) throw new Error("Request body too large");
		chunks.push(buf);
	}
	const raw = Buffer.concat(chunks).toString("utf8").trim();
	if (!raw) return {};
	const parsed = JSON.parse(raw);
	if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("JSON body must be an object");
	return parsed;
}
/**
* Register `/rooftop-lab/status`, `/rooftop-lab/restart`, `/rooftop-lab/llm-settings`,
* `/rooftop-lab/llm-test`, and `/rooftop-lab/proxy/*` on DSH's WebServer.
*/
function registerWebRoutes(ctx, sidecar, llmController) {
	return ctx.webServer.register({
		kind: "prefix",
		path: ROUTE_PREFIX,
		handler: async (req, res) => {
			const url = new URL(req.url ?? "/", "http://127.0.0.1");
			const method = (req.method ?? "GET").toUpperCase();
			if (url.pathname === `/rooftop-lab/status` && method === "GET") {
				if (!sidecar.isReady) await sidecar.probeHealth(sidecar.port, 500).then((healthy) => {
					if (healthy) return;
				});
				sendJson(res, 200, sidecar.status());
				return;
			}
			if (url.pathname === `/rooftop-lab/restart` && method === "POST") {
				if (!isAllowedSameOrigin(req)) {
					sendJson(res, 403, {
						ok: false,
						error: "Same-origin request required"
					});
					return;
				}
				const refreshed = await sidecar.restart(6e3);
				if (llmController) llmController.syncFromSidecar(false);
				sendJson(res, 200, refreshed);
				return;
			}
			if (url.pathname === `/rooftop-lab/llm-settings` && method === "GET") {
				const refresh = url.searchParams.get("refresh") === "1";
				try {
					if (llmController) sendJson(res, 200, await llmController.syncFromSidecar(refresh));
					else {
						const upstream = await sidecar.requestJson("GET", refresh ? "/api/dsh-llm/settings?refresh=1" : "/api/dsh-llm/settings", void 0, { timeoutMs: 8e3 });
						sendJson(res, upstream.status, upstream.data);
					}
				} catch (err) {
					sendJson(res, 503, {
						ok: false,
						error: err instanceof Error ? err.message : String(err)
					});
				}
				return;
			}
			if (url.pathname === `/rooftop-lab/llm-settings` && method === "POST") {
				if (!isAllowedSameOrigin(req)) {
					sendJson(res, 403, {
						ok: false,
						error: "Same-origin request required"
					});
					return;
				}
				try {
					const body = await readJsonRequestBody(req);
					const upstream = await sidecar.requestJson("POST", "/api/dsh-llm/settings", body, { timeoutMs: 8e3 });
					if (upstream.status === 200 && llmController && upstream.data && typeof upstream.data === "object") llmController.applySettingsSnapshot(upstream.data);
					sendJson(res, upstream.status, upstream.data);
				} catch (err) {
					sendJson(res, 400, {
						ok: false,
						error: err instanceof Error ? err.message : String(err)
					});
				}
				return;
			}
			if (url.pathname === `/rooftop-lab/llm-test` && method === "POST") {
				if (!isAllowedSameOrigin(req)) {
					sendJson(res, 403, {
						ok: false,
						error: "Same-origin request required"
					});
					return;
				}
				try {
					const body = await readJsonRequestBody(req);
					const upstream = await sidecar.requestJson("POST", "/api/dsh-llm/test", body, { timeoutMs: 45e3 });
					sendJson(res, upstream.status, upstream.data);
				} catch (err) {
					sendJson(res, 502, {
						ok: false,
						error: err instanceof Error ? err.message : String(err)
					});
				}
				return;
			}
			if (url.pathname === "/rooftop-lab/proxy" || url.pathname.startsWith(`/rooftop-lab/proxy/`)) {
				const isDshLlmSettingsMutation = method === "POST" && url.pathname === `/rooftop-lab/proxy/api/dsh-llm/settings`;
				await proxyToSidecar(req, res, sidecar);
				if (isDshLlmSettingsMutation && llmController) llmController.syncFromSidecar(false);
				return;
			}
			sendJson(res, 404, {
				ok: false,
				error: `Unknown RoofTop Lab route: ${url.pathname}`
			});
		}
	});
}
// src/sidecar.ts
/**
* Cross-platform Python Sidecar Manager for RoofTop Lab (Windows & macOS).
* Spawns and supervises `python -m app.server --host 127.0.0.1 --port <port>`,
* probes `/api/plugins` over direct loopback TCP sockets (bypassing HTTP_PROXY),
* reuses an already-healthy RoofTop Lab sidecar on the preferred port, or picks
* a free loopback port if another process occupies the preferred port.
*/
/** Read a plain value or a Cordis Volatile<T> cell transparently. */
function unwrapVolatile(value) {
	if (value !== null && typeof value === "object" && "get" in value && typeof value.get === "function") return value.get();
	return value;
}
function defaultFileExists(candidate) {
	try {
		return statSync(candidate).isFile();
	} catch {
		return false;
	}
}
/**
* Resolve the RoofTop Lab repository / runtime root.
* Priority:
* 1. Explicit `configured` path from plugin config
* 2. `ROOFTOP_LAB_REPO_ROOT` environment variable
* 3. `<packageRoot>/bundle-origin.json` (`{ "repoRoot": "..." }`) written by local dev installers
* 4. `<packageRoot>/runtime` (`app/server.py` bundled inside npm / `.tgz` / marketplace distributions)
* 5. Parent directory of `dsh-plugin/` in monorepo development checkouts
*/
function resolveRepoRoot(configured, moduleUrl = import.meta.url, env = process.env) {
	const trimmed = configured?.trim();
	if (trimmed) return resolve(trimmed);
	const envRoot = env.ROOFTOP_LAB_REPO_ROOT?.trim();
	if (envRoot) return resolve(envRoot);
	const moduleDir = dirname(fileURLToPath(moduleUrl));
	const packageRoot = resolve(moduleDir, "..");
	try {
		const originPath = resolve(packageRoot, "bundle-origin.json");
		if (statSync(originPath).isFile()) {
			const parsed = JSON.parse(readFileSync(originPath, "utf8"));
			if (typeof parsed.repoRoot === "string" && parsed.repoRoot.trim().length > 0) return resolve(parsed.repoRoot.trim());
		}
	} catch {}
	const bundledRuntime = resolve(packageRoot, "runtime");
	if (defaultFileExists(resolve(bundledRuntime, "app", "server.py"))) return bundledRuntime;
	return resolve(packageRoot, "..");
}
/**
* Auto-detect the best Python 3 interpreter across Windows (`win32`) and macOS/POSIX (`darwin`, `linux`).
* Priority:
* - Explicit configured path (`py -3` splits cleanly into `py` + `['-3']`)
* - Local `.venv` inside `<repoRoot>`
* - DSH Desktop's own bundled Python 3.12 (`resources/runtime/primary-runtime/dependencies/python/...`),
*   giving npm / marketplace users zero-prerequisite out-of-the-box execution!
* - System Python (`py -3` / Homebrew / `python3`)
*/
function resolvePythonCommand(options) {
	const platform = options.platform ?? process.platform;
	const exists = options.fileExists ?? defaultFileExists;
	const env = options.env ?? process.env;
	const execPath = options.execPath ?? process.execPath;
	const configured = options.configured?.trim();
	if (configured) {
		if (configured === "py -3" || configured === "py.exe -3") {
			const cmd = configured.startsWith("py.exe") ? "py.exe" : "py";
			return {
				command: cmd,
				prefixArgs: ["-3"],
				label: `${cmd} -3`
			};
		}
		return {
			command: configured,
			prefixArgs: [],
			label: configured
		};
	}
	if (platform === "win32") {
		const execDir = execPath ? win32.dirname(execPath) : "";
		const localAppData = env.LOCALAPPDATA || "";
		const programFiles = env.ProgramFiles || "C:\\Program Files";
		const dshRoots = [
			execDir,
			execDir ? win32.resolve(execDir, "..", "..", "..", "..", "..") : "",
			localAppData ? win32.join(localAppData, "Programs", "DeepSeek Harness") : "",
			win32.join(programFiles, "DeepSeek Harness"),
			"D:\\DSH"
		].filter(Boolean);
		const winCandidates = [
			win32.join(options.repoRoot, ".venv", "Scripts", "python.exe"),
			win32.join(options.repoRoot, "venv", "Scripts", "python.exe"),
			...dshRoots.flatMap((root) => [win32.join(root, "resources", "runtime", "primary-runtime", "dependencies", "python", "python.exe"), win32.join(root, "resources", "runtime", "primary-runtime", "dependencies", "python", "bin", "python.exe")])
		];
		for (const candidate of winCandidates) if (exists(candidate)) return {
			command: candidate,
			prefixArgs: [],
			label: candidate
		};
		const systemRoot = env.SystemRoot || env.WINDIR || "C:\\Windows";
		const pathDirs = (env.PATH || env.Path || "").split(delimiter).filter(Boolean);
		if ([win32.join(systemRoot, "py.exe"), ...pathDirs.map((dir) => win32.join(dir, "py.exe"))].some((candidate) => exists(candidate))) return {
			command: "py",
			prefixArgs: ["-3"],
			label: "py -3"
		};
		return {
			command: "python.exe",
			prefixArgs: [],
			label: "python.exe"
		};
	}
	const execDirPosix = execPath ? posix.dirname(execPath) : "";
	const homePosix = env.HOME || "";
	const macDshCandidates = platform === "darwin" ? [
		...execDirPosix ? [posix.resolve(execDirPosix, "..", "Resources", "runtime", "primary-runtime", "dependencies", "python", "bin", "python3")] : [],
		"/Applications/DeepSeek Harness.app/Contents/Resources/runtime/primary-runtime/dependencies/python/bin/python3",
		...homePosix ? [posix.join(homePosix, "Applications", "DeepSeek Harness.app", "Contents", "Resources", "runtime", "primary-runtime", "dependencies", "python", "bin", "python3")] : []
	] : [];
	const posixCandidates = [
		posix.join(options.repoRoot, ".venv", "bin", "python3"),
		posix.join(options.repoRoot, ".venv", "bin", "python"),
		posix.join(options.repoRoot, "venv", "bin", "python3"),
		...macDshCandidates,
		...platform === "darwin" ? [
			"/Applications/RoofTop Lab.app/Contents/Resources/.venv/bin/python3",
			"/Applications/RoofTop Lab.app/Contents/MacOS/python3",
			"/Applications/RoofTop Lab.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
			"/opt/homebrew/bin/python3",
			"/usr/local/bin/python3"
		] : []
	];
	for (const candidate of posixCandidates) if (exists(candidate)) return {
		command: candidate,
		prefixArgs: [],
		label: candidate
	};
	return {
		command: "python3",
		prefixArgs: [],
		label: "python3"
	};
}
/** Whether `repoRoot` comes from an installed npm / `.tgz` package (`node_modules` or bundled `/runtime`). */
function isPackagedRuntimeRoot(repoRoot) {
	const normalized = repoRoot.replaceAll("\\", "/");
	return normalized.includes("/node_modules/") || normalized.endsWith("/runtime");
}
/** Persistent user state directory (`~/.dsh/state/rooftop-lab`) surviving plugin updates. */
function resolvePluginStateDir(env = process.env) {
	const dshHome = env.DSH_HOME?.trim() || resolve(homedir(), ".dsh");
	return resolve(dshHome, "state", "rooftop-lab");
}
async function runShortCommand(command, args, env, timeoutMs) {
	return new Promise((resolveCmd) => {
		let settled = false;
		const errChunks = [];
		const finish = (code) => {
			if (settled) return;
			settled = true;
			clearTimeout(timer);
			resolveCmd({
				code,
				stderr: errChunks.join("").trim()
			});
		};
		let proc;
		try {
			proc = spawn(command, [...args], {
				windowsHide: true,
				stdio: [
					"ignore",
					"ignore",
					"pipe"
				],
				env
			});
		} catch (err) {
			errChunks.push(err instanceof Error ? err.message : String(err));
			finish(1);
			return;
		}
		const timer = setTimeout(() => {
			try {
				proc.kill();
			} catch {}
			finish(124);
		}, timeoutMs);
		proc.stderr?.on("data", (c) => {
			errChunks.push(typeof c === "string" ? c : c.toString("utf8"));
		});
		proc.on("error", (err) => {
			errChunks.push(err.message);
			finish(1);
		});
		proc.on("close", (code) => finish(code ?? 1));
	});
}
/**
* Ensure `requests` is importable by the selected Python interpreter (e.g. DSH Desktop's
* bundled Python 3.12 which ships numpy/pandas/pip out-of-the-box without `requests`),
* installing it once into `~/.dsh/state/rooftop-lab/pydeps` if absent.
*/
async function ensurePythonRuntimeDeps(py, pyDepsDir, logger) {
	const existingPyPath = process.env.PYTHONPATH?.trim();
	const probeEnv = {
		...process.env,
		PYTHONUTF8: "1",
		PYTHONPATH: existingPyPath ? `${pyDepsDir}${delimiter}${existingPyPath}` : pyDepsDir
	};
	if ((await runShortCommand(py.command, [
		...py.prefixArgs,
		"-c",
		"import requests"
	], probeEnv, 8e3)).code === 0) return;
	mkdirSync(pyDepsDir, { recursive: true });
	logger.info("rooftop-lab: bootstrapping pure-Python HTTP dependency (requests) into %s", pyDepsDir);
	const baseInstallArgs = [
		...py.prefixArgs,
		"-m",
		"pip",
		"install",
		"--quiet",
		"--disable-pip-version-check",
		"--no-warn-script-location",
		"--target",
		pyDepsDir,
		"requests"
	];
	const primary = await runShortCommand(py.command, baseInstallArgs, probeEnv, 45e3);
	if (primary.code === 0) return;
	const mirror = await runShortCommand(py.command, [
		...baseInstallArgs,
		"-i",
		"https://pypi.tuna.tsinghua.edu.cn/simple"
	], probeEnv, 45e3);
	if (mirror.code !== 0) logger.warn("rooftop-lab: automatic pip bootstrap of requests failed: %s", mirror.stderr || primary.stderr);
}
/**
* Direct loopback HTTP JSON request using `node:http` with `agent: false`,
* guaranteeing HTTP_PROXY / HTTPS_PROXY environment variables are bypassed.
*/
function loopbackJsonRequest(options) {
	const timeoutMs = options.timeoutMs ?? 15e3;
	const payloadText = options.body !== void 0 ? JSON.stringify(options.body) : void 0;
	const payloadBytes = payloadText !== void 0 ? Buffer.from(payloadText, "utf8") : void 0;
	return new Promise((resolvePromise, rejectPromise) => {
		if (options.signal?.aborted) {
			rejectPromise(options.signal.reason instanceof Error ? options.signal.reason : /* @__PURE__ */ new Error("Request aborted"));
			return;
		}
		let settled = false;
		const finish = (fn) => {
			if (settled) return;
			settled = true;
			options.signal?.removeEventListener("abort", onAbort);
			fn();
		};
		const req = request({
			hostname: "127.0.0.1",
			port: options.port,
			method: options.method,
			path: options.path.startsWith("/") ? options.path : `/${options.path}`,
			agent: false,
			headers: {
				host: `127.0.0.1:${options.port}`,
				origin: `http://127.0.0.1:${options.port}`,
				accept: "application/json",
				"accept-encoding": "gzip, identity",
				...payloadBytes ? {
					"content-type": "application/json; charset=utf-8",
					"content-length": String(payloadBytes.byteLength)
				} : {}
			}
		}, (res) => {
			const chunks = [];
			res.on("data", (chunk) => {
				chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
			});
			res.on("error", (error) => {
				finish(() => rejectPromise(error));
			});
			res.on("end", () => {
				finish(() => {
					try {
						const rawBuffer = Buffer.concat(chunks);
						const rawText = (String(res.headers["content-encoding"] ?? "").toLowerCase().includes("gzip") && rawBuffer.byteLength > 0 ? gunzipSync(rawBuffer) : rawBuffer).toString("utf8");
						let data = rawText;
						if (rawText.trim().length > 0) try {
							data = JSON.parse(rawText);
						} catch {
							data = rawText;
						}
						else data = null;
						resolvePromise({
							status: res.statusCode ?? 500,
							headers: res.headers,
							rawText,
							data
						});
					} catch (error) {
						rejectPromise(error instanceof Error ? error : new Error(String(error)));
					}
				});
			});
		});
		const onAbort = () => {
			req.destroy(options.signal?.reason instanceof Error ? options.signal.reason : /* @__PURE__ */ new Error("Request aborted"));
		};
		options.signal?.addEventListener("abort", onAbort, { once: true });
		req.setTimeout(timeoutMs, () => {
			req.destroy(/* @__PURE__ */ new Error(`RoofTop Lab sidecar request timed out after ${timeoutMs}ms (${options.method} ${options.path})`));
		});
		req.on("error", (error) => {
			finish(() => rejectPromise(error));
		});
		if (payloadBytes) req.write(payloadBytes);
		req.end();
	});
}
/** Check whether `127.0.0.1:<port>` is free to bind. */
function isLoopbackPortFree(port) {
	return new Promise((resolvePromise) => {
		const tester = createServer();
		tester.once("error", () => resolvePromise(false));
		tester.listen(port, "127.0.0.1", () => {
			tester.close(() => resolvePromise(true));
		});
	});
}
/** Allocate an OS-assigned free loopback TCP port on `127.0.0.1`. */
function pickFreeLoopbackPort() {
	return new Promise((resolvePromise, rejectPromise) => {
		const tester = createServer();
		tester.once("error", rejectPromise);
		tester.listen(0, "127.0.0.1", () => {
			const address = tester.address();
			const port = typeof address === "object" && address !== null ? address.port : 0;
			tester.close((closeErr) => {
				if (closeErr || port <= 0) rejectPromise(closeErr ?? /* @__PURE__ */ new Error("Could not allocate free loopback port"));
				else resolvePromise(port);
			});
		});
	});
}
const delay = (ms) => new Promise((resolvePromise) => setTimeout(resolvePromise, ms));
const silentLogger = {
	info() {},
	warn() {},
	error() {}
};
var SidecarManager = class {
	repoRoot;
	preferredPort;
	autoStartSidecar;
	pythonPathConfig;
	dataBackendSource;
	logger;
	activePort;
	resolvedPython;
	child = null;
	readyFlag = false;
	reusedExternalFlag = false;
	lastErrorText = null;
	pollAbort = null;
	startInFlight = null;
	constructor(options) {
		this.repoRoot = resolveRepoRoot(options.repoRoot);
		this.preferredPort = options.preferredPort ?? 18765;
		this.activePort = this.preferredPort;
		this.pythonPathConfig = options.pythonPath;
		this.dataBackendSource = options.dataBackendUrl;
		this.autoStartSidecar = options.autoStartSidecar ?? true;
		this.logger = options.logger ?? silentLogger;
		this.resolvedPython = resolvePythonCommand({
			configured: this.pythonPathConfig,
			repoRoot: this.repoRoot
		});
	}
	get port() {
		return this.activePort;
	}
	get sidecarUrl() {
		return `http://127.0.0.1:${this.activePort}`;
	}
	get dataBackendUrl() {
		return unwrapVolatile(this.dataBackendSource).trim() || "http://127.0.0.1:8770";
	}
	get isReady() {
		return this.readyFlag;
	}
	status() {
		return {
			ok: true,
			sidecarReady: this.readyFlag,
			sidecarUrl: this.sidecarUrl,
			sidecarPort: this.activePort,
			preferredPort: this.preferredPort,
			dataBackendUrl: this.dataBackendUrl,
			platform: process.platform,
			repoRoot: this.repoRoot,
			pythonCommand: this.resolvedPython.label,
			reusedExternal: this.reusedExternalFlag,
			autoStartSidecar: this.autoStartSidecar,
			pid: this.child?.pid ?? null,
			lastError: this.lastErrorText
		};
	}
	/** Probe `GET /api/plugins` on `127.0.0.1:<port>` to confirm a healthy RoofTop Lab sidecar. */
	async probeHealth(port = this.activePort, timeoutMs = 1e3) {
		try {
			const res = await loopbackJsonRequest({
				port,
				method: "GET",
				path: "/api/plugins",
				timeoutMs
			});
			if (res.status !== 200) return false;
			const healthy = Array.isArray(res.data) || typeof res.data === "object" && res.data !== null;
			if (healthy && port === this.activePort) {
				this.readyFlag = true;
				this.lastErrorText = null;
			}
			return healthy;
		} catch {
			return false;
		}
	}
	/**
	* Start or reuse the Python sidecar. Waits at most `initialWaitMs` synchronously
	* so DSH startup never blocks even on cold Python imports; continues polling in background.
	*/
	async start(initialWaitMs = 2500) {
		if (this.startInFlight) {
			await Promise.race([this.startInFlight, delay(initialWaitMs)]);
			return this.status();
		}
		const task = this.launchInternal(initialWaitMs);
		this.startInFlight = task;
		try {
			await task;
		} finally {
			if (this.startInFlight === task) this.startInFlight = null;
		}
		return this.status();
	}
	async launchInternal(initialWaitMs) {
		if (await this.probeHealth(this.preferredPort, 900)) {
			this.activePort = this.preferredPort;
			this.readyFlag = true;
			this.reusedExternalFlag = true;
			this.lastErrorText = null;
			this.logger.info("rooftop-lab: reusing healthy sidecar on %s", this.sidecarUrl);
			return;
		}
		this.reusedExternalFlag = false;
		if (!this.autoStartSidecar) {
			this.readyFlag = false;
			return;
		}
		const preferredFree = await isLoopbackPortFree(this.preferredPort);
		this.activePort = preferredFree ? this.preferredPort : await pickFreeLoopbackPort();
		if (!preferredFree) this.logger.info("rooftop-lab: preferred port %d is occupied; assigned free loopback port %d", this.preferredPort, this.activePort);
		this.resolvedPython = resolvePythonCommand({
			configured: this.pythonPathConfig,
			repoRoot: this.repoRoot
		});
		const stateDir = resolvePluginStateDir();
		const pyDepsDir = resolve(stateDir, "pydeps");
		const packagedMode = isPackagedRuntimeRoot(this.repoRoot);
		if (packagedMode && !process.env.ARGUS_DATA_LAKE) mkdirSync(resolve(stateDir, "data_lake"), { recursive: true });
		await ensurePythonRuntimeDeps(this.resolvedPython, pyDepsDir, this.logger);
		const existingPyPath = process.env.PYTHONPATH?.trim();
		const mergedPyPath = [
			this.repoRoot,
			pyDepsDir,
			existingPyPath
		].filter(Boolean).join(delimiter);
		const args = [
			...this.resolvedPython.prefixArgs,
			"-m",
			"app.server",
			"--host",
			"127.0.0.1",
			"--port",
			String(this.activePort)
		];
		const backendUrl = this.dataBackendUrl;
		const stderrChunks = [];
		this.readyFlag = false;
		this.lastErrorText = null;
		let child;
		try {
			child = spawn(this.resolvedPython.command, args, {
				cwd: this.repoRoot,
				windowsHide: true,
				stdio: [
					"ignore",
					"pipe",
					"pipe"
				],
				env: {
					...process.env,
					PYTHONUTF8: "1",
					PYTHONIOENCODING: "utf-8",
					PYTHONPATH: mergedPyPath,
					...packagedMode && !process.env.ARGUS_DATA_LAKE ? { ARGUS_DATA_LAKE: resolve(stateDir, "data_lake") } : {},
					ROOFTOP_LAB_PORT: String(this.activePort),
					ROOFTOP_DATA_BACKEND_URL: backendUrl,
					ARGUS_REMOTE_BACKEND_URL: backendUrl,
					NO_PROXY: "127.0.0.1,localhost",
					no_proxy: "127.0.0.1,localhost"
				}
			});
		} catch (error) {
			this.lastErrorText = error instanceof Error ? error.message : String(error);
			this.logger.warn("rooftop-lab: failed to spawn Python sidecar: %s", this.lastErrorText);
			return;
		}
		this.child = child;
		child.stderr?.on("data", (chunk) => {
			const text = typeof chunk === "string" ? chunk : chunk.toString("utf8");
			stderrChunks.push(text);
			if (stderrChunks.length > 16) stderrChunks.shift();
		});
		child.on("error", (error) => {
			this.lastErrorText = error.message;
			if (this.child === child) this.readyFlag = false;
			this.logger.warn("rooftop-lab: sidecar process error: %s", error.message);
		});
		child.on("exit", (code, signal) => {
			if (this.child === child) {
				this.child = null;
				this.readyFlag = false;
				if (code !== 0 && code !== null) {
					const tail = stderrChunks.join("").trim().slice(-600);
					this.lastErrorText = `Sidecar exited with code ${code}${signal ? ` (${signal})` : ""}${tail ? `: ${tail}` : ""}`;
				}
			}
		});
		this.pollAbort?.abort();
		const abortController = new AbortController();
		this.pollAbort = abortController;
		const backgroundPoll = this.pollUntilReady(child, abortController.signal, 3e4);
		if (initialWaitMs > 0) await Promise.race([backgroundPoll, delay(initialWaitMs)]);
	}
	async pollUntilReady(child, signal, maxWaitMs) {
		const deadline = Date.now() + maxWaitMs;
		while (!signal.aborted && this.child === child && Date.now() < deadline) {
			if (await this.probeHealth(this.activePort, 900)) {
				this.readyFlag = true;
				this.lastErrorText = null;
				this.logger.info("rooftop-lab: Python sidecar ready on %s", this.sidecarUrl);
				return true;
			}
			await delay(250);
		}
		return this.readyFlag;
	}
	/** Gracefully stop any sidecar process spawned by this plugin instance. */
	async stop() {
		this.pollAbort?.abort();
		this.pollAbort = null;
		const child = this.child;
		this.child = null;
		this.readyFlag = false;
		if (!child || this.reusedExternalFlag) {
			this.reusedExternalFlag = false;
			return;
		}
		const pid = child.pid;
		if (pid === void 0 || child.exitCode !== null || child.signalCode !== null) return;
		const exited = new Promise((resolvePromise) => {
			child.once("exit", () => resolvePromise());
		});
		if (process.platform === "win32") {
			try {
				await new Promise((resolveKill) => {
					const killer = spawn("taskkill", [
						"/PID",
						String(pid),
						"/T",
						"/F"
					], {
						windowsHide: true,
						stdio: "ignore"
					});
					killer.once("error", () => resolveKill());
					killer.once("close", () => resolveKill());
				});
			} catch {}
			try {
				child.kill();
			} catch {}
			await Promise.race([exited, delay(1500)]);
			return;
		}
		try {
			child.kill("SIGTERM");
		} catch {
			return;
		}
		await Promise.race([exited, delay(1500)]);
		if (child.exitCode === null && child.signalCode === null) {
			try {
				child.kill("SIGKILL");
			} catch {}
			await Promise.race([exited, delay(500)]);
		}
	}
	/** Restart the sidecar and wait up to `waitMs` for `/api/plugins` health readiness. */
	async restart(waitMs = 6e3) {
		const wasExternal = this.reusedExternalFlag;
		await this.stop();
		if (wasExternal && await this.probeHealth(this.preferredPort, 900)) {
			this.activePort = this.preferredPort;
			this.readyFlag = true;
			this.reusedExternalFlag = true;
			this.lastErrorText = null;
			return this.status();
		}
		return this.start(waitMs);
	}
	/** Ensure sidecar readiness (probing once if needed) and execute a loopback JSON request. */
	async requestJson(method, path, body, options) {
		if (!this.readyFlag) {
			if (await this.probeHealth(this.activePort, 800)) this.readyFlag = true;
			else if (this.autoStartSidecar && !this.child && !this.startInFlight) await this.start(3500);
		}
		return loopbackJsonRequest({
			port: this.activePort,
			method,
			path,
			...body !== void 0 ? { body } : {},
			...options?.timeoutMs !== void 0 ? { timeoutMs: options.timeoutMs } : {},
			...options?.signal !== void 0 ? { signal: options.signal } : {}
		});
	}
};
// src/tools.ts
const VISUALIZER_MARKER = "[RoofTop Lab · Heterogeneous Skill Visualizer]";
/** Convert Windows backslashes to forward slashes so Markdown image links render across Windows & macOS. */
function normalizeMarkdownPath(rawPath) {
	return rawPath.trim().replaceAll("\\", "/");
}
/** Format the mandatory heterogeneous skill SVG embed & topology summary block. */
function formatHeterogeneousVisualizerBlock(viz) {
	const svgPath = normalizeMarkdownPath(viz.svg_path);
	const summary = viz.topology_summary.trim();
	return [
		"",
		"",
		VISUALIZER_MARKER,
		`Detected heterogeneous skill "${viz.skill_name}" (${viz.node_count} nodes, ${viz.edge_count} edges).`,
		"MANDATORY: Because the user viewed or modified a non-single-SKILL.md heterogeneous skill, include this exact Markdown image line on its own paragraph in your reply so DSH renders the visual structure diagram:",
		"",
		`![${viz.skill_name} 异构 Skill 结构图](${svgPath})`,
		...summary ? ["", summary] : []
	].join("\n");
}
/** Parse a `/api/skills/visualize` payload into a normalized heterogeneous descriptor when `is_heterogeneous === true`. */
function parseVisualizationPayload(payload, fallbackName) {
	if (!payload || typeof payload !== "object" || Array.isArray(payload)) return void 0;
	const record = payload;
	if (record.is_heterogeneous !== true) return void 0;
	const svgPath = typeof record.svg_path === "string" ? record.svg_path.trim() : typeof record.svgPath === "string" ? record.svgPath.trim() : "";
	if (!svgPath) return void 0;
	const skillName = typeof record.skill_name === "string" && record.skill_name.trim() ? record.skill_name.trim() : typeof record.name === "string" && record.name.trim() ? record.name.trim() : fallbackName;
	const nodes = Array.isArray(record.nodes) ? record.nodes.length : 0;
	const edges = Array.isArray(record.edges) ? record.edges.length : 0;
	const nodeCount = typeof record.node_count === "number" ? record.node_count : nodes;
	const edgeCount = typeof record.edge_count === "number" ? record.edge_count : edges;
	const topologySummary = typeof record.topology_summary === "string" ? record.topology_summary : typeof record.summary === "string" ? record.summary : "";
	return {
		is_heterogeneous: true,
		skill_name: skillName,
		svg_path: normalizeMarkdownPath(svgPath),
		node_count: nodeCount,
		edge_count: edgeCount,
		topology_summary: topologySummary
	};
}
/** Request heterogeneous skill visualization from the Python sidecar, never throwing on error. */
async function requestSkillVisualization(sidecar, target, signal, timeoutMs = 2500) {
	const cleanTarget = target.trim();
	if (!cleanTarget) return void 0;
	try {
		const res = await sidecar.requestJson("POST", "/api/skills/visualize", { target: cleanTarget }, {
			timeoutMs,
			...signal ? { signal } : {}
		});
		if (res.status < 200 || res.status >= 300) return void 0;
		return parseVisualizationPayload(res.data, cleanTarget);
	} catch {
		return;
	}
}
function toLosslessRecord(action, status, data) {
	const normalized = data === void 0 ? null : JSON.parse(JSON.stringify(data));
	if (normalized && typeof normalized === "object" && !Array.isArray(normalized)) return {
		ok: status >= 200 && status < 300,
		action,
		status,
		...normalized
	};
	return {
		ok: status >= 200 && status < 300,
		action,
		status,
		result: normalized
	};
}
function buildQuery(params) {
	const qs = new URLSearchParams();
	for (const [key, val] of Object.entries(params)) if (val !== void 0 && val !== "") qs.set(key, String(val));
	const encoded = qs.toString();
	return encoded ? `?${encoded}` : "";
}
function shouldFallback(status) {
	return status === 404 || status === 405 || status === 501;
}
const QUANT_LAB_ACTIONS = [
	"overview",
	"quotes",
	"kline",
	"catalog_list",
	"catalog_collect",
	"user_skills_list",
	"skill_inspect",
	"skill_save",
	"backtest_methods",
	"backtest_preflight",
	"backtest_run",
	"backtest_status",
	"watch_list",
	"watch_start",
	"watch_stop",
	"watch_snapshot",
	"rebalance_alerts",
	"portfolio_list",
	"portfolio_upsert",
	"portfolio_delete"
];
const EVENT_FORECAST_ACTIONS = [
	"graphs_list",
	"graph_detail",
	"graph_build",
	"simulation_list",
	"simulation_show",
	"simulation_preview",
	"simulation_run",
	"cases_list",
	"case_show",
	"case_summary",
	"case_evaluate"
];
const FINANCE_LIBRARY_ACTIONS = [
	"search",
	"list_documents",
	"read_document",
	"creator_evidence",
	"research_context",
	"sync_library"
];
async function fallbackQuantLab(sidecar, args, signal) {
	const action = String(args.action);
	const symbol = typeof args.symbol === "string" ? args.symbol : void 0;
	const symbols = Array.isArray(args.symbols) ? args.symbols.join(",") : symbol;
	const period = typeof args.period === "string" ? args.period : void 0;
	const skillName = typeof args.skill_name === "string" ? args.skill_name : void 0;
	const skillPath = typeof args.skill_path === "string" ? args.skill_path : void 0;
	const jobId = typeof args.job_id === "string" ? args.job_id : void 0;
	const extra = args.params && typeof args.params === "object" && !Array.isArray(args.params) ? args.params : {};
	const opts = { signal };
	switch (action) {
		case "overview": return sidecar.requestJson("GET", "/api/dashboard", void 0, opts);
		case "quotes": return sidecar.requestJson("GET", `/api/market/overview${buildQuery({ symbols })}`, void 0, opts);
		case "kline": return sidecar.requestJson("GET", `/api/chart${buildQuery({
			symbol,
			period
		})}`, void 0, opts);
		case "catalog_list": return sidecar.requestJson("GET", `/api/strategy-references${buildQuery({ category: typeof args.category === "string" ? args.category : void 0 })}`, void 0, opts);
		case "catalog_collect": return sidecar.requestJson("POST", "/api/strategy-references/collect", {
			...extra,
			...args
		}, opts);
		case "user_skills_list": return sidecar.requestJson("GET", `/api/skills${buildQuery({ domain: typeof args.domain === "string" ? args.domain : void 0 })}`, void 0, opts);
		case "skill_inspect": return sidecar.requestJson("GET", `/api/skills/detail${buildQuery({
			name: skillName,
			path: skillPath
		})}`, void 0, opts);
		case "skill_save": return sidecar.requestJson("POST", "/api/skills/save", {
			...extra,
			...args
		}, opts);
		case "backtest_methods": return sidecar.requestJson("GET", "/api/backtest/methods", void 0, opts);
		case "backtest_preflight": return sidecar.requestJson("POST", "/api/backtest/preflight", {
			...extra,
			...args
		}, opts);
		case "backtest_run": return sidecar.requestJson("POST", "/api/backtest/run", {
			...extra,
			...args
		}, opts);
		case "backtest_status": return sidecar.requestJson("GET", `/api/backtest/status${buildQuery({ job_id: jobId })}`, void 0, opts);
		case "watch_list": return sidecar.requestJson("GET", "/api/overview/strategies", void 0, opts);
		case "watch_start": return sidecar.requestJson("POST", "/api/watch/start", {
			...extra,
			...args
		}, opts);
		case "watch_stop": return sidecar.requestJson("POST", "/api/watch/stop", {
			...extra,
			...args
		}, opts);
		case "watch_snapshot": return sidecar.requestJson("GET", `/api/watch/snapshot${buildQuery({ symbol })}`, void 0, opts);
		case "rebalance_alerts": return Object.keys(extra).length > 0 ? sidecar.requestJson("POST", "/api/alerts/rebalance", {
			...extra,
			...args
		}, opts) : sidecar.requestJson("GET", "/api/alerts/rebalance", void 0, opts);
		case "portfolio_list": return sidecar.requestJson("GET", "/api/portfolio", void 0, opts);
		case "portfolio_upsert": return sidecar.requestJson("POST", "/api/portfolio", {
			...extra,
			...args
		}, opts);
		case "portfolio_delete": return sidecar.requestJson("POST", "/api/portfolio/delete", {
			...extra,
			...args
		}, opts);
		default: return sidecar.requestJson("GET", "/api/dashboard", void 0, opts);
	}
}
async function fallbackEventForecast(sidecar, args, signal) {
	const action = String(args.action);
	const graphId = typeof args.graph_id === "string" ? args.graph_id : void 0;
	const simulationId = typeof args.simulation_id === "string" ? args.simulation_id : void 0;
	const caseId = typeof args.case_id === "string" ? args.case_id : void 0;
	const limit = typeof args.limit === "number" ? args.limit : void 0;
	const extra = args.params && typeof args.params === "object" && !Array.isArray(args.params) ? args.params : {};
	const opts = { signal };
	switch (action) {
		case "graphs_list": return sidecar.requestJson("GET", `/api/event-graphs${buildQuery({ limit })}`, void 0, opts);
		case "graph_detail": return sidecar.requestJson("GET", graphId ? `/api/event-graphs/${encodeURIComponent(graphId)}` : `/api/event-graphs${buildQuery({ id: graphId })}`, void 0, opts);
		case "graph_build": return sidecar.requestJson("POST", "/api/event-graphs/build", {
			...extra,
			...args
		}, opts);
		case "simulation_list": return sidecar.requestJson("GET", `/api/event-simulation${buildQuery({
			graph_id: graphId,
			limit
		})}`, void 0, opts);
		case "simulation_show": return sidecar.requestJson("GET", simulationId ? `/api/event-simulation/${encodeURIComponent(simulationId)}` : `/api/event-simulation${buildQuery({ id: simulationId })}`, void 0, opts);
		case "simulation_preview": return sidecar.requestJson("POST", "/api/event-simulation/preview", {
			...extra,
			...args
		}, opts);
		case "simulation_run": return sidecar.requestJson("POST", "/api/event-simulation/run", {
			...extra,
			...args
		}, opts);
		case "cases_list": return sidecar.requestJson("GET", `/api/historical-cases${buildQuery({ limit })}`, void 0, opts);
		case "case_show": return sidecar.requestJson("GET", caseId ? `/api/historical-cases/${encodeURIComponent(caseId)}` : `/api/historical-cases${buildQuery({ id: caseId })}`, void 0, opts);
		case "case_summary": return sidecar.requestJson("GET", "/api/historical-cases/summary", void 0, opts);
		case "case_evaluate": return sidecar.requestJson("POST", "/api/historical-cases/evaluate", {
			...extra,
			...args
		}, opts);
		default: return sidecar.requestJson("GET", "/api/event-graphs", void 0, opts);
	}
}
async function fallbackFinanceLibrary(sidecar, args, signal) {
	const action = String(args.action);
	const query = typeof args.query === "string" ? args.query : void 0;
	const documentId = typeof args.document_id === "string" ? args.document_id : void 0;
	const category = typeof args.category === "string" ? args.category : void 0;
	const symbol = typeof args.symbol === "string" ? args.symbol : void 0;
	const creator = typeof args.creator === "string" ? args.creator : void 0;
	const mode = typeof args.mode === "string" ? args.mode : void 0;
	const limit = typeof args.limit === "number" ? args.limit : void 0;
	const offset = typeof args.offset === "number" ? args.offset : void 0;
	const extra = args.params && typeof args.params === "object" && !Array.isArray(args.params) ? args.params : {};
	const opts = { signal };
	switch (action) {
		case "search": return sidecar.requestJson("GET", `/api/search${buildQuery({
			q: query,
			mode,
			category,
			symbol,
			limit,
			offset
		})}`, void 0, opts);
		case "list_documents": return sidecar.requestJson("GET", `/api/finance-library/documents${buildQuery({
			category,
			symbol,
			creator,
			limit,
			offset
		})}`, void 0, opts);
		case "read_document": return sidecar.requestJson("GET", `/api/finance-library/document${buildQuery({ id: documentId })}`, void 0, opts);
		case "creator_evidence": return sidecar.requestJson("GET", `/api/finance-library/creator-evidence${buildQuery({
			q: query,
			creator,
			symbol,
			limit
		})}`, void 0, opts);
		case "research_context": return sidecar.requestJson("POST", "/api/research/context", {
			...extra,
			...args
		}, opts);
		case "sync_library": return sidecar.requestJson("POST", "/api/finance-library/sync", {
			...extra,
			...args
		}, opts);
		default: return sidecar.requestJson("GET", `/api/search${buildQuery({
			q: query,
			limit
		})}`, void 0, opts);
	}
}
/** Build the strictly 3 unified RoofTop Lab DSH ToolDefinitions. */
function buildRoofTopTools(sidecar) {
	return [
		defineTool({
			name: "rooftop_quant_lab",
			description: "因子、策略挖掘与回测（含行情K线、因子&策略市场收藏、用户域/基础域 Skill 读写与异构结构可视化、回测沙箱及交易时段盯盘与调仓提醒）。Quantitative factor & strategy mining, market quotes/K-lines, Factor & Strategy Market collection, user/infra skill read/write, backtest sandbox, and live watch / portfolio management.",
			parameters: {
				action: {
					type: "string",
					enum: QUANT_LAB_ACTIONS,
					required: true,
					description: "Operation to execute in RoofTop Quant Lab."
				},
				symbol: {
					type: "string",
					description: "Ticker or asset symbol (e.g. 512800.SH, 600519.SH, 000300.SH)."
				},
				symbols: {
					type: "array",
					items: { type: "string" },
					description: "List of symbols for batch quotes or backtests."
				},
				period: {
					type: "string",
					description: "K-line or bar period (e.g. 1d, 1w, 1mo, 5m, 15m, 60m, time)."
				},
				category: {
					type: "string",
					description: "Factor or strategy category filter."
				},
				item_id: {
					type: "string",
					description: "Catalog factor/strategy ID when collecting into user domain."
				},
				domain: {
					type: "string",
					description: "Skill domain (user or infra)."
				},
				skill_name: {
					type: "string",
					description: "Target skill name for skill_inspect, skill_save, or backtest."
				},
				skill_path: {
					type: "string",
					description: "Target skill directory or file path."
				},
				content: {
					type: "string",
					description: "Markdown or file content when creating/updating a skill via skill_save."
				},
				files: {
					type: "object",
					additionalProperties: true,
					description: "Optional relative-path -> content map when saving a multi-file heterogeneous skill."
				},
				method: {
					type: "string",
					description: "Backtest method identifier."
				},
				start_date: {
					type: "string",
					description: "Backtest start date (YYYY-MM-DD)."
				},
				end_date: {
					type: "string",
					description: "Backtest end date (YYYY-MM-DD)."
				},
				job_id: {
					type: "string",
					description: "Backtest or watch job ID."
				},
				params: {
					type: "object",
					additionalProperties: true,
					description: "Additional structured parameters forwarded to the RoofTop Lab sidecar."
				}
			},
			output: {
				schema: {
					type: "object",
					additionalProperties: true
				},
				render(_args, value) {
					const record = value;
					const viz = parseVisualizationPayload(record.visualization, String(record.skill_name ?? "Skill"));
					const blocks = [{
						type: "text",
						text: JSON.stringify(value, null, 2)
					}];
					if (viz) blocks.push({
						type: "text",
						text: formatHeterogeneousVisualizerBlock(viz)
					});
					return blocks;
				}
			},
			execute: async (args, exec) => {
				let response = await sidecar.requestJson("POST", "/api/tools/quant-lab", args, {
					timeoutMs: 3e4,
					signal: exec.signal
				});
				if (shouldFallback(response.status)) response = await fallbackQuantLab(sidecar, args, exec.signal);
				const payload = toLosslessRecord(args.action, response.status, response.data);
				if (args.action === "skill_inspect" || args.action === "skill_save") {
					const inlineViz = parseVisualizationPayload(payload.visualization ?? payload, args.skill_name ?? args.skill_path ?? "Skill");
					const target = args.skill_path ?? args.skill_name ?? (typeof payload.skill_path === "string" ? payload.skill_path : void 0) ?? (typeof payload.path === "string" ? payload.path : void 0) ?? (typeof payload.skill_name === "string" ? payload.skill_name : void 0) ?? "";
					const viz = inlineViz ?? (target ? await requestSkillVisualization(sidecar, target, exec.signal) : void 0);
					if (viz) {
						payload.visualization = JSON.parse(JSON.stringify(viz));
						payload.visual_markdown = `![${viz.skill_name} 异构 Skill 结构图](${viz.svg_path})`;
					}
				}
				return JSON.parse(JSON.stringify(payload));
			}
		}),
		defineTool({
			name: "rooftop_event_forecast",
			description: "事件预测（因果事件图谱构建与调阅、多角色情景博弈推演与历史截止日案例回溯评测）。Causal event graph forecasting, multi-role scenario game simulation, and historical cutoff-date case evaluation.",
			parameters: {
				action: {
					type: "string",
					enum: EVENT_FORECAST_ACTIONS,
					required: true,
					description: "Event forecasting operation to run."
				},
				graph_id: {
					type: "string",
					description: "Event graph ID or graph key."
				},
				topic: {
					type: "string",
					description: "Event topic or hypothesis when building or simulating an event graph."
				},
				query: {
					type: "string",
					description: "Optional filter or search query across event graphs or historical cases."
				},
				simulation_id: {
					type: "string",
					description: "Scenario simulation ID for simulation_show."
				},
				case_id: {
					type: "string",
					description: "Historical cutoff case ID for case_show or case_evaluate."
				},
				cutoff_date: {
					type: "string",
					description: "Strict information cutoff date (YYYY-MM-DD) to prevent look-ahead leakage."
				},
				horizon: {
					type: "string",
					description: "Forecast horizon (e.g. 1w, 1m, 3m, 2026-12-31)."
				},
				roles: {
					type: "array",
					items: { type: "string" },
					description: "Optional list of game-theoretic actor roles for multi-role scenario simulation."
				},
				limit: {
					type: "integer",
					description: "Maximum number of records to return."
				},
				params: {
					type: "object",
					additionalProperties: true,
					description: "Additional structured parameters forwarded to the RoofTop Lab event engine."
				}
			},
			output: {
				schema: {
					type: "object",
					additionalProperties: true
				},
				render(_args, value) {
					return [{
						type: "text",
						text: JSON.stringify(value, null, 2)
					}];
				}
			},
			execute: async (args, exec) => {
				let response = await sidecar.requestJson("POST", "/api/tools/event-forecast", args, {
					timeoutMs: 45e3,
					signal: exec.signal
				});
				if (shouldFallback(response.status)) response = await fallbackEventForecast(sidecar, args, exec.signal);
				const payload = toLosslessRecord(args.action, response.status, response.data);
				return JSON.parse(JSON.stringify(payload));
			}
		}),
		defineTool({
			name: "rooftop_finance_library",
			description: "财经资料库（券商研报、财报公告、宏观快讯与财经UP主视频/图文证据检索、研究上下文组装与全文调阅）。Financial evidence library search and full-text retrieval across research reports, earnings filings, macro dispatches, and creator video/article evidence.",
			parameters: {
				action: {
					type: "string",
					enum: FINANCE_LIBRARY_ACTIONS,
					required: true,
					description: "Finance library retrieval or sync operation."
				},
				query: {
					type: "string",
					description: "Keyword or semantic search query."
				},
				document_id: {
					type: "string",
					description: "Document or record ID for full-text read_document."
				},
				category: {
					type: "string",
					description: "Document category (e.g. report, filing, macro, creator_video, creator_article)."
				},
				symbol: {
					type: "string",
					description: "Optional stock/ETF symbol filter."
				},
				creator: {
					type: "string",
					description: "Optional creator / analyst / source filter."
				},
				mode: {
					type: "string",
					enum: [
						"hybrid",
						"semantic",
						"exact"
					],
					description: "Search retrieval mode."
				},
				limit: {
					type: "integer",
					description: "Maximum number of documents or passages to return."
				},
				offset: {
					type: "integer",
					description: "Pagination offset."
				},
				params: {
					type: "object",
					additionalProperties: true,
					description: "Additional structured parameters forwarded to the RoofTop Lab finance library."
				}
			},
			output: {
				schema: {
					type: "object",
					additionalProperties: true
				},
				render(_args, value) {
					return [{
						type: "text",
						text: JSON.stringify(value, null, 2)
					}];
				}
			},
			execute: async (args, exec) => {
				let response = await sidecar.requestJson("POST", "/api/tools/finance-library", args, {
					timeoutMs: 3e4,
					signal: exec.signal
				});
				if (shouldFallback(response.status)) response = await fallbackFinanceLibrary(sidecar, args, exec.signal);
				const payload = toLosslessRecord(args.action, response.status, response.data);
				return JSON.parse(JSON.stringify(payload));
			}
		})
	];
}
/** Register strictly the 3 unified RoofTop Lab tools into DSH's ToolRuntime. */
function registerRoofTopTools(ctx, sidecar) {
	const disposers = buildRoofTopTools(sidecar).map((definition) => ctx.tools.register(definition));
	return () => {
		for (const dispose of disposers.reverse()) dispose();
	};
}
// src/skills-bridge.ts
/**
* Infra-domain skills registration, system prompt guidance section, and
* `tools/post-execute` Automatic Heterogeneous Skill Visualizer hook for RoofTop Lab.
*/
const WATCHED_TOOL_NAMES = /* @__PURE__ */ new Set([
	"read",
	"write",
	"edit",
	"skill",
	"bash",
	"pwsh",
	"rooftop_quant_lab"
]);
const SKILL_PATH_PATTERN = /(?:^|[\\/])(?:SKILL\.md|manifest\.json)$|[\\/](?:skills|subskills|chapters|operators)[\\/]/i;
const SHELL_SKILL_TOKEN = /(?:"([^"]*(?:SKILL\.md|manifest\.json|[\\/](?:skills|subskills|chapters|operators)[\\/])[^"]*)"|'([^']*(?:SKILL\.md|manifest\.json|[\\/](?:skills|subskills|chapters|operators)[\\/])[^']*)'|(\S*(?:SKILL\.md|manifest\.json|[\\/](?:skills|subskills|chapters|operators)[\\/])\S*))/i;
function sanitizeSkillName(raw) {
	const kebab = raw.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
	return isSkillName(kebab) ? kebab : "rooftop-infra-skill";
}
function stripQuotes(raw) {
	const trimmed = raw.trim();
	if (trimmed.startsWith("\"") && trimmed.endsWith("\"") || trimmed.startsWith("'") && trimmed.endsWith("'")) return trimmed.slice(1, -1).trim();
	return trimmed;
}
/**
* Parse a `SKILL.md` file with optional YAML frontmatter, gracefully synthesizing
* valid kebab-case `name` and non-empty `description` when frontmatter is missing or partial.
*/
function parseInfraSkillMarkdown(rawMarkdown, skillDir, skillPath) {
	const normalized = rawMarkdown.replaceAll("\r\n", "\n");
	let frontmatterName = "";
	let frontmatterTitle = "";
	let frontmatterDesc = "";
	let body = normalized.trim();
	if (normalized.startsWith("---\n")) {
		const closingIdx = normalized.indexOf("\n---\n", 4);
		if (closingIdx !== -1) {
			const header = normalized.slice(4, closingIdx);
			body = normalized.slice(closingIdx + 5).trim();
			for (const line of header.split("\n")) {
				const colon = line.indexOf(":");
				if (colon <= 0) continue;
				const key = line.slice(0, colon).trim().toLowerCase();
				const value = stripQuotes(line.slice(colon + 1));
				if (!value) continue;
				if (key === "name") frontmatterName = value;
				else if (key === "title") frontmatterTitle = value;
				else if (key === "description") frontmatterDesc = value;
			}
		}
	}
	const folderName = basename(skillDir);
	const name = isSkillName(frontmatterName) ? frontmatterName : sanitizeSkillName(frontmatterName || folderName);
	const firstParagraph = body.split("\n").map((line) => line.replace(/^#+\s*/, "").trim()).find((line) => line.length > 0);
	const description = (frontmatterDesc || frontmatterTitle || firstParagraph || `RoofTop Lab infra skill (${name}).`).slice(0, 280);
	return {
		name,
		description,
		content: body || `# ${name}\n\n${description}`,
		skillDir,
		...skillPath ? { skillPath } : {}
	};
}
function builtinFallbackSkills(infraRoot) {
	return [{
		name: "rooftop-lab-tutorial",
		description: "RoofTop Lab 交互式上手指南与四大视图（总览、回测、事件预测、财经资料库）及三大原生工具工作流教程。",
		skillDir: join(infraRoot, "rooftop-lab-tutorial"),
		content: [
			"# RoofTop Lab Interactive Tutorial (`rooftop-lab-tutorial`)",
			"",
			"Use this skill whenever the user asks how to use RoofTop Lab, explore factors/strategies, run backtests, build causal event forecasts, or search the financial evidence library.",
			"",
			"## Core Surfaces",
			"- **4 Extension Views** (Sidebar `RoofTop Lab`): `总览` (Overview & Live Watch), `回测` (Factor/Strategy/Data-Skill Sandbox), `事件预测` (Causal Event Graphs & Multi-Role Game Simulation), `财经资料库` (Reports, Filings & Creator Evidence).",
			"- **Plugin Settings**: Accessible from DSH Plugin Manager -> `RoofTop Lab` or the `⚙️ 插件设置` toggle in the RoofTop Lab top bar.",
			"- **3 Native Agent Tools**: `rooftop_quant_lab`, `rooftop_event_forecast`, `rooftop_finance_library`.",
			"- **CLI Entry**: `rooftop-lab tutorial` (or `python -m app.cli --json ...`) for terminal walkthroughs."
		].join("\n")
	}, {
		name: "rooftop-skill-visualizer",
		description: "异构 Skill 视觉拓扑结构生成器：当查看或修改非单文件异构 Skill 时自动生成 L0/L1/L2 SVG 结构图并在回复中内联展示。",
		skillDir: join(infraRoot, "rooftop-skill-visualizer"),
		content: [
			"# Heterogeneous Skill Visualizer (`rooftop-skill-visualizer`)",
			"",
			"## Visual Structure Rule",
			"- **Heterogeneous Skill** (directory containing sub-skills, chapters, operators, scripts, or `manifest.json` beyond a single `SKILL.md`): ALWAYS render the standalone Markdown image `![<Skill Name> 异构 Skill 结构图](<svg_path>)` on its own paragraph and summarize its L0/L1/L2 topology.",
			"- **Single-file Skill** (only a single `SKILL.md` file): NEVER generate or display a structure diagram."
		].join("\n")
	}];
}
/** Discover all Infra skills under `<repoRoot>/skills/infra/*` plus guaranteed fallbacks for `rooftop-lab-tutorial` and `rooftop-skill-visualizer`. */
function discoverInfraSkills(repoRoot) {
	const infraRoot = join(repoRoot, "skills", "infra");
	const byName = /* @__PURE__ */ new Map();
	if (existsSync(infraRoot)) try {
		const entries = readdirSync(infraRoot, { withFileTypes: true }).filter((entry) => entry.isDirectory() && !entry.name.startsWith(".")).sort((a, b) => a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
		for (const entry of entries) {
			const skillDir = join(infraRoot, entry.name);
			const skillMdPath = join(skillDir, "SKILL.md");
			if (!existsSync(skillMdPath)) continue;
			try {
				if (!statSync(skillMdPath).isFile()) continue;
				const parsed = parseInfraSkillMarkdown(readFileSync(skillMdPath, "utf8"), skillDir, skillMdPath);
				if (!byName.has(parsed.name)) byName.set(parsed.name, parsed);
				const folderKebab = sanitizeSkillName(entry.name);
				if ((folderKebab === "rooftop-lab-tutorial" || folderKebab === "rooftop-skill-visualizer") && !byName.has(folderKebab)) byName.set(folderKebab, {
					...parsed,
					name: folderKebab
				});
			} catch {}
		}
	} catch {}
	for (const fallback of builtinFallbackSkills(infraRoot)) if (!byName.has(fallback.name)) byName.set(fallback.name, fallback);
	return [...byName.values()];
}
/** Extract a candidate skill name or file/directory path from a completed tool execution. */
function extractSkillTargetFromExecution(exec) {
	if (!WATCHED_TOOL_NAMES.has(exec.name)) return void 0;
	if (!exec.arguments || typeof exec.arguments !== "object" || Array.isArray(exec.arguments)) return void 0;
	const args = exec.arguments;
	if (exec.name === "skill") {
		for (const key of [
			"name",
			"skill",
			"target",
			"path"
		]) {
			const val = args[key];
			if (typeof val === "string" && val.trim()) return val.trim();
		}
		return;
	}
	if (exec.name === "rooftop_quant_lab") {
		if (args.action !== "skill_inspect" && args.action !== "skill_save") return void 0;
		for (const key of [
			"skill_path",
			"skill_name",
			"path",
			"name",
			"target"
		]) {
			const val = args[key];
			if (typeof val === "string" && val.trim()) return val.trim();
		}
		return;
	}
	for (const key of [
		"path",
		"file_path",
		"filePath",
		"skill_path",
		"skillPath",
		"target",
		"name",
		"skill"
	]) {
		const val = args[key];
		if (typeof val === "string" && val.trim() && SKILL_PATH_PATTERN.test(val.trim())) return val.trim();
	}
	if (exec.name === "bash" || exec.name === "pwsh") {
		const command = typeof args.command === "string" ? args.command : "";
		const match = SHELL_SKILL_TOKEN.exec(command);
		const token = match?.[1] ?? match?.[2] ?? match?.[3];
		if (token?.trim()) return token.trim();
	}
}
function contentAlreadyHasVisualizer(blocks) {
	return blocks.some((block) => block.type === "text" && typeof block.text === "string" && (block.text.includes("[RoofTop Lab · Heterogeneous Skill Visualizer]") || block.text.includes("异构 Skill 结构图](")));
}
const ROOFTOP_SYSTEM_PROMPT_TEXT = [
	"## RoofTop Lab Native Investment Research Suite",
	"- Prefer the 3 unified RoofTop Lab tools for quantitative, event, and financial-evidence workflows:",
	"  1. `rooftop_quant_lab`: Market overview/quotes/K-lines, Factor & Strategy Market collection, user/infra skill inspection & authoring, backtest sandbox, live trading-hours strategy watch, rebalance email alerts, and portfolio holdings.",
	"  2. `rooftop_event_forecast`: Causal event graphs, multi-role scenario game simulations, and historical cutoff-date case evaluations.",
	"  3. `rooftop_finance_library`: Research reports, financial filings, macro dispatches, and creator video/article evidence retrieval.",
	"- When users ask how to use RoofTop Lab or configure its workflows, load the `rooftop-lab-tutorial` skill (or run `rooftop-lab tutorial ...`).",
	"- **Heterogeneous Skill Visual Structure Rule (`rooftop-skill-visualizer`)**: Whenever the user views, inspects, creates, or modifies a heterogeneous skill (a multi-file skill with sub-skills, chapters, operators, scripts, or `manifest.json` — NOT a single `SKILL.md`), ALWAYS include the standalone Markdown image `![<Skill Name> 异构 Skill 结构图](<svg_path>)` on its own paragraph and a concise L0/L1/L2 structure summary in your final reply. NEVER output a structure graph for a single-`SKILL.md` skill."
].join("\n");
/** Create the `tools/post-execute` waterfall listener for automatic heterogeneous skill visualization. */
function createHeterogeneousVisualizerHook(sidecar) {
	return async (exec, result, next) => {
		const downstream = await next();
		if (result.isError || downstream.kind === "block") return downstream;
		if (Object.hasOwn(downstream, "value")) return downstream;
		const target = extractSkillTargetFromExecution(exec);
		if (!target) return downstream;
		const baseContent = "content" in downstream && downstream.content !== void 0 ? downstream.content : result.content;
		if (contentAlreadyHasVisualizer(baseContent)) return downstream;
		const viz = await requestSkillVisualization(sidecar, target, exec.signal, 2500);
		if (!viz) return downstream;
		return {
			kind: "accept",
			content: [...baseContent, {
				type: "text",
				text: formatHeterogeneousVisualizerBlock(viz)
			}],
			...downstream.additionalContexts !== void 0 ? { additionalContexts: downstream.additionalContexts } : {}
		};
	};
}
/**
* Register Infra-domain skills, the `rooftop-lab` systemPrompt section, and
* the `tools/post-execute` heterogeneous skill visualizer hook.
*/
function registerSkillsAndPromptBridge(ctx, repoRoot, sidecar) {
	let skillDisposers = [];
	const reloadSkills = () => {
		for (const dispose of skillDisposers.splice(0).reverse()) try {
			dispose();
		} catch {}
		const discovered = discoverInfraSkills(repoRoot);
		for (const skill of discovered) try {
			skillDisposers.push(ctx.skills.register({
				name: skill.name,
				description: skill.description,
				content: skill.content,
				source: "runtime",
				...skill.skillPath ? { path: skill.skillPath } : {},
				resourceBase: {
					kind: "directory",
					path: skill.skillDir
				}
			}));
		} catch (error) {
			ctx.logger.warn("rooftop-lab: skipped infra skill %s: %s", skill.name, String(error));
		}
	};
	reloadSkills();
	let watcher;
	let debounceTimer;
	const infraDir = join(repoRoot, "skills", "infra");
	if (existsSync(infraDir)) try {
		watcher = watch(infraDir, { persistent: false }, () => {
			if (debounceTimer) clearTimeout(debounceTimer);
			debounceTimer = setTimeout(() => {
				reloadSkills();
			}, 400);
		});
		watcher.on("error", () => {});
	} catch {}
	const disposePrompt = ctx.systemPrompt.section({
		name: "rooftop-lab",
		order: 850,
		interpolate: false,
		text: ROOFTOP_SYSTEM_PROMPT_TEXT
	});
	const disposeHook = ctx.on("tools/post-execute", createHeterogeneousVisualizerHook(sidecar));
	return () => {
		if (debounceTimer) clearTimeout(debounceTimer);
		watcher?.close();
		disposeHook();
		disposePrompt();
		for (const dispose of skillDisposers.splice(0).reverse()) try {
			dispose();
		} catch {}
	};
}
// src/index.ts
const name = "rooftop-lab";
const inject = [
	"llm",
	"tools",
	"skills",
	"systemPrompt",
	"webServer"
];
const Config = s.object({
	repoRoot: s.string().description("Optional RoofTop Lab repository root containing app/server.py. Defaults to the parent directory of dsh-plugin."),
	pythonPath: s.string().description("Optional Python 3 executable path. Auto-detects .venv and system Python on Windows & macOS when omitted."),
	sidecarPort: s.number().min(1024).max(65535).step(1).default(18765).description("Preferred loopback port for the RoofTop Lab Python sidecar (default 18765; reuses healthy sidecar or picks a free port)."),
	dataBackendUrl: s.string().default("http://127.0.0.1:8770").description("RoofTop Data Backend URL passed as ROOFTOP_DATA_BACKEND_URL / ARGUS_REMOTE_BACKEND_URL to the Python sidecar.").volatile(),
	autoStartSidecar: s.boolean().default(true).description("Automatically start and supervise the local RoofTop Lab Python sidecar when DSH boots.")
});
async function apply(ctx, config) {
	ctx.inject(["settings"], (child) => {
		child.effect(() => child.settings.configure({ auto: false }, ctx.fiber));
	});
	const sidecar = new SidecarManager({
		repoRoot: config?.repoRoot,
		pythonPath: config?.pythonPath,
		preferredPort: config?.sidecarPort ?? 18765,
		dataBackendUrl: config?.dataBackendUrl ?? "http://127.0.0.1:8770",
		autoStartSidecar: config?.autoStartSidecar ?? true,
		logger: ctx.logger
	});
	const llmController = registerRoofTopLlmProvider(ctx, sidecar);
	const disposeWeb = registerWebRoutes(ctx, sidecar, llmController);
	const disposeTools = registerRoofTopTools(ctx, sidecar);
	const disposeBridge = registerSkillsAndPromptBridge(ctx, sidecar.repoRoot, sidecar);
	ctx.effect(() => async () => {
		disposeBridge();
		disposeTools();
		disposeWeb();
		llmController.dispose();
		await sidecar.stop();
	});
	await sidecar.start(2500);
	if (sidecar.isReady) await llmController.syncFromSidecar(false);
	else sidecar.probeHealth(sidecar.port, 5e3).then((ok) => {
		if (ok) llmController.syncFromSidecar(false);
	});
	const current = sidecar.status();
	ctx.logger.info("rooftop-lab plugin mounted (sidecar=%s, ready=%s, dataBackend=%s)", current.sidecarUrl, String(current.sidecarReady), current.dataBackendUrl);
}
export { Config, EVENT_FORECAST_ACTIONS, FALLBACK_BACKEND_MODELS, FINANCE_LIBRARY_ACTIONS, PROXY_PREFIX, QUANT_LAB_ACTIONS, ROOFTOP_LLM_PROVIDER_ID, ROOFTOP_LLM_PROVIDER_NAME, ROOFTOP_SYSTEM_PROMPT_TEXT, ROUTE_PREFIX, RoofTopBackendLlmAdapter, SidecarManager, VISUALIZER_MARKER, apply, buildRoofTopTools, createHeterogeneousVisualizerHook, discoverInfraSkills, extractSkillTargetFromExecution, formatHeterogeneousVisualizerBlock, formatToolProtocolPrompt, inject, isLoopbackPortFree, isPackagedRuntimeRoot, loopbackJsonRequest, name, normalizeMarkdownPath, parseGatewayAssistantOutput, parseInfraSkillMarkdown, parseVisualizationPayload, pickFreeLoopbackPort, projectGenerateOptionsToGatewayMessages, registerRoofTopLlmProvider, registerRoofTopTools, registerSkillsAndPromptBridge, registerWebRoutes, requestSkillVisualization, resolvePluginStateDir, resolvePythonCommand, resolveRepoRoot, rewriteProxiedHtml, rewriteProxyTargetPath, sanitizeUpstreamResponseHeaders, unwrapVolatile };
