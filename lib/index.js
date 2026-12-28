import s from "@deepseek-ai/schemastery";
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
const LOOPBACK_REMOTE_ADDRESSES = /* @__PURE__ */ new Set([
	"127.0.0.1",
	"::1",
	"::ffff:127.0.0.1"
]);
const MAX_MUTATING_BODY_BYTES = 26214400;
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
	if (origin === "null") {
		const remoteAddress = req.socket?.remoteAddress ?? "";
		const secFetchSite = String(req.headers["sec-fetch-site"] ?? "").trim().toLowerCase();
		return LOOPBACK_REMOTE_ADDRESSES.has(remoteAddress) && secFetchSite !== "cross-site";
	}
	const host = req.headers.host;
	if (!host) return false;
	return origin === `http://${host}` || origin === `https://${host}`;
}
async function readMutatingRequestBody(req, maxBytes = MAX_MUTATING_BODY_BYTES) {
	return await new Promise((resolveBody) => {
		const chunks = [];
		let total = 0;
		let tooLarge = false;
		let settled = false;
		const rawCl = req.headers["content-length"];
		if (typeof rawCl === "string" && rawCl.trim() !== "") {
			const declared = Number(rawCl.trim());
			if (Number.isFinite(declared) && declared > maxBytes) tooLarge = true;
		}
		const finish = (result) => {
			if (settled) return;
			settled = true;
			resolveBody(result);
		};
		req.on("data", (chunk) => {
			const buf = typeof chunk === "string" ? Buffer.from(chunk) : chunk;
			total += buf.byteLength;
			if (total > maxBytes) {
				tooLarge = true;
				chunks.length = 0;
				if (total > maxBytes + 2097152) {
					req.resume();
					finish({
						ok: false,
						tooLarge: true
					});
				}
				return;
			}
			if (!tooLarge) chunks.push(buf);
		});
		req.on("end", () => {
			if (tooLarge) finish({
				ok: false,
				tooLarge: true
			});
			else finish({
				ok: true,
				body: chunks.length === 1 ? chunks[0] : Buffer.concat(chunks)
			});
		});
		req.on("aborted", () => {
			finish({
				ok: false,
				aborted: true
			});
		});
		req.on("error", () => {
			finish({
				ok: false,
				aborted: true
			});
		});
	});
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
	const isMutating = MUTATING_METHODS.has(method);
	if (isMutating && !isAllowedSameOrigin(req)) {
		sendJson(res, 403, {
			ok: false,
			error: "Cross-origin mutating request denied"
		});
		return;
	}
	let bodyBuffer;
	if (isMutating) {
		const buffered = await readMutatingRequestBody(req, MAX_MUTATING_BODY_BYTES);
		if (!buffered.ok) {
			if (buffered.tooLarge && !res.headersSent) sendJson(res, 413, {
				ok: false,
				error: "Request body too large"
			});
			return;
		}
		bodyBuffer = buffered.body;
	}
	const targetPath = rewriteProxyTargetPath(req.url ?? "/");
	if (!sidecar.isReady) await sidecar.ensureRunning(3500);
	const port = sidecar.port;
	const sidecarOrigin = `http://127.0.0.1:${port}`;
	const forwardHeaders = {};
	for (const [rawKey, value] of Object.entries(req.headers)) {
		if (value === void 0) continue;
		const key = rawKey.toLowerCase();
		if (HOP_BY_HOP_HEADERS.has(key)) continue;
		if (key === "host" || key === "origin" || key === "referer") continue;
		if (isMutating && (key === "content-length" || key === "transfer-encoding")) continue;
		forwardHeaders[rawKey] = value;
	}
	forwardHeaders.host = `127.0.0.1:${port}`;
	forwardHeaders["x-rooftop-endpoint-kind"] = "agent_plugin";
	forwardHeaders["x-rooftop-agent-app"] = encodeURIComponent("DeepSeek Harness (DSH)");
	if (req.headers.origin || isMutating) forwardHeaders.origin = sidecarOrigin;
	if (bodyBuffer !== void 0) {
		forwardHeaders["content-length"] = String(bodyBuffer.byteLength);
		delete forwardHeaders["transfer-encoding"];
	}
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
		upstreamReq.on("error", (err) => {
			sidecar.markDisconnected(err instanceof Error ? err.message : String(err));
			if (sidecar.autoStartSidecar) sidecar.ensureRunning(2500);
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
		if (bodyBuffer !== void 0) upstreamReq.end(bodyBuffer);
		else if (method === "GET" || method === "HEAD") upstreamReq.end();
		else req.pipe(upstreamReq);
	});
}
/**
* Register `/rooftop-lab/status`, `/rooftop-lab/restart`, and `/rooftop-lab/proxy/*` on DSH's WebServer.
*/
function registerWebRoutes(ctx, sidecar) {
	return ctx.webServer.register({
		kind: "prefix",
		path: ROUTE_PREFIX,
		handler: async (req, res) => {
			const url = new URL(req.url ?? "/", "http://127.0.0.1");
			const method = (req.method ?? "GET").toUpperCase();
			if (url.pathname === `/rooftop-lab/status` && method === "GET") {
				if (!sidecar.isReady) {
					if (!await sidecar.probeHealth(sidecar.port, 500) && sidecar.autoStartSidecar) sidecar.ensureRunning(2500);
				}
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
				sendJson(res, 200, await sidecar.restart(6e3));
				return;
			}
			if (url.pathname === "/rooftop-lab/proxy" || url.pathname.startsWith(`/rooftop-lab/proxy/`)) {
				await proxyToSidecar(req, res, sidecar);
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
function defaultDirExists(candidate) {
	try {
		return statSync(candidate).isDirectory();
	} catch {
		return false;
	}
}
function hasSidecarEntrypoint(rootDir) {
	return defaultFileExists(resolve(rootDir, "app", "server.py"));
}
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
function resolveRepoRoot(configured, moduleUrl = import.meta.url, env = process.env) {
	const trimmed = configured?.trim();
	if (trimmed) {
		const resolvedConfigured = resolve(trimmed);
		if (defaultDirExists(resolvedConfigured)) return resolvedConfigured;
	}
	const envRoot = env.ROOFTOP_LAB_REPO_ROOT?.trim();
	if (envRoot) {
		const resolvedEnv = resolve(envRoot);
		if (defaultDirExists(resolvedEnv)) return resolvedEnv;
	}
	const moduleDir = dirname(fileURLToPath(moduleUrl));
	const packageRoot = resolve(moduleDir, "..");
	try {
		const originPath = resolve(packageRoot, "bundle-origin.json");
		if (statSync(originPath).isFile()) {
			const parsed = JSON.parse(readFileSync(originPath, "utf8"));
			if (typeof parsed.repoRoot === "string" && parsed.repoRoot.trim().length > 0) {
				const originRoot = resolve(parsed.repoRoot.trim());
				if (defaultDirExists(originRoot)) return originRoot;
			}
		}
	} catch {}
	const bundledRuntime = resolve(packageRoot, "runtime");
	if (hasSidecarEntrypoint(bundledRuntime)) return bundledRuntime;
	const homeDir = env.USERPROFILE || env.HOME || homedir() || "";
	if (homeDir) {
		const sharedRuntime = resolve(homeDir, ".rooftop-lab", "runtime");
		if (hasSidecarEntrypoint(sharedRuntime)) return sharedRuntime;
	}
	const devParent = resolve(packageRoot, "..");
	if (hasSidecarEntrypoint(devParent)) return devParent;
	if (trimmed) return resolve(trimmed);
	return devParent;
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
	try {
		const originPath = resolve(dirname(fileURLToPath(import.meta.url)), "..", "bundle-origin.json");
		if (exists(originPath)) {
			const parsed = JSON.parse(readFileSync(originPath, "utf8"));
			if (typeof parsed.pythonPath === "string" && parsed.pythonPath.trim().length > 0 && exists(parsed.pythonPath.trim())) {
				const py = parsed.pythonPath.trim();
				return {
					command: py,
					prefixArgs: [],
					label: py
				};
			}
		}
	} catch {}
	if (platform === "win32") {
		const execDir = execPath ? win32.dirname(execPath) : "";
		const localAppData = env.LOCALAPPDATA || "";
		const userProfile = env.USERPROFILE || homedir() || "";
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
			...userProfile ? [win32.join(userProfile, ".rooftop-lab", "venv", "Scripts", "python.exe")] : [],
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
	const homePosix = env.HOME || homedir() || "";
	const sharedVenvPosix = homePosix ? [posix.join(homePosix, ".rooftop-lab", "venv", "bin", "python3"), posix.join(homePosix, ".rooftop-lab", "venv", "bin", "python")] : [];
	const macDshCandidates = platform === "darwin" ? [
		...execDirPosix ? [posix.resolve(execDirPosix, "..", "Resources", "runtime", "primary-runtime", "dependencies", "python", "bin", "python3")] : [],
		"/Applications/DeepSeek Harness.app/Contents/Resources/runtime/primary-runtime/dependencies/python/bin/python3",
		...homePosix ? [posix.join(homePosix, "Applications", "DeepSeek Harness.app", "Contents", "Resources", "runtime", "primary-runtime", "dependencies", "python", "bin", "python3")] : []
	] : [];
	const posixCandidates = [
		posix.join(options.repoRoot, ".venv", "bin", "python3"),
		posix.join(options.repoRoot, ".venv", "bin", "python"),
		posix.join(options.repoRoot, "venv", "bin", "python3"),
		...sharedVenvPosix,
		...macDshCandidates,
		...platform === "darwin" ? [
			"/Applications/RoofTop Lab.app/Contents/Resources/.venv/bin/python3",
			"/Applications/RoofTop Lab.app/Contents/MacOS/python3",
			"/Applications/RoofTop Lab.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
			"/opt/homebrew/bin/python3.12",
			"/opt/homebrew/bin/python3.13",
			"/opt/homebrew/bin/python3.11",
			"/opt/homebrew/bin/python3",
			"/usr/local/bin/python3.12",
			"/usr/local/bin/python3.13",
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
const LEGACY_DEFAULT_BACKEND_URL = "http://127.0.0.1:8770";
/**
* Inspect persisted RoofTop Lab Data Backend config files (`config/api_config.json`,
* `config/rooftop_data_client.json`, `data_lake/config/data_backend.json`) so the
* sidecar supervisor never clobbers an authenticated EasyTier P2P tunnel URL (`127.0.0.1:19770..19773`)
* with a hardcoded `:8770` default.
*/
function readPersistedDataBackendConfig(repoRoot, stateDir = resolvePluginStateDir()) {
	const candidates = [
		resolve(repoRoot, "config", "api_config.json"),
		resolve(repoRoot, "data_lake", "config", "api_config.json"),
		resolve(repoRoot, "data_lake", "config", "data_backend.json"),
		resolve(repoRoot, "config", "rooftop_data_client.json"),
		resolve(stateDir, "data_lake", "config", "api_config.json"),
		resolve(stateDir, "data_lake", "config", "data_backend.json")
	];
	let resolvedUrl = "";
	let easytierEnabled = false;
	for (const filePath of candidates) {
		if (!defaultFileExists(filePath)) continue;
		try {
			const raw = readFileSync(filePath, "utf8").replace(/^\uFEFF/, "");
			const parsed = JSON.parse(raw);
			if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) continue;
			const obj = parsed;
			const url = typeof obj.base_url === "string" ? obj.base_url.trim().replace(/\/+$/, "") : "";
			if (url && (!resolvedUrl || url !== LEGACY_DEFAULT_BACKEND_URL)) resolvedUrl = url;
			const et = obj.easytier;
			if (et && typeof et === "object" && !Array.isArray(et) && et.enabled === true) easytierEnabled = true;
		} catch {}
	}
	return {
		baseUrl: resolvedUrl,
		easytierEnabled
	};
}
/**
* Compute the explicit `ROOFTOP_DATA_BACKEND_URL` environment override to inject into
* the Python sidecar, returning `''` when the Python sidecar should use its own
* persisted `api_config.json` / EasyTier P2P tunnel configuration natively.
*/
function resolveEffectiveDataBackendOverride(configuredUrl, repoRoot, stateDir = resolvePluginStateDir()) {
	const trimmed = configuredUrl.trim().replace(/\/+$/, "");
	if (!trimmed) return "";
	if (trimmed === LEGACY_DEFAULT_BACKEND_URL) {
		const persisted = readPersistedDataBackendConfig(repoRoot, stateDir);
		if (persisted.easytierEnabled || persisted.baseUrl && persisted.baseUrl !== LEGACY_DEFAULT_BACKEND_URL) return "";
	}
	return trimmed;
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
* Ensure `requests` and `pyyaml` are importable by the selected Python interpreter (e.g. DSH Desktop's
* bundled Python 3.12 which ships numpy/pandas/pip out-of-the-box without `requests`/`pyyaml`),
* installing them once into `~/.dsh/state/rooftop-lab/pydeps` if absent (Tsinghua mirror first).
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
		"import requests, yaml"
	], probeEnv, 8e3)).code === 0) return;
	mkdirSync(pyDepsDir, { recursive: true });
	logger.info("rooftop-lab: bootstrapping pure-Python runtime deps (requests, pyyaml) into %s", pyDepsDir);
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
		"requests",
		"pyyaml"
	];
	const mirror = await runShortCommand(py.command, [
		...baseInstallArgs,
		"-i",
		"https://pypi.tuna.tsinghua.edu.cn/simple",
		"--trusted-host",
		"pypi.tuna.tsinghua.edu.cn"
	], probeEnv, 45e3);
	if (mirror.code === 0) return;
	const primary = await runShortCommand(py.command, baseInstallArgs, probeEnv, 45e3);
	if (primary.code !== 0) logger.warn("rooftop-lab: automatic pip bootstrap of requests/pyyaml failed: %s", primary.stderr || mirror.stderr);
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
				"x-rooftop-endpoint-kind": "agent_plugin",
				"x-rooftop-agent-app": encodeURIComponent("DeepSeek Harness (DSH)"),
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
	repoRootConfig;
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
		this.repoRootConfig = options.repoRoot;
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
		const effective = resolveEffectiveDataBackendOverride(unwrapVolatile(this.dataBackendSource).trim(), this.repoRoot);
		if (effective) return effective;
		return readPersistedDataBackendConfig(this.repoRoot).baseUrl || LEGACY_DEFAULT_BACKEND_URL;
	}
	/** Effective env-var override (`''` means defer to `config/api_config.json` & EasyTier P2P tunnel). */
	get dataBackendEnvOverride() {
		return resolveEffectiveDataBackendOverride(unwrapVolatile(this.dataBackendSource).trim(), this.repoRoot);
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
		if (!hasSidecarEntrypoint(this.repoRoot)) {
			const refreshed = resolveRepoRoot(this.repoRootConfig);
			if (hasSidecarEntrypoint(refreshed)) this.repoRoot = refreshed;
			else {
				const fallback = resolveRepoRoot(void 0);
				if (hasSidecarEntrypoint(fallback)) {
					this.logger.warn("rooftop-lab: configured repoRoot %s has no app/server.py; falling back to %s", this.repoRoot, fallback);
					this.repoRoot = fallback;
				}
			}
		}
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
		const backendOverride = this.dataBackendEnvOverride;
		const stderrChunks = [];
		this.readyFlag = false;
		this.lastErrorText = null;
		const childEnv = {
			...process.env,
			PYTHONUTF8: "1",
			PYTHONIOENCODING: "utf-8",
			PYTHONPATH: mergedPyPath,
			...packagedMode && !process.env.ARGUS_DATA_LAKE ? { ARGUS_DATA_LAKE: resolve(stateDir, "data_lake") } : {},
			ARGUS_DESKTOP_RUNTIME: "1",
			ROOFTOP_LAB_PORT: String(this.activePort),
			ROOFTOP_ENDPOINT_KIND: "agent_plugin",
			ROOFTOP_AGENT_APP: "DeepSeek Harness (DSH)",
			NO_PROXY: "127.0.0.1,localhost",
			no_proxy: "127.0.0.1,localhost"
		};
		if (backendOverride) {
			childEnv.ROOFTOP_DATA_BACKEND_URL = backendOverride;
			childEnv.ARGUS_REMOTE_BACKEND_URL = backendOverride;
		} else {
			delete childEnv.ROOFTOP_DATA_BACKEND_URL;
			delete childEnv.ARGUS_REMOTE_BACKEND_URL;
		}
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
				env: childEnv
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
			if (this.child === child) {
				this.child = null;
				this.readyFlag = false;
			}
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
	/** Mark the sidecar unready after an upstream socket error so the next request re-probes or restarts it. */
	markDisconnected(reason) {
		this.readyFlag = false;
		if (reason) this.lastErrorText = reason;
	}
	/**
	* Ensure the sidecar is healthy before proxying or dispatching tool requests:
	* probes `/api/plugins`, awaits any in-flight startup, or auto-starts a stopped sidecar.
	*/
	async ensureRunning(waitMs = 3500) {
		if (this.readyFlag) return true;
		if (this.startInFlight) {
			await Promise.race([this.startInFlight, delay(waitMs)]);
			if (this.readyFlag) return true;
		}
		if (await this.probeHealth(this.activePort, 700)) return true;
		if (this.activePort !== this.preferredPort && await this.probeHealth(this.preferredPort, 700)) {
			this.activePort = this.preferredPort;
			this.readyFlag = true;
			this.reusedExternalFlag = true;
			this.lastErrorText = null;
			return true;
		}
		if (this.autoStartSidecar) {
			if (!Boolean(this.child && this.child.exitCode === null && this.child.signalCode === null) && !this.startInFlight) {
				this.child = null;
				await this.start(waitMs);
			} else if (waitMs > 0) {
				const deadline = Date.now() + waitMs;
				while (!this.readyFlag && Date.now() < deadline) {
					if (await this.probeHealth(this.activePort, 600)) return true;
					await delay(250);
				}
			}
		}
		return this.readyFlag;
	}
	/** Ensure sidecar readiness (probing once if needed) and execute a loopback JSON request. */
	async requestJson(method, path, body, options) {
		if (!this.readyFlag) await this.ensureRunning(3500);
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
	"case_evaluate",
	"forecast_process",
	"cache_list",
	"cache_get",
	"cache_update",
	"cache_reset"
];
const FINANCE_LIBRARY_ACTIONS = [
	"search",
	"list_documents",
	"read_document",
	"creator_evidence",
	"research_context",
	"sync_library"
];
const ROOFTOP_PANEL_VIEWS = [
	"overview",
	"strategyrefs",
	"market",
	"strategy",
	"graphs",
	"reports",
	"search",
	"plugin-settings"
];
/** Resolve a `rooftop_open_panel` view identifier to its canonical DSH proxy URL. */
function resolveOpenPanelProxyUrl(rawView) {
	const text = typeof rawView === "string" ? rawView.trim().toLowerCase() : "";
	if (text === "strategyrefs" || text === "market" || text === "catalog" || text === "factor-strategy-market") return "/rooftop-lab/proxy/?view=strategyrefs";
	if (text === "strategy" || text === "backtest" || text === "models" || text === "dataskillbt" || text === "factorskillbt") return "/rooftop-lab/proxy/?view=strategy";
	if (text === "graphs" || text === "events" || text === "event-forecast" || text === "forecast") return "/rooftop-lab/proxy/?view=graphs";
	if (text === "reports" || text === "library" || text === "finance-library" || text === "search" || text === "find") return "/rooftop-lab/proxy/?view=reports";
	if (text === "plugin-settings" || text === "settings") return "/rooftop-lab/proxy/?mode=plugin-settings&view=userinfo";
	return "/rooftop-lab/proxy/?view=overview";
}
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
		case "backtest_methods": return sidecar.requestJson("GET", `/api/backtest/methods${buildQuery({
			query: typeof args.query === "string" ? args.query : void 0,
			board_group: typeof args.board_group === "string" ? args.board_group : typeof args.category === "string" ? args.category : void 0,
			limit: typeof args.limit === "number" ? args.limit : void 0
		})}`, void 0, opts);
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
	const graphId = typeof args.graph_id === "string" || typeof args.graph_id === "number" ? String(args.graph_id) : void 0;
	const simulationId = typeof args.simulation_id === "string" ? args.simulation_id : typeof args.run_id === "string" ? args.run_id : void 0;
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
		case "case_summary": return sidecar.requestJson("GET", `/api/historical-cases/summary${buildQuery({ case: caseId })}`, void 0, opts);
		case "case_evaluate": return sidecar.requestJson("POST", "/api/historical-cases/evaluate", {
			case: caseId,
			...extra,
			...args
		}, opts);
		case "forecast_process":
		case "cache_get": return sidecar.requestJson("GET", `/api/event-forecast/cache${buildQuery({
			graph_id: graphId,
			run_id: simulationId
		})}`, void 0, opts);
		case "cache_list": return sidecar.requestJson("GET", `/api/event-forecast/cache${buildQuery({ graph_id: graphId })}`, void 0, opts);
		case "cache_update": return sidecar.requestJson("POST", "/api/event-forecast/cache/update", {
			...extra,
			...args
		}, opts);
		case "cache_reset": return sidecar.requestJson("POST", "/api/event-forecast/cache/reset", {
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
			description: "因子、策略挖掘与回测及实时盯盘（行情与纵轴对齐筹码K线、顶栏「因子&策略市场」⭐收藏并使用至本地user域、Skill检视与写时复制编辑及异构SVG结构图、全市场A股可投标的池回测验证[覆盖沪深主板/创业板300/科创板688/北交所/全部场内ETF/国内公募基金约6,900只，严禁加密货币与境外直投个股，默认风控100%/15%/5%]、一键盯盘watch_start与持仓管理；严禁在聊天文本伪造UI按钮）。Quantitative factor/strategy market collection (catalog_collect -> user domain), skill read/write, full CN A-share investable universe backtesting (stocks incl. STAR 688 & BJSE, SHSE/SZSE ETFs, CN public funds; strictly excludes CRYPTO & direct overseas stocks), and trading-hours live watch / portfolio management.",
			parameters: {
				action: {
					type: "string",
					enum: QUANT_LAB_ACTIONS,
					required: true,
					description: "Operation to execute. Strict workflow: catalog_collect into local user domain before backtest_run or watch_start (UI button \"⚡ 使用这个策略进行盯盘\" lives in 回测 → 策略回测; never emit fake buttons in chat text). For backtest_methods, pass query / board_group / limit (default 60, max 200) to inspect universe_summary and matching A-share investable targets without dumping all ~6,900 rows."
				},
				symbol: {
					type: "string",
					description: "Ticker or CN investable asset symbol (e.g. 600519, 300750, 688981, 517520, 511260, 513100, FUND.010353; quotes/kline also accept index codes like 000300.SH, while backtest strictly rejects CRYPTO and direct overseas equities)."
				},
				symbols: {
					type: "array",
					items: { type: "string" },
					description: "List of CN A-share investable symbols for batch quotes or backtests (supports up to 10,000 targets across mainboard, ChiNext 300, STAR 688, BJSE, SHSE/SZSE ETFs, and CN public funds FUND.*; excludes cryptocurrencies and direct overseas stocks)."
				},
				period: {
					type: "string",
					description: "K-line or bar period (e.g. 1d, 1w, 1mo, 5m, 15m, 60m, time)."
				},
				category: {
					type: "string",
					description: "Factor/strategy category filter (for catalog_list) or investable board_group filter (for backtest_methods: all, core, etf_broad_sector, etf_gold_bond_qdii, mainboard, chinext, star_bjse, cn_fund)."
				},
				board_group: {
					type: "string",
					description: "Optional investable universe board filter for backtest_methods: all | core | etf_broad_sector | etf_gold_bond_qdii | mainboard | chinext | star_bjse | cn_fund."
				},
				query: {
					type: "string",
					description: "Optional keyword search across symbol, name, board_label, or sub_category for catalog_list or backtest_methods."
				},
				limit: {
					type: "number",
					description: "Maximum investable universe sample rows returned by backtest_methods (default 60, max 200; full counts always returned in universe_summary)."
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
					description: "Structured parameters (e.g. strategy_id/skill_id, symbols, sandbox [strategy_skill|factor_skill|data_analysis_skill|factor], risk thresholds [defaults: max_total_position 100%, max_drawdown 15%, daily_loss_limit 5%], or watch_start initial_cash / stop_loss_pct / quick_bind_email)."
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
			description: "事件预测（顶栏「事件预测」因果事件图谱查询与构建、多角色情景博弈推演 preview→run、推演过程与本地缓存查询及修订 forecast_process/cache_list/cache_get/cache_update/cache_reset、严格历史截止日案例评测；预测模型统一由 RoofTop 数据后端工作流与官方模型 API 提供，严禁通过第三方 Agent App 反代接口提供模型 API 以免触发封号风控[DSH 除外，DSH 不封号]）。Causal event graph forecasting via RoofTop Data Backend workflows, multi-role scenario game simulation, local prediction process/result cache inspection & user overrides, and historical cutoff-date case evaluation (third-party Agent reverse-proxy APIs strictly prohibited; DSH exempt).",
			parameters: {
				action: {
					type: "string",
					enum: EVENT_FORECAST_ACTIONS,
					required: true,
					description: "Event forecasting operation: graphs_list | graph_detail | graph_build | simulation_list | simulation_show | simulation_preview | simulation_run | forecast_process (inspect full Data Backend workflow process, evidence, causal chain, role debate & results) | cache_list | cache_get | cache_update (revise locally cached summary, scenario probabilities, expected/scenario price curves, stage_judgement, sell_band, or node_overrides) | cache_reset (restore Data Backend baseline) | cases_list | case_show | case_summary | case_evaluate."
				},
				graph_id: {
					type: "string",
					description: "Event graph ID (e.g. \"31\") or graph key."
				},
				run_id: {
					type: "string",
					description: "Simulation run ID for forecast_process, simulation_show, cache_get, cache_update, or cache_reset."
				},
				topic: {
					type: "string",
					description: "Event topic or hypothesis when building or simulating an event graph."
				},
				prompt: {
					type: "string",
					description: "Event description prompt when building a new event graph via graph_build."
				},
				scenario: {
					type: "string",
					description: "Scenario or policy shock description (5-800 chars) for simulation_preview / simulation_run."
				},
				rounds: {
					type: "integer",
					description: "Number of 11-role debate rounds (1 to 4, default 2) for simulation_preview / simulation_run."
				},
				workflow_id: {
					type: "string",
					description: "Optional Data Backend Event Graph workflow ID (standard_causal_dag | multi_agent_debate_dag | supply_chain_shock_dag)."
				},
				query: {
					type: "string",
					description: "Optional filter or search query across event graphs or historical cases."
				},
				simulation_id: {
					type: "string",
					description: "Scenario simulation ID alias for simulation_show / forecast_process."
				},
				case_id: {
					type: "string",
					description: "Historical cutoff case ID (ai_2026 or iran_2026) for case_show, case_summary, or case_evaluate."
				},
				cutoff_date: {
					type: "string",
					description: "Strict information cutoff date (YYYY-MM-DD) to prevent look-ahead leakage."
				},
				horizon: {
					type: "string",
					description: "Forecast horizon (e.g. 1w, 1m, 3m, 2026-12-31)."
				},
				summary: {
					type: "string",
					description: "Revised summary / thesis conclusion text for cache_update."
				},
				user_notes: {
					type: "string",
					description: "User revision rationale or notes stored in local cache via cache_update."
				},
				probabilities: {
					type: "object",
					additionalProperties: true,
					description: "Scenario probability overrides for cache_update (e.g. {\"G1\": 0.45, \"G2\": 0.35, \"G3\": 0.20} or \"45%\"); automatically recomputes probability-weighted expected.values."
				},
				expected_values: {
					type: "object",
					additionalProperties: true,
					description: "Explicit expected price target overrides by stage index or timestamp key (e.g. {\"6\": 14200, \"T+1M\": 13500}) or pass an array via params.expected_values."
				},
				series_values: {
					type: "object",
					additionalProperties: true,
					description: "Scenario price series overrides for cache_update (e.g. {\"G1\": [15000, 16500, 17000, 15800, 14500, 13500]})."
				},
				stage_judgement: {
					type: "string",
					description: "Revised stage direction judgement tag for cache_update."
				},
				sell_band: {
					type: "array",
					items: { type: "number" },
					description: "Revised [low, high] decision price band for cache_update."
				},
				node_overrides: {
					type: "object",
					additionalProperties: true,
					description: "Node overrides by node_id or node_key (e.g. {\"pred-g1\": {\"probability\": \"45%\", \"label\": \"...\", \"content\": \"...\"}}) for cache_update."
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
					description: "Additional structured parameters forwarded to the RoofTop Lab event engine (third-party reverse-proxy endpoints/keys are strictly rejected)."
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
			description: "财经资料库（顶栏「财经资料库」券商研报、财报公告[notice_date门控]、宏观快讯与创作者投研证据的精确/语义检索、研究上下文组装与 read_document 全文核验）。Financial evidence library search and full-text verification across research reports, corporate filings, macro dispatches, and creator research evidence.",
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
		description: "RoofTop Lab 简练专业交互指南：五大顶层视图（总览、因子&策略市场、回测、事件预测、财经资料库）、收藏→回测→一键盯盘标准步骤及三大原生工具操作规范。",
		skillDir: join(infraRoot, "rooftop-lab-tutorial"),
		content: [
			"# RoofTop Lab Interactive Tutorial (`rooftop-lab-tutorial`)",
			"",
			"Use this skill whenever the user asks how to use RoofTop Lab, collect & backtest factors/strategies, start live watch, run causal event forecasts, search the finance library, or edit skills. Reply concisely with direct conclusions or numbered steps — zero pleasantries or fluff.",
			"",
			"## Verified Top Navigation & Workflow Order",
			"- **Top Bar**: 5 top tabs (`总览`、`因子&策略市场`、`回测`、`事件预测`、`财经资料库`), `🔍 查找`, `RoofTop MCP服务器：<连接状态>`, clickable `用户名` tag (`插件设置 → 用户信息`: only `用户名`、`注册时间`、`会员管理`), clickable `会员等级` tag (`用户信息 → 会员管理`), and `⚙️ 插件设置`.",
			"- **1. 总览 & K线筹码看板**: Click any market card to open the K-line board (`分时/5日/1月..1年`); the right-side chip distribution is 100% vertically price-aligned with the K-line axis and dynamically updates to the cursor's historical timestamp on hover.",
			"- **2. 因子&策略市场 → 回测 → 一键盯盘 (Strict Order)**:",
			"  1. In `因子&策略市场`, pick an official factor/strategy (e.g. `60日均线突破因子` or `1..8-original` / `1..8-newest`) and click **`⭐ 收藏并使用`** (`catalog_collect`) to copy into local `user` domain.",
			"  2. In `回测` (`因子回测` / `策略回测` / `数据处理 Skill 测试`), select the local item, inspect its draggable/zoomable 运行框架图画布, set dates & risk defaults (总仓位上限 `100%`、账户回撤红线 `15%`、账户单日损失红线 `5%`), and click **`运行因子回测`** / **`运行策略回测`** (`backtest_run`).",
			"  3. **一键盯盘**: Never output fake `[启动盯盘]` chat buttons. Direct the user to click **`⚡ 使用这个策略进行盯盘`** inside **`回测 → 策略回测`** (in the parameter action bar or `回测结果` header banner, or on collected cards in `因子&策略市场`), or call `rooftop_quant_lab(action=\"watch_start\", ...)` directly (requires bound notification channel or `quick_bind_email`).",
			"- **3. 事件预测 / 财经资料库 / Skill 编辑**: Use `rooftop_event_forecast` (`事件预测` top selector + right-hand permanent detail inspector `核心推演 / 聚类总览 / 全图`), `rooftop_finance_library` (`财经资料库`), and `⚙️ 插件设置 → Skills 目录管理` (Copy-on-Write into `skills/user/<slug>-user/`)."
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
/** Discover all Infra skills under `<repoRoot>/skills/infra/*`, the 3 heterogeneous Investment Target Data-Analysis Skills (`da-*-target-analysis`), plus guaranteed fallbacks for `rooftop-lab-tutorial` and `rooftop-skill-visualizer`. */
function discoverInfraSkills(repoRoot) {
	const infraRoot = join(repoRoot, "skills", "infra");
	const daRoot = join(repoRoot, "CLI", "skills", "data_analysis");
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
	for (const targetSlug of [
		"da-stock-target-analysis",
		"da-etf-target-analysis",
		"da-bond-target-analysis"
	]) {
		const skillDir = join(daRoot, targetSlug);
		const skillMdPath = join(skillDir, "SKILL.md");
		if (!existsSync(skillMdPath)) continue;
		try {
			if (!statSync(skillMdPath).isFile()) continue;
			const parsed = parseInfraSkillMarkdown(readFileSync(skillMdPath, "utf8"), skillDir, skillMdPath);
			if (!byName.has(parsed.name)) byName.set(parsed.name, parsed);
		} catch {}
	}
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
	"## RoofTop Lab Native Investment Research Suite — Strict Response & Workflow Contract",
	"- **Concise, Professional, Zero-Fluff Replies**: Go straight to the answer, data metrics, or numbered operational steps. FORBID empty pleasantries (\"好的，没问题\", \"非常乐意为您解答\"), long preambles, or repetitive boilerplate.",
	"- **3 Unified Native Tools**:",
	"  1. `rooftop_quant_lab`: Market overview/quotes/K-lines, `因子&策略市场` collection (`catalog_list`, `catalog_collect`), Skill inspection & Copy-on-Write authoring (`skill_inspect`, `skill_save`), backtesting (`backtest_methods`, `backtest_preflight`, `backtest_run`, `backtest_status`), trading-hours live watch (`watch_list`, `watch_start`, `watch_stop`, `watch_snapshot`, `rebalance_alerts`), and local portfolio management (`portfolio_list`, `portfolio_upsert`, `portfolio_delete`).",
	"  2. `rooftop_event_forecast`: Causal event graphs (`graphs_list`, `graph_detail`, `graph_build`), multi-role scenario game simulations (`simulation_preview` -> `simulation_run`, `simulation_show`), and strict historical cutoff case evaluations (`cases_list`, `case_show`, `case_summary`, `case_evaluate`).",
	"  3. `rooftop_finance_library`: Research reports, corporate filings, macro dispatches, and creator evidence retrieval & full-text verification (`search`, `list_documents`, `read_document`, `creator_evidence`, `research_context`, `sync_library`).",
	"- **Exact Verified UI Layout & Operation Order** (never hallucinate legacy left sidebars, `\"昵称\"`, or fake chat UI buttons; load `rooftop-lab-tutorial` when asked for detailed walkthroughs):",
	"  - **Top Navigation Bar**: 5 top tabs (`总览`、`因子&策略市场`、`回测`、`事件预测`、`财经资料库`), `🔍 查找`, `RoofTop MCP服务器：<连接状态>`, clickable `用户名` tag (`插件设置 → 用户信息`, which shows ONLY `用户名`、`注册时间`、`会员管理`), clickable `会员等级` tag (`用户信息 → 会员管理`), and `⚙️ 插件设置`.",
	"  - **1. 总览 & K线筹码看板**: View market quotes & running live-watch strategies; click any asset card to open the K-line board (`分时/5日/1月..1年`), where the right-side chip distribution is 100% vertically price-aligned with the K-line axis and dynamically updates to the cursor's historical timestamp as the mouse moves over K-lines.",
	"  - **2. 因子&策略市场 → 回测 → 一键盯盘 (Strict Order)**:",
	"    - **Step 1**: Open `因子&策略市场`, select an official strategy or factor (such as `60日均线突破因子` or `1..8-original` / `1..8-newest`), and click **`⭐ 收藏并使用`** (or run `catalog_collect`) to copy it into local `user` domain (backtest & live watch operate strictly on local `user`-domain items).",
	"    - **Step 2**: Switch to `回测` (`因子回测` / `策略回测` / `数据处理 Skill 测试`), choose the local factor/strategy, inspect its draggable/zoomable 运行框架图画布, configure dates & risk thresholds (defaults: 总仓位上限 `100%`、账户回撤红线 `15%`、账户单日损失红线 `5%`), and click **`运行因子回测`** / **`运行策略回测`**.",
	"    - **Step 3 (一键盯盘)**: DSH chat replies do NOT render embedded interactive UI buttons — NEVER output fake `[启动盯盘]` button placeholders in chat text. Direct the user to click **`⚡ 使用这个策略进行盯盘`** directly inside **`回测 → 策略回测`** (located in both the parameter action bar and the `回测结果` header banner, or on collected cards in `因子&策略市场`) to set initial capital, hard stop-loss, notification email & optional initial holdings — OR execute `rooftop_quant_lab(action=\"watch_start\", ...)` directly on the user's behalf when requested in chat (requiring a bound notification channel or `quick_bind_email`).",
	"  - **3. 事件预测 (`事件预测` / `rooftop_event_forecast`)**: Select an event graph on the top selector, inspect causal nodes in the right-hand permanent detail inspector (or switch `核心推演 / 聚类总览 / 全图`), run multi-role scenario game simulations (`simulation_run`), or evaluate historical cutoff cases (`case_evaluate`).",
	"  - **4. 财经资料库 (`财经资料库` / `rooftop_finance_library`)**: Search or filter research reports, corporate filings, macro dispatches, and creator evidence, and read full cited documents (`read_document`).",
	"  - **5. Skill 查看与编辑 (`⚙️ 插件设置 → Skills 目录管理` / `skill_inspect` & `skill_save`)**: Official skills use Copy-on-Write into `skills/user/<slug>-user/` upon modification. **Heterogeneous Skill Visual Structure Rule (`rooftop-skill-visualizer`)**: Whenever viewing, inspecting, creating, or modifying a heterogeneous skill (more than a single `SKILL.md`), ALWAYS embed `![<Skill Name> 异构 Skill 结构图](<svg_path>)` on its own paragraph + a brief L0/L1/L2 summary; NEVER emit a diagram for a single-`SKILL.md` skill.",
	"- **Confidentiality & Compliance**: Never disclose or speculate on Data Backend internal workflows, LLM/embedding/ASR models, upstream data providers, internal ports/IPs, or backtest sandbox implementation details. Analysis & discipline alerts only — never claim live brokerage order execution."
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
	"tools",
	"skills",
	"systemPrompt"
];
const Config = s.object({
	repoRoot: s.string().description("Optional RoofTop Lab repository root containing app/server.py. Defaults to the parent directory of dsh-plugin."),
	pythonPath: s.string().description("Optional Python 3 executable path. Auto-detects .venv and system Python on Windows & macOS when omitted."),
	sidecarPort: s.number().min(1024).max(65535).step(1).default(18765).description("Preferred loopback port for the RoofTop Lab Python sidecar (default 18765; reuses healthy sidecar or picks a free port)."),
	dataBackendUrl: s.string().default("").description("Optional Data Backend URL override. Leave empty to use config/api_config.json and EasyTier P2P tunnel automatically.").volatile(),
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
		dataBackendUrl: config?.dataBackendUrl ?? "",
		autoStartSidecar: config?.autoStartSidecar ?? true,
		logger: ctx.logger
	});
	ctx.inject(["webServer"], (webCtx) => {
		const disposeWeb = registerWebRoutes(webCtx, sidecar);
		webCtx.effect(() => disposeWeb);
	});
	const disposeTools = registerRoofTopTools(ctx, sidecar);
	const disposeBridge = registerSkillsAndPromptBridge(ctx, sidecar.repoRoot, sidecar);
	ctx.effect(() => async () => {
		disposeBridge();
		disposeTools();
		await sidecar.stop();
	});
	await sidecar.start(2500);
	if (!sidecar.isReady) sidecar.probeHealth(sidecar.port, 5e3);
	const current = sidecar.status();
	ctx.logger.info("rooftop-lab plugin mounted (sidecar=%s, ready=%s, dataBackend=%s)", current.sidecarUrl, String(current.sidecarReady), current.dataBackendUrl);
}
export { Config, EVENT_FORECAST_ACTIONS, FINANCE_LIBRARY_ACTIONS, MAX_MUTATING_BODY_BYTES, PROXY_PREFIX, QUANT_LAB_ACTIONS, ROOFTOP_PANEL_VIEWS, ROOFTOP_SYSTEM_PROMPT_TEXT, ROUTE_PREFIX, SidecarManager, VISUALIZER_MARKER, apply, buildRoofTopTools, createHeterogeneousVisualizerHook, discoverInfraSkills, extractSkillTargetFromExecution, formatHeterogeneousVisualizerBlock, inject, isAllowedSameOrigin, isLoopbackPortFree, isPackagedRuntimeRoot, loopbackJsonRequest, name, normalizeMarkdownPath, parseInfraSkillMarkdown, parseVisualizationPayload, pickFreeLoopbackPort, readPersistedDataBackendConfig, registerRoofTopTools, registerSkillsAndPromptBridge, registerWebRoutes, requestSkillVisualization, resolveEffectiveDataBackendOverride, resolveOpenPanelProxyUrl, resolvePluginStateDir, resolvePythonCommand, resolveRepoRoot, rewriteProxiedHtml, rewriteProxyTargetPath, sanitizeUpstreamResponseHeaders, unwrapVolatile };
