import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { invokeAction } from "../server/handlers/action.js";
import {
  createSessionToken,
  SESSION_COOKIE,
  sessionCookie,
} from "../server/auth.js";

function postRequest(url, body, headers = {}) {
  return new Request(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: new URL(url).origin,
      ...headers,
    },
    body: JSON.stringify(body),
  });
}

describe("veFaaS BFF routes", () => {
  beforeEach(() => {
    process.env.CINEAGENT_UI_SESSION_SECRET =
      "test-secret-that-is-long-enough-for-hmac";
    process.env.CINEAGENT_UI_COOKIE_TTL_SECONDS = "28800";
    process.env.AGENTKIT_RUNTIME_ENDPOINT =
      "https://runtime.example.test";
    process.env.AGENTKIT_RUNTIME_AUTH_MODE = "custom_jwt";
  });

  afterEach(() => {
    vi.restoreAllMocks();
    for (const name of [
      "CINEAGENT_UI_SESSION_SECRET",
      "CINEAGENT_UI_COOKIE_TTL_SECONDS",
      "AGENTKIT_RUNTIME_ENDPOINT",
      "AGENTKIT_RUNTIME_AUTH_MODE",
    ]) {
      delete process.env[name];
    }
  });

  it("uses the authenticated UserPool JWT for Runtime access", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ok: true,
          action: "list_projects",
          projects: [],
          next_cursor: null,
        }),
        { status: 200 },
      ),
    );
    const token = createSessionToken({
      userId: "user_0123456789abcdef0123456789abcdef",
      runtimeToken: "header.payload.signature.with-sensitive-claims",
      runtimeTokenExpiresAt: Math.floor(Date.now() / 1000) + 3600,
    });
    const request = postRequest(
      "https://ui.example.test/api/agent/action",
      { action: "list_projects", limit: 50 },
      { Cookie: `${SESSION_COOKIE}=${encodeURIComponent(token)}` },
    );

    const response = await invokeAction(request);
    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(
      "https://runtime.example.test/actions/invoke",
    );
    expect(init.headers.user_id).toBe(
      "user_0123456789abcdef0123456789abcdef",
    );
    expect(init.headers.session_id).toMatch(/^ui-/);
    expect(init.headers.Authorization).toBe(
      "Bearer header.payload.signature.with-sensitive-claims",
    );
    expect(JSON.parse(init.body)).toEqual({
      action: "list_projects",
      limit: 50,
      response_locale: "zh-CN",
    });
    expect(await response.text()).not.toContain("sensitive-claims");
  });

  it("rejects unauthenticated actions", async () => {
    const response = await invokeAction(
      postRequest("https://ui.example.test/api/agent/action", {
        action: "list_projects",
        limit: 50,
      }),
    );
    expect(response.status).toBe(401);
  });

  it("preserves safe structured errors wrapped by AgentKit", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            message: JSON.stringify({
              code: "VALIDATION_ERROR",
              message: "Request validation failed: shots.0.video_prompt",
            }),
          },
        }),
        { status: 422 },
      ),
    );
    const token = createSessionToken({
      userId: "user_0123456789abcdef0123456789abcdef",
      runtimeToken: "header.payload.signature.with-sensitive-claims",
      runtimeTokenExpiresAt: Math.floor(Date.now() / 1000) + 3600,
    });
    const response = await invokeAction(
      postRequest(
        "https://ui.example.test/api/agent/action",
        {
          action: "get_project",
          project_id: "cine_demo_01",
          response_locale: "en",
        },
        {
          Cookie: `${SESSION_COOKIE}=${encodeURIComponent(token)}`,
        },
      ),
    );

    expect(response.status).toBe(422);
    expect(await response.json()).toMatchObject({
      error_code: "VALIDATION_ERROR",
      error: "Request validation failed: shots.0.video_prompt",
    });
  });

  it("emits a Secure session cookie helper", () => {
    expect(sessionCookie("token")).toContain("; Secure;");
  });
});
