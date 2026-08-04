import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  createOidcTransactionToken,
  createSessionToken,
  runtimeUserId,
  verifyOidcTransactionToken,
  verifySessionToken,
} from "../server/auth.js";

describe("BFF authentication", () => {
  beforeEach(() => {
    process.env.CINEAGENT_UI_SESSION_SECRET =
      "test-secret-that-is-long-enough-for-hmac";
    process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS = "28800";
  });

  afterEach(() => {
    delete process.env.CINEAGENT_UI_SESSION_SECRET;
    delete process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS;
  });

  it("rejects expired and tampered sessions", () => {
    const token = createSessionToken(
      { userId: "user_0123456789abcdef0123456789abcdef" },
      1000,
    );
    expect(verifySessionToken(token, 1001)?.sid).toBeTruthy();
    expect(verifySessionToken(token, 40000)).toBeNull();
    expect(verifySessionToken(`${token}x`, 1001)).toBeNull();
  });

  it("preserves the display name and optional avatar in a signed session", () => {
    const token = createSessionToken(
      {
        userId: "user_0123456789abcdef0123456789abcdef",
        displayName: "Test User",
        avatarUrl: "https://identity.example/avatar.png",
      },
      1000,
    );
    expect(verifySessionToken(token, 1001)).toMatchObject({
      displayName: "Test User",
      avatarUrl: "https://identity.example/avatar.png",
    });
  });

  it("encrypts the short-lived Runtime token and caps the UI session", () => {
    const runtimeToken = "header.payload.signature.with-sensitive-claims";
    const token = createSessionToken(
      {
        userId: "user_0123456789abcdef0123456789abcdef",
        runtimeToken,
        runtimeTokenExpiresAt: 1600,
      },
      1000,
    );

    expect(token).not.toContain(runtimeToken);
    expect(verifySessionToken(token, 1001)).toMatchObject({
      runtimeToken,
      runtimeTokenExpiresAt: 1600,
      exp: 1600,
    });
    expect(verifySessionToken(token, 1600)).toBeNull();
  });

  it("signs short-lived OIDC transactions and derives opaque identities", () => {
    const transaction = createOidcTransactionToken(
      {
        state: "state-value",
        nonce: "nonce-value",
        codeVerifier: "verifier-value",
      },
      1000,
    );
    expect(verifyOidcTransactionToken(transaction, 1001)).toMatchObject({
      state: "state-value",
      nonce: "nonce-value",
      codeVerifier: "verifier-value",
    });
    expect(verifyOidcTransactionToken(transaction, 1700)).toBeNull();
    expect(runtimeUserId("https://issuer.example", "subject-1")).toMatch(
      /^user_[a-f0-9]{32}$/,
    );
    expect(runtimeUserId("https://issuer.example", "subject-1")).not.toBe(
      runtimeUserId("https://issuer.example", "subject-2"),
    );
  });
});
