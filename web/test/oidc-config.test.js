// @vitest-environment node

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const {
  clientSecretPost,
  discovery,
  enableNonRepudiationChecks,
} = vi.hoisted(() => ({
  clientSecretPost: vi.fn(() => "client-secret-post"),
  discovery: vi.fn(async () => ({ kind: "configuration" })),
  enableNonRepudiationChecks: vi.fn(),
}));

vi.mock("openid-client", () => ({
  ClientSecretPost: clientSecretPost,
  None: vi.fn(() => "none"),
  discovery,
  enableNonRepudiationChecks,
}));

import {
  oidcConfiguration,
  resetOidcConfigurationForTests,
} from "../server/oidc.js";

describe("UserPool OIDC client configuration", () => {
  beforeEach(() => {
    process.env.CINEAGENT_OIDC_ISSUER =
      "https://identity.example/";
    process.env.CINEAGENT_OIDC_CLIENT_ID = "client-id";
    process.env.CINEAGENT_OIDC_CLIENT_SECRET = "client-secret";
    process.env.CINEAGENT_OIDC_REDIRECT_URI =
      "https://app.example/api/auth/callback";
    process.env.CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS = "10";
    resetOidcConfigurationForTests();
    vi.clearAllMocks();
  });

  afterEach(() => {
    delete process.env.CINEAGENT_OIDC_ISSUER;
    delete process.env.CINEAGENT_OIDC_CLIENT_ID;
    delete process.env.CINEAGENT_OIDC_CLIENT_SECRET;
    delete process.env.CINEAGENT_OIDC_REDIRECT_URI;
    delete process.env.CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS;
  });

  it("uses client_secret_post with a bounded HTTP timeout", async () => {
    await oidcConfiguration();

    expect(clientSecretPost).toHaveBeenCalledWith("client-secret");
    expect(discovery).toHaveBeenCalledWith(
      new URL("https://identity.example/"),
      "client-id",
      { client_secret: "client-secret" },
      "client-secret-post",
      { timeout: 10 },
    );
    expect(enableNonRepudiationChecks).toHaveBeenCalledWith({
      kind: "configuration",
    });
  });

  it("rejects an unsafe timeout value", async () => {
    process.env.CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS = "120";

    await expect(oidcConfiguration()).rejects.toThrow(
      "CINEAGENT_OIDC_HTTP_TIMEOUT_SECONDS",
    );
  });
});
