import { randomBytes } from "node:crypto";

import { HttpError } from "./http.js";

function requiredEnv(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return value;
}

function runtimeUrl() {
  const endpoint = new URL(requiredEnv("AGENTKIT_RUNTIME_ENDPOINT"));
  if (endpoint.protocol !== "https:") {
    throw new Error("AGENTKIT_RUNTIME_ENDPOINT must use HTTPS");
  }
  endpoint.pathname = `${endpoint.pathname.replace(/\/$/, "")}/actions/invoke`;
  endpoint.search = "";
  endpoint.hash = "";
  return endpoint.toString();
}

function runtimeAuthorization(session) {
  const mode = process.env.AGENTKIT_RUNTIME_AUTH_MODE || "key_auth";
  if (mode === "custom_jwt") {
    if (!session?.runtimeToken) {
      throw new HttpError(401, "登录凭证已过期，请重新登录");
    }
    return `Bearer ${session.runtimeToken}`;
  }
  if (mode !== "key_auth") {
    throw new Error("Unsupported AGENTKIT_RUNTIME_AUTH_MODE");
  }
  return `Bearer ${requiredEnv("AGENTKIT_RUNTIME_API_KEY")}`;
}

export function safeRuntimeErrorDetail(body) {
  if (typeof body?.detail === "string") {
    return { message: body.detail };
  }
  if (
    body?.detail &&
    typeof body.detail === "object" &&
    typeof body.detail.message === "string"
  ) {
    return {
      message: body.detail.message,
      code:
        typeof body.detail.code === "string"
          ? body.detail.code
          : undefined,
    };
  }

  const nestedMessage = body?.error?.message;
  if (typeof nestedMessage !== "string") return {};
  try {
    const parsed = JSON.parse(nestedMessage);
    if (
      parsed &&
      typeof parsed === "object" &&
      typeof parsed.message === "string"
    ) {
      return {
        message: parsed.message,
        code:
          typeof parsed.code === "string"
            ? parsed.code
            : undefined,
      };
    }
  } catch {
    // AgentKit may return a non-JSON safe error message.
  }
  return {};
}

export async function invokeRuntime(payload, session, userId) {
  const requestId = randomBytes(8).toString("hex");
  const sessionId = `ui-${session.sid}-${requestId}`.slice(0, 128);
  const started = Date.now();
  let response;
  try {
    response = await fetch(runtimeUrl(), {
      method: "POST",
      headers: {
        Authorization: runtimeAuthorization(session),
        "Content-Type": "application/json",
        user_id: userId,
        session_id: sessionId,
      },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(240_000),
    });
  } catch (error) {
    console.error("runtime_request_failed", {
      request_id: requestId,
      action: payload.action,
      duration_ms: Date.now() - started,
      error_type: error?.name || "Error",
    });
    throw new HttpError(502, "Agent Runtime 暂时不可用");
  }

  const text = await response.text();
  let body;
  try {
    body = text ? JSON.parse(text) : {};
    if (typeof body === "string") {
      body = JSON.parse(body);
    }
  } catch {
    body = {};
  }
  console.info("runtime_request_completed", {
    request_id: requestId,
    action: payload.action,
    status: response.status,
    duration_ms: Date.now() - started,
  });

  if (!response.ok) {
    const safeStatus = [400, 403, 404, 409, 422].includes(
      response.status,
    )
      ? response.status
      : 502;
    const detail = safeRuntimeErrorDetail(body);
    const safeMessage =
      safeStatus === 502
        ? "Agent Runtime 暂时不可用"
        : detail.message ||
          "请求无法执行，请刷新项目状态";
    throw new HttpError(
      safeStatus,
      safeMessage,
      detail.code,
    );
  }
  return { body, requestId, sessionId };
}
