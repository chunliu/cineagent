// @vitest-environment node

import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../server/oidc.js", () => ({
  buildLoginResponse: vi.fn(async () =>
    new Response(null, {
      status: 302,
      headers: { Location: "https://identity.example/authorize" },
    })),
  exchangeAuthorizationCode: vi.fn(async () => ({
    userId: "user_0123456789abcdef0123456789abcdef",
    displayName: "Test User",
    runtimeToken: "header.payload.signature.with-sensitive-claims",
    runtimeTokenExpiresAt: Math.floor(Date.now() / 1000) + 3600,
  })),
}));

import {
  createOidcTransactionToken,
  OIDC_TRANSACTION_COOKIE,
} from "../server/auth.js";
import { createCineAgentWebServer } from "../server/app.js";

describe("UserPool OIDC HTTP flow", () => {
  let distDirectory;
  let server;
  let origin;

  beforeEach(async () => {
    process.env.CINEAGENT_UI_SESSION_SECRET =
      "test-secret-that-is-long-enough-for-hmac";
    process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS = "28800";
    distDirectory = await mkdtemp(join(tmpdir(), "cineagentv2-oidc-"));
    await writeFile(join(distDirectory, "index.html"), "<!doctype html>");
    server = createCineAgentWebServer({ distDirectory });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    origin = `http://127.0.0.1:${server.address().port}`;
  });

  afterEach(async () => {
    await new Promise((resolve) => server.close(resolve));
    await rm(distDirectory, { recursive: true, force: true });
    delete process.env.CINEAGENT_UI_SESSION_SECRET;
    delete process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS;
  });

  it("starts the external login and completes callback with two cookies", async () => {
    const login = await fetch(`${origin}/api/auth/login`, {
      redirect: "manual",
    });
    expect(login.status).toBe(302);
    expect(login.headers.get("location")).toBe(
      "https://identity.example/authorize",
    );

    const transaction = createOidcTransactionToken({
      state: "state",
      nonce: "nonce",
      codeVerifier: "verifier",
    });
    const callback = await fetch(
      `${origin}/api/auth/callback?code=code&state=state`,
      {
        redirect: "manual",
        headers: {
          Cookie: `${OIDC_TRANSACTION_COOKIE}=${encodeURIComponent(transaction)}`,
        },
      },
    );
    expect(callback.status).toBe(302);
    expect(callback.headers.get("location")).toBe("/");
    const cookies = callback.headers.getSetCookie();
    expect(cookies).toHaveLength(2);
    expect(cookies.join("\n")).toContain("cineagent_session=");
    expect(cookies.join("\n")).toContain("cineagent_oidc=");
    expect(cookies.join("\n")).toContain("Max-Age=0");
  });
});
