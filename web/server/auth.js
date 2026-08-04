import {
  createCipheriv,
  createDecipheriv,
  createHash,
  createHmac,
  randomBytes,
  timingSafeEqual,
} from "node:crypto";

import { HttpError } from "./http.js";

export const SESSION_COOKIE = "cineagent_session";
export const OIDC_TRANSACTION_COOKIE = "cineagent_oidc";

function requiredEnv(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return value;
}

function b64url(value) {
  return Buffer.from(value).toString("base64url");
}

function sign(value, secret) {
  return createHmac("sha256", secret)
    .update(value)
    .digest("base64url");
}

function encryptionKey() {
  return createHash("sha256").update(sessionSecret()).digest();
}

function sealSession(value) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", encryptionKey(), iv);
  cipher.setAAD(Buffer.from("cineagent-session-v2", "utf8"));
  const ciphertext = Buffer.concat([
    cipher.update(JSON.stringify(value), "utf8"),
    cipher.final(),
  ]);
  return [
    "v2",
    iv.toString("base64url"),
    ciphertext.toString("base64url"),
    cipher.getAuthTag().toString("base64url"),
  ].join(".");
}

function unsealSession(token) {
  if (typeof token !== "string" || token.length > 3800) return null;
  const [version, ivValue, ciphertextValue, tagValue, extra] =
    token.split(".");
  if (
    version !== "v2" ||
    !ivValue ||
    !ciphertextValue ||
    !tagValue ||
    extra
  ) {
    return null;
  }
  try {
    const decipher = createDecipheriv(
      "aes-256-gcm",
      encryptionKey(),
      Buffer.from(ivValue, "base64url"),
    );
    decipher.setAAD(Buffer.from("cineagent-session-v2", "utf8"));
    decipher.setAuthTag(Buffer.from(tagValue, "base64url"));
    const plaintext = Buffer.concat([
      decipher.update(Buffer.from(ciphertextValue, "base64url")),
      decipher.final(),
    ]).toString("utf8");
    return JSON.parse(plaintext);
  } catch {
    return null;
  }
}

function sessionSecret() {
  const secret = requiredEnv("CINEAGENT_UI_SESSION_SECRET");
  if (Buffer.byteLength(secret, "utf8") < 32) {
    throw new Error(
      "CINEAGENT_UI_SESSION_SECRET must contain at least 32 bytes",
    );
  }
  return secret;
}

function parseCookies(request) {
  if (request.cookies && typeof request.cookies === "object") {
    return request.cookies;
  }
  const header = request.headers?.get?.("cookie") || "";
  return Object.fromEntries(
    header
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const index = part.indexOf("=");
        return index < 0
          ? [part, ""]
          : [
              decodeURIComponent(part.slice(0, index)),
              decodeURIComponent(part.slice(index + 1)),
            ];
      }),
  );
}

function createSignedToken(value) {
  const payload = b64url(JSON.stringify(value));
  return `${payload}.${sign(payload, sessionSecret())}`;
}

function verifySignedToken(token, maxLength = 4096) {
  if (typeof token !== "string" || token.length > maxLength) {
    return null;
  }
  const [payload, signature, extra] = token.split(".");
  if (!payload || !signature || extra) {
    return null;
  }
  const expected = sign(payload, sessionSecret());
  const actualBuffer = Buffer.from(signature);
  const expectedBuffer = Buffer.from(expected);
  if (
    actualBuffer.length !== expectedBuffer.length ||
    !timingSafeEqual(actualBuffer, expectedBuffer)
  ) {
    return null;
  }
  try {
    return JSON.parse(
      Buffer.from(payload, "base64url").toString("utf8"),
    );
  } catch {
    return null;
  }
}

export function runtimeUserId(issuer, subject) {
  if (
    typeof issuer !== "string" ||
    !issuer ||
    typeof subject !== "string" ||
    !subject
  ) {
    throw new Error("OIDC issuer and subject are required");
  }
  const digest = createHash("sha256")
    .update(issuer)
    .update("\0")
    .update(subject)
    .digest("hex");
  return `user_${digest.slice(0, 32)}`;
}

