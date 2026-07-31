export const SECURITY_HEADERS = {
  "Content-Security-Policy":
    "default-src 'self'; img-src 'self' https: data:; media-src 'self' https:; " +
    "connect-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; " +
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Cache-Control": "no-store",
};

export function jsonResponse(body, status = 200, extraHeaders = {}) {
  return Response.json(body, {
    status,
    headers: {
      ...SECURITY_HEADERS,
      ...extraHeaders,
    },
  });
}

export async function readJson(request) {
  if (
    request.body &&
    typeof request.body === "object" &&
    typeof request.body.getReader !== "function"
  ) {
    return request.body;
  }
  return request.json();
}

export function assertSameOrigin(request) {
  const origin = request.headers?.get?.("origin");
  if (!origin) {
    throw new HttpError(403, "请求缺少 Origin");
  }
  const requestUrl = new URL(request.url);
  const forwardedHost =
    request.headers?.get?.("x-forwarded-host") ||
    request.headers?.get?.("host");
  const forwardedProtocol =
    request.headers?.get?.("x-forwarded-proto") ||
    requestUrl.protocol.replace(":", "");
  const acceptedOrigins = new Set([requestUrl.origin]);
  if (forwardedHost) {
    acceptedOrigins.add(`${forwardedProtocol}://${forwardedHost}`);
  }
  if (!acceptedOrigins.has(origin)) {
    throw new HttpError(403, "拒绝跨站请求");
  }
}

export class HttpError extends Error {
  constructor(status, message, code = undefined) {
    super(message);
    this.name = "HttpError";
    this.status = status;
    this.code = code;
  }
}

export function errorResponse(error) {
  if (error instanceof HttpError) {
    return jsonResponse(
      {
        ok: false,
        error: error.message,
        error_code: error.code,
      },
      error.status,
    );
  }
  console.error("request_failed", {
    error_type: error?.name || "Error",
  });
  return jsonResponse(
    { ok: false, error: "服务暂时不可用，请稍后重试" },
    500,
  );
}
