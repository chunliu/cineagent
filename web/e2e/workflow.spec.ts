import { expect, test, type Page } from "@playwright/test";

const project = {
  project_id: "cine_ui_smoke_01",
  content_locale: "zh-CN",
  stage: "plan_ready",
  approval_status: "pending",
  brief: {
    theme: "雨夜旧电影院中的未来银幕",
    style: "科幻悬疑、冷色调、写实电影感",
    audience: "喜欢悬疑短片的年轻观众",
    duration_seconds: 30,
    aspect_ratio: "16:9",
    max_characters: 1,
    max_locations: 1,
    constraints: ["保持单角色和单场景"],
  },
  plan: {
    synopsis: "女孩发现银幕正在播放五分钟后的自己。",
    shots: ["shot_1", "shot_2", "shot_3"].map((shotId, index) => ({
      shot_id: shotId,
      duration_seconds: 10,
      location_id: "cinema_01",
      scene_description: "雨夜中的废弃电影院放映厅。",
      character_id: "girl_01",
      character_description: "穿透明雨衣的年轻女孩。",
      action: `镜头 ${index + 1} 的关键动作`,
      shot_size: index === 0 ? "全景" : "中景",
      camera_angle: "平视",
      camera_movement: "缓慢推进",
      lighting: "冷蓝色银幕光",
      continuity_notes: "保持服装、位置和光线连续。",
      storyboard_prompt: "故事板提示词",
      video_prompt: "视频提示词",
    })),
  },
  shot_count: 3,
  storyboards: {},
  approved_shot_ids: [],
  review_decisions: {},
  video_tasks: {},
  archive_tasks: {},
  archived_clip_shot_ids: [],
  archived_last_frame_shot_ids: [],
  assembly: null,
  last_error_available: false,
};

async function mockApi(
  page: Page,
  onPayload?: (payload: Record<string, unknown>) => void,
) {
  await page.route("**/api/auth/session", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ authenticated: true }),
    }),
  );
  await page.route("**/api/agent/action", async (route) => {
    const payload = route.request().postDataJSON();
    onPayload?.(payload);
    if (payload.action === "list_projects") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ok: true,
          action: "list_projects",
          projects: [
            {
              project_id: project.project_id,
              content_locale: project.content_locale,
              theme: project.brief.theme,
              stage: project.stage,
              approval_status: project.approval_status,
              shot_count: 3,
              state_version: 1,
              allowed_actions: ["get_project", "generate_storyboards"],
            },
          ],
          next_cursor: null,
        }),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        action: payload.action,
        project_id: project.project_id,
        stage: project.stage,
        approval_status: project.approval_status,
        allowed_actions: ["get_project", "generate_storyboards"],
        project,
      }),
    });
  });
}

test("restores a project and requires explicit image-cost approval", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/projects/cine_ui_smoke_01");

  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "雨夜旧电影院中的未来银幕",
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: "生成故事板" }).click();
  await expect(
    page.getByRole("heading", { name: "生成三张故事板" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "取消" }).click();
  await expect(
    page.getByRole("heading", { name: "生成三张故事板" }),
  ).not.toBeVisible();
});

test("dashboard remains usable at the selected viewport", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "你的短片项目" }),
  ).toBeVisible();
  const bodyWidth = await page.locator("body").evaluate(
    (element) => element.scrollWidth,
  );
  const viewportWidth = page.viewportSize()?.width || 0;
  expect(bodyWidth).toBeLessThanOrEqual(viewportWidth + 1);
});

test("switches the interface to English and remembers the choice", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/");

  await page.getByRole("combobox").selectOption("en");
  await expect(
    page.getByRole("heading", { name: "Your short film projects" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "+ New short film" })).toBeVisible();

  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Your short film projects" }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("defaults a new project's content language to the UI locale", async ({
  page,
}) => {
  const payloads: Record<string, unknown>[] = [];
  await mockApi(page, (payload) => payloads.push(payload));
  await page.goto("/");
  await page.getByLabel("语言").selectOption("en");
  await page.getByRole("button", { name: "+ New short film" }).click();

  await expect(page.getByLabel("Content language")).toHaveValue("en");
  await page
    .getByRole("textbox", { name: "Project ID", exact: true })
    .fill("cine_english_ui_test");
  await page
    .getByLabel("Creative theme")
    .fill("A reflection moves ten seconds before its owner.");
  await page
    .getByRole("button", { name: "Generate director plan" })
    .click();

  await expect
    .poll(() =>
      payloads.find((payload) => payload.action === "create_project"),
    )
    .toMatchObject({
      action: "create_project",
      content_locale: "en",
      response_locale: "en",
    });
});