export function createSessionToken(
  identity,
  nowSeconds = Math.floor(Date.now() / 1000),
) {
  const ttl = Number(
    process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS || "28800",
  );
  if (!Number.isInteger(ttl) || ttl < 300 || ttl > 86400) {
    throw new Error("Invalid CINEAGENT_UI_COOKIE_TTL_SECONDS");
  }
  if (!identity?.userId) {
    throw new Error("Authenticated identity is required");
  }
  const userId = identity.userId;
  const displayName = identity?.displayName;
  const avatarUrl = identity?.avatarUrl;
  const runtimeToken = identity?.runtimeToken;
  const runtimeTokenExpiresAt = identity?.runtimeTokenExpiresAt;
  if (
    runtimeToken !== undefined &&
    (typeof runtimeToken !== "string" ||
      runtimeToken.length < 32 ||
      runtimeToken.length > 3072 ||
      !Number.isInteger(runtimeTokenExpiresAt) ||
      runtimeTokenExpiresAt <= nowSeconds)
  ) {
    throw new Error("Invalid Runtime identity token");
  }
  const expiresAt = runtimeToken
    ? Math.min(nowSeconds + ttl, runtimeTokenExpiresAt)
    : nowSeconds + ttl;
  return sealSession({
    sid: randomBytes(16).toString("base64url"),
    userId,
    ...(displayName ? { displayName: String(displayName).slice(0, 128) } : {}),
    ...(avatarUrl ? { avatarUrl: String(avatarUrl).slice(0, 512) } : {}),
    ...(runtimeToken
      ? { runtimeToken, runtimeTokenExpiresAt }
      : {}),
    iat: nowSeconds,
    exp: expiresAt,
  });
}

export function verifySessionToken(
  token,
  nowSeconds = Math.floor(Date.now() / 1000),
) {
  const value = unsealSession(token);
  if (value) {
    if (
      typeof value.sid !== "string" ||
      typeof value.userId !== "string" ||
      !/^user_[a-f0-9]{32}$/.test(value.userId) ||
      (value.displayName !== undefined &&
        typeof value.displayName !== "string") ||
      (value.avatarUrl !== undefined &&
        typeof value.avatarUrl !== "string") ||
      (value.runtimeToken !== undefined &&
        (typeof value.runtimeToken !== "string" ||
          !Number.isInteger(value.runtimeTokenExpiresAt) ||
          value.runtimeTokenExpiresAt <= nowSeconds)) ||
      !Number.isInteger(value.iat) ||
      !Number.isInteger(value.exp) ||
      value.exp <= nowSeconds ||
      value.iat > nowSeconds + 60
    ) {
      return null;
    }
    return value;
  }
  return null;
}

export function requireSession(request) {
  const token = parseCookies(request)[SESSION_COOKIE];
  const session = verifySessionToken(token);
  if (!session) {
    throw new HttpError(401, "登录已失效，请重新登录");
  }
  return session;
}

function secureCookieAttribute(request) {
  if (request) {
    const hostname = new URL(request.url).hostname;
    if (hostname === "localhost" || hostname === "127.0.0.1") {
      return "";
    }
  }
  return "; Secure";
}

export function sessionCookie(token, request) {
  const ttl = Number(
    process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS || "28800",
  );
  if (Buffer.byteLength(token, "utf8") > 3800) {
    throw new Error("Encrypted session exceeds the browser cookie limit");
  }
  return `${SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; HttpOnly${secureCookieAttribute(request)}; SameSite=Strict; Max-Age=${ttl}`;
}

export function clearedSessionCookie(request) {
  return `${SESSION_COOKIE}=; Path=/; HttpOnly${secureCookieAttribute(request)}; SameSite=Strict; Max-Age=0`;
}

export function createOidcTransactionToken(
  transaction,
  nowSeconds = Math.floor(Date.now() / 1000),
) {
  return createSignedToken({
    ...transaction,
    iat: nowSeconds,
    exp: nowSeconds + 600,
  });
}

export function verifyOidcTransactionToken(
  token,
  nowSeconds = Math.floor(Date.now() / 1000),
) {
  const value = verifySignedToken(token);
  if (
    !value ||
    typeof value.state !== "string" ||
    typeof value.nonce !== "string" ||
    typeof value.codeVerifier !== "string" ||
    !Number.isInteger(value.iat) ||
    !Number.isInteger(value.exp) ||
    value.exp <= nowSeconds ||
    value.iat > nowSeconds + 60
  ) {
    return null;
  }
  return value;
}

export function oidcTransactionCookie(token, request) {
  return `${OIDC_TRANSACTION_COOKIE}=${encodeURIComponent(token)}; Path=/api/auth/callback; HttpOnly${secureCookieAttribute(request)}; SameSite=Lax; Max-Age=600`;
}

export function clearedOidcTransactionCookie(request) {
  return `${OIDC_TRANSACTION_COOKIE}=; Path=/api/auth/callback; HttpOnly${secureCookieAttribute(request)}; SameSite=Lax; Max-Age=0`;
}

export function oidcTransactionFromRequest(request) {
  return verifyOidcTransactionToken(
    parseCookies(request)[OIDC_TRANSACTION_COOKIE],
  );
}
