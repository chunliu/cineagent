import { describe, expect, it } from "vitest";

import { parseAction } from "../server/actions.js";

describe("action allowlist", () => {
  it("rejects caller-controlled identity fields", () => {
    expect(() =>
      parseAction({
        action: "get_project",
        project_id: "cine_demo_01",
        user_id: "attacker",
      }),
    ).toThrow();
  });

  it("requires explicit cost confirmation", () => {
    expect(() =>
      parseAction({
        action: "submit_video_task",
        project_id: "cine_demo_01",
        shot_id: "shot_1",
      }),
    ).toThrow();
  });

  it("accepts a bounded project list request", () => {
    expect(
      parseAction({ action: "list_projects", limit: 50 }),
    ).toMatchObject({
      action: "list_projects",
      limit: 50,
      response_locale: "zh-CN",
    });
  });

  it("accepts a preference read without caller-controlled identity", () => {
    expect(
      parseAction({
        action: "get_preferences",
        content_locale: "zh-CN",
      }),
    ).toMatchObject({
      action: "get_preferences",
      content_locale: "zh-CN",
      response_locale: "zh-CN",
    });
  });

  it("accepts English response and project content locales", () => {
    expect(
      parseAction({
        action: "create_project",
        project_id: "cine_english_demo",
        response_locale: "en",
        content_locale: "en",
        brief: {
          theme: "A reflection moves before its owner",
          style: "Cinematic science-fiction suspense",
          audience: "Young adult suspense fans",
          constraints: ["Avoid graphic violence"],
        },
      }),
    ).toMatchObject({
      response_locale: "en",
      content_locale: "en",
    });
  });
});
