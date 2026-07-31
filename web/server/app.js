import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { dirname, extname, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { invokeAction } from "./handlers/action.js";
import {
  beginLogin,
  getSession,
  logout,
  oidcCallback,
} from "./handlers/auth.js";
import { getHealth } from "./handlers/health.js";
import { SECURITY_HEADERS } from "./http.js";

export function resolveDefaultDistDirectory(
  moduleUrl = import.meta.url,
  pathExists = existsSync,
) {
  const moduleDirectory = dirname(fileURLToPath(moduleUrl));
  const colocatedDistDirectory = resolve(moduleDirectory, "dist");
  return pathExists(colocatedDistDirectory)
    ? colocatedDistDirectory
    : resolve(moduleDirectory, "..", "dist");
}

const defaultDistDirectory = resolveDefaultDistDirectory();
const maxRequestBytes = 1024 * 1024;

const contentTypes = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".ico": "image/x-icon",
  ".jpeg": "image/jpeg",
  ".jpg": "image/jpeg",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".map": "application/json; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".webp": "image/webp",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
};

const apiRoutes = new Map([
  ["GET /api/health", getHealth],
  ["GET /healthz", getHealth],
  ["GET /api/auth/login", beginLogin],
  ["GET /api/auth/callback", oidcCallback],
  ["POST /api/auth/logout", logout],
  ["GET /api/auth/session", getSession],
  ["POST /api/agent/action", invokeAction],
]);

function requestOrigin(request) {
  const forwardedProtocol = request.headers["x-forwarded-proto"];
  const forwardedHost = request.headers["x-forwarded-host"];
  const protocol = String(forwardedProtocol || "http").split(",")[0].trim();
  const host = String(forwardedHost || request.headers.host || "localhost")
    .split(",")[0]
    .trim();
  return `${protocol}://${host}`;
}

async function readBody(request) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > maxRequestBytes) {
      const error = new Error("Request body too large");
      error.statusCode = 413;
      throw error;
    }
    chunks.push(chunk);
  }
  return chunks.length ? Buffer.concat(chunks) : undefined;
}

async function toFetchRequest(request) {
  const url = new URL(request.url || "/", requestOrigin(request));
  const headers = new Headers();
  for (const [name, value] of Object.entries(request.headers)) {
    if (Array.isArray(value)) {
      for (const item of value) headers.append(name, item);
    } else if (value !== undefined) {
      headers.set(name, value);
    }
  }
  const method = request.method || "GET";
  const body = method === "GET" || method === "HEAD"
    ? undefined
    : await readBody(request);
  return new Request(url, { method, headers, body });
}

async function writeFetchResponse(response, reply) {
  reply.statusCode = response.status;
  for (const [name, value] of response.headers) {
    if (name.toLowerCase() === "set-cookie") {
      continue;
    }
    reply.setHeader(name, value);
  }
  const setCookies = response.headers.getSetCookie?.() || [];
  if (setCookies.length) {
    reply.setHeader("Set-Cookie", setCookies);
  } else {
    const setCookie = response.headers.get("set-cookie");
    if (setCookie) {
      reply.setHeader("Set-Cookie", setCookie);
    }
  }
  const body = Buffer.from(await response.arrayBuffer());
  reply.setHeader("Content-Length", body.length);
  reply.end(body);
}

function setSecurityHeaders(reply) {
  for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
    reply.setHeader(name, value);
  }
}

function safeStaticPath(distDirectory, pathname) {
  let decoded;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    return null;
  }
  const candidate = resolve(distDirectory, `.${decoded}`);
  const prefix = `${resolve(distDirectory)}${sep}`;
  return candidate.startsWith(prefix) ? candidate : null;
}

function sendStaticFile(reply, filePath, method) {
  const stats = statSync(filePath);
  setSecurityHeaders(reply);
  reply.statusCode = 200;
  reply.setHeader(
    "Content-Type",
    contentTypes[extname(filePath).toLowerCase()] ||
      "application/octet-stream",
  );
  reply.setHeader("Content-Length", stats.size);
  if (filePath.includes(`${sep}assets${sep}`)) {
    reply.setHeader("Cache-Control", "public, max-age=31536000, immutable");
  }
  if (method === "HEAD") {
    reply.end();
    return;
  }
  createReadStream(filePath).pipe(reply);
}

function sendJsonError(reply, status, message) {
  const body = Buffer.from(JSON.stringify({ ok: false, error: message }));
  setSecurityHeaders(reply);
  reply.statusCode = status;
  reply.setHeader("Content-Type", "application/json; charset=utf-8");
  reply.setHeader("Content-Length", body.length);
  reply.end(body);
}

export function createCineAgentWebServer({
  distDirectory = defaultDistDirectory,
} = {}) {
  const resolvedDist = resolve(distDirectory);
  const indexPath = resolve(resolvedDist, "index.html");

  return createServer(async (request, reply) => {
    try {
      const url = new URL(request.url || "/", requestOrigin(request));
      const method = request.method || "GET";
      const route = apiRoutes.get(`${method} ${url.pathname}`);
      if (route) {
        await writeFetchResponse(
          await route(await toFetchRequest(request)),
          reply,
        );
        return;
      }
      if (url.pathname.startsWith("/api/")) {
        sendJsonError(reply, 404, "接口不存在");
        return;
      }
      if (method !== "GET" && method !== "HEAD") {
        sendJsonError(reply, 405, "请求方法不支持");
        return;
      }
      const staticPath = safeStaticPath(resolvedDist, url.pathname);
      if (
        staticPath &&
        existsSync(staticPath) &&
        statSync(staticPath).isFile()
      ) {
        sendStaticFile(reply, staticPath, method);
        return;
      }
      if (!existsSync(indexPath)) {
        sendJsonError(reply, 503, "前端构建产物不存在");
        return;
      }
      sendStaticFile(reply, indexPath, method);
    } catch (error) {
      console.error("web_request_failed", {
        error_type: error?.name || "Error",
      });
      sendJsonError(
        reply,
        error?.statusCode === 413 ? 413 : 500,
        error?.statusCode === 413
          ? "请求正文过大"
          : "服务暂时不可用，请稍后重试",
      );
    }
  });
}
