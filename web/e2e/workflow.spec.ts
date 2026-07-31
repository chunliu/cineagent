import { expect, test, type Page } from "@playwright/test";
import type { ProjectSummary } from "../src/types";

const project: ProjectSummary = {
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
      storyboard_prompt: "分镜提示词",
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
  currentProject = project,
  allowedActions = ["get_project", "generate_storyboards"],
  delayedAction?: { action: string; milliseconds: number },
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
    if (delayedAction?.action === payload.action) {
      await new Promise((resolve) =>
        setTimeout(resolve, delayedAction.milliseconds),
      );
    }
    if (payload.action === "get_project_asset_download") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          download_url:
            "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1600' height='900'/%3E",
          expires_at: "2099-01-01T00:00:00Z",
        }),
      });
    }
    if (payload.action === "list_projects") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ok: true,
          action: "list_projects",
          projects: [
            {
              project_id: currentProject.project_id,
              content_locale: currentProject.content_locale,
              theme: currentProject.brief.theme,
              stage: currentProject.stage,
              approval_status: currentProject.approval_status,
              shot_count: 3,
              state_version: 1,
              allowed_actions: allowedActions,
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
        project_id: currentProject.project_id,
        stage: currentProject.stage,
        approval_status: currentProject.approval_status,
        allowed_actions: allowedActions,
        project: currentProject,
      }),
    });
  });
}

test("moves a paid long-running request into the background", async ({
  page,
}) => {
  await mockApi(
    page,
    undefined,
    project,
    ["get_project", "generate_storyboards"],
    { action: "generate_storyboards", milliseconds: 900 },
  );
  await page.goto("/projects/cine_ui_smoke_01");

  await page.getByRole("button", { name: "生成分镜" }).click();
  await page.getByRole("button", { name: "确认并继续" }).click();

  await expect(
    page.getByRole("heading", { name: "生成三张分镜" }),
  ).not.toBeVisible();
  await expect(page.getByText("后台处理中")).toBeVisible();
  await page.getByRole("link", { name: "返回项目列表" }).click();
  await expect(
    page.getByRole("heading", { name: "你的短片项目" }),
  ).toBeVisible();
  await expect(page.getByText("任务已完成")).toBeVisible();
  await expect(page.getByRole("link", { name: "查看项目" })).toBeVisible();
});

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
  await page.getByRole("button", { name: "生成分镜" }).click();
  await expect(
    page.getByRole("heading", { name: "生成三张分镜" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "取消" }).click();
  await expect(
    page.getByRole("heading", { name: "生成三张分镜" }),
  ).not.toBeVisible();
});

test("shows per-shot rejection controls after storyboards are generated", async ({
  page,
}) => {
  const payloads: Record<string, unknown>[] = [];
  const reviewProject: ProjectSummary = {
    ...project,
    stage: "storyboards_ready",
    storyboards: Object.fromEntries(
      project.plan.shots.map((shot) => [
        shot.shot_id,
        {
          sha256: `${shot.shot_id}-sha256`,
          size_bytes: 1024,
          content_type: "image/jpeg",
        },
      ]),
    ),
  };
  await mockApi(
    page,
    (payload) => payloads.push(payload),
    reviewProject,
    ["get_project", "get_project_asset_download", "review_storyboard"],
  );
  await page.goto("/projects/cine_ui_smoke_01");

  await expect(page.getByRole("button", { name: "驳回" })).toHaveCount(3);
  await expect(page.getByRole("button", { name: "批准镜头" })).toHaveCount(3);

  await page.getByRole("button", { name: "驳回" }).first().click();
  await page
    .getByPlaceholder("描述需要修正的构图、角色或连续性问题")
    .fill("保持角色外观一致，并减少画面中的第二个人物。");
  await page.getByRole("button", { name: "提交驳回" }).click();

  await expect.poll(() =>
    payloads.some(
      (payload) =>
        payload.action === "review_storyboard" &&
        payload.shot_id === "shot_1" &&
        payload.decision === "rejected",
    ),
  ).toBe(true);
});

test("keeps all six production steps on one row without text overlap", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/projects/cine_ui_smoke_01");

  const steps = page.locator(".stepper > li");
  await expect(steps).toHaveCount(6);
  const boxes = await steps.evaluateAll((elements) =>
    elements.map((element) => {
      const circle = element.querySelector("span")!.getBoundingClientRect();
      const label = element.querySelector("strong")!.getBoundingClientRect();
      return {
        top: element.getBoundingClientRect().top,
        circleRight: circle.right,
        labelLeft: label.left,
      };
    }),
  );
  expect(new Set(boxes.map((box) => Math.round(box.top))).size).toBe(1);
  for (const box of boxes) {
    expect(box.labelLeft).toBeGreaterThanOrEqual(box.circleRight);
  }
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
  await mockApi(
    page,
    (payload) => payloads.push(payload),
    project,
    ["get_project", "generate_storyboards"],
    { action: "create_project", milliseconds: 900 },
  );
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

  await expect(page.getByLabel("New short film")).not.toBeVisible();
  await expect(page.getByText("Running in background")).toBeVisible();

  await expect
    .poll(() =>
      payloads.find((payload) => payload.action === "create_project"),
    )
    .toMatchObject({
      action: "create_project",
      content_locale: "en",
      response_locale: "en",
    });
  await expect(page.getByText("Task completed")).toBeVisible();
  await expect(page.getByRole("link", { name: "View project" })).toHaveAttribute(
    "href",
    "/projects/cine_english_ui_test",
  );
});
