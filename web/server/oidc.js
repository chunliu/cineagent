import * as oidc from "openid-client";

import {
  createOidcTransactionToken,
  oidcTransactionCookie,
  runtimeUserId,
} from "./auth.js";

let cachedConfiguration;
let cachedConfigurationKey;

function oidcHttpTimeoutSeconds() {
  const value = Number(
    process.env.CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS || "10",
  );
  if (!Number.isInteger(value) || value < 3 || value > 30) {
    throw new Error(
      "CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS must be an integer from 3 to 30",
    );
  }
  return value;
}

function requiredEnv(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return value;
}

function oidcSettings() {
  const issuer = new URL(requiredEnv("CINEAGENT_OIDC_ISSUER"));
  if (issuer.protocol !== "https:") {
    throw new Error("CINEAGENT_OIDC_ISSUER must use HTTPS");
  }
  return {
    issuer,
    clientId: requiredEnv("CINEAGENT_OIDC_CLIENT_ID"),
    clientSecret: process.env.CINEAGENT_OIDC_CLIENT_SECRET || "",
    redirectUri: requiredEnv("CINEAGENT_OIDC_REDIRECT_URI"),
    scopes: process.env.CINEAGENT_OIDC_SCOPES || "openid profile email",
  };
}

export async function oidcConfiguration() {
  const settings = oidcSettings();
  const key = [
    settings.issuer.href,
    settings.clientId,
    settings.clientSecret,
  ].join("\0");
  if (!cachedConfiguration || cachedConfigurationKey !== key) {
    const metadata = settings.clientSecret
      ? { client_secret: settings.clientSecret }
      : undefined;
    const clientAuthentication = settings.clientSecret
      ? oidc.ClientSecretPost(settings.clientSecret)
      : oidc.None();
    cachedConfiguration = await oidc.discovery(
      settings.issuer,
      settings.clientId,
      metadata,
      clientAuthentication,
      { timeout: oidcHttpTimeoutSeconds() },
    );
    oidc.enableNonRepudiationChecks(cachedConfiguration);
    cachedConfigurationKey = key;
  }
  return { config: cachedConfiguration, settings };
}

export async function buildLoginResponse(request) {
  const { config, settings } = await oidcConfiguration();
  const codeVerifier = oidc.randomPKCECodeVerifier();
  const codeChallenge = await oidc.calculatePKCECodeChallenge(codeVerifier);
  const state = oidc.randomState();
  const nonce = oidc.randomNonce();
  const authorizationUrl = oidc.buildAuthorizationUrl(config, {
    redirect_uri: settings.redirectUri,
    scope: settings.scopes,
    response_type: "code",
    code_challenge: codeChallenge,
    code_challenge_method: "S256",
    state,
    nonce,
  });
  const transaction = createOidcTransactionToken({
    state,
    nonce,
    codeVerifier,
  });
  return new Response(null, {
    status: 302,
    headers: {
      Location: authorizationUrl.href,
      "Set-Cookie": oidcTransactionCookie(transaction, request),
      "Cache-Control": "no-store",
    },
  });
}

export async function exchangeAuthorizationCode(request, transaction) {
  const { config, settings } = await oidcConfiguration();
  const startedAt = Date.now();
  console.info("oidc_code_exchange_started");
  const tokens = await oidc.authorizationCodeGrant(
    config,
    new URL(request.url),
    {
      pkceCodeVerifier: transaction.codeVerifier,
      expectedState: transaction.state,
      expectedNonce: transaction.nonce,
      idTokenExpected: true,
    },
    { redirect_uri: settings.redirectUri },
  );
  console.info("oidc_code_exchange_completed", {
    duration_ms: Date.now() - startedAt,
  });
  const claims = tokens.claims();
  if (!claims?.sub || !claims.iss) {
    throw new Error("OIDC ID token is missing required identity claims");
  }
  if (
    typeof tokens.id_token !== "string" ||
    !Number.isInteger(claims.exp)
  ) {
    throw new Error("OIDC ID token is missing Runtime identity data");
  }
  const displayName =
    claims.name ||
    claims.preferred_username ||
    claims.email ||
    "CineAgent user";
  let avatarUrl;
  if (typeof claims.picture === "string" && claims.picture.length <= 512) {
    try {
      const candidate = new URL(claims.picture);
      if (candidate.protocol === "https:") {
        avatarUrl = candidate.href;
      }
    } catch {
      // Ignore malformed optional profile-picture claims.
    }
  }
  return {
    userId: runtimeUserId(String(claims.iss), String(claims.sub)),
    displayName: String(displayName),
    runtimeToken: tokens.id_token,
    runtimeTokenExpiresAt: claims.exp,
    ...(avatarUrl ? { avatarUrl } : {}),
  };
}

export function resetOidcConfigurationForTests() {
  cachedConfiguration = undefined;
  cachedConfigurationKey = undefined;
}
