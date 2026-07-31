import { z } from "zod";

const projectId = z
  .string()
  .regex(/^cine_[a-z0-9][a-z0-9_-]{2,63}$/);
const shotId = z.enum(["shot_1", "shot_2", "shot_3"]);
const locale = z.enum(["zh-CN", "en"]);

const creativeBrief = z
  .object({
    theme: z.string().min(3).max(400),
    style: z.string().min(2).max(200),
    audience: z.string().min(2).max(200),
    duration_seconds: z.literal(30).optional(),
    aspect_ratio: z.literal("16:9").optional(),
    max_characters: z.literal(1).optional(),
    max_locations: z.literal(1).optional(),
    constraints: z.array(z.string().min(1).max(300)).max(10).default([]),
  })
  .strict();

const actionSchemas = {
  list_projects: z
    .object({
      action: z.literal("list_projects"),
      limit: z.number().int().min(1).max(100).default(50),
      cursor: z.string().min(1).max(2048).nullable().optional(),
    })
    .strict(),
  create_project: z
    .object({
      action: z.literal("create_project"),
      project_id: projectId,
      content_locale: locale.default("zh-CN"),
      brief: creativeBrief,
    })
    .strict(),
  get_project: z
    .object({
      action: z.literal("get_project"),
      project_id: projectId,
    })
    .strict(),
  generate_storyboards: z
    .object({
      action: z.literal("generate_storyboards"),
      project_id: projectId,
      confirm_cost: z.literal(true),
      force: z.boolean().default(false),
    })
    .strict(),
  review_storyboard: z
    .object({
      action: z.literal("review_storyboard"),
      project_id: projectId,
      shot_id: shotId,
      decision: z.enum(["approved", "rejected"]),
      reason: z.string().min(3).max(1000).optional(),
    })
    .strict()
    .superRefine((value, context) => {
      if (value.decision === "rejected" && !value.reason) {
        context.addIssue({
          code: "custom",
          path: ["reason"],
          message: "驳回故事板时必须填写原因",
        });
      }
    }),
  regenerate_rejected_storyboards: z
    .object({
      action: z.literal("regenerate_rejected_storyboards"),
      project_id: projectId,
      confirm_cost: z.literal(true),
    })
    .strict(),
  submit_video_task: z
    .object({
      action: z.literal("submit_video_task"),
      project_id: projectId,
      shot_id: shotId,
      confirm_cost: z.literal(true),
    })
    .strict(),
  refresh_video_task: z
    .object({
      action: z.literal("refresh_video_task"),
      project_id: projectId,
      shot_id: shotId,
    })
    .strict(),
  retry_video_task: z
    .object({
      action: z.literal("retry_video_task"),
      project_id: projectId,
      shot_id: shotId,
      confirm_cost: z.literal(true),
    })
    .strict(),
  archive_video_artifacts: z
    .object({
      action: z.literal("archive_video_artifacts"),
      project_id: projectId,
      shot_id: shotId,
      confirm_sandbox_cost: z.literal(true),
    })
    .strict(),
  refresh_video_artifacts: z
    .object({
      action: z.literal("refresh_video_artifacts"),
      project_id: projectId,
      shot_id: shotId,
    })
    .strict(),
  submit_assembly: z
    .object({
      action: z.literal("submit_assembly"),
      project_id: projectId,
      confirm_sandbox_cost: z.literal(true),
    })
    .strict(),
  refresh_assembly: z
    .object({
      action: z.literal("refresh_assembly"),
      project_id: projectId,
    })
    .strict(),
  retry_assembly: z
    .object({
      action: z.literal("retry_assembly"),
      project_id: projectId,
      confirm_sandbox_cost: z.literal(true),
    })
    .strict(),
  build_report: z
    .object({
      action: z.literal("build_report"),
      project_id: projectId,
    })
    .strict(),
  get_final_video_download: z
    .object({
      action: z.literal("get_final_video_download"),
      project_id: projectId,
      expires_seconds: z.number().int().min(60).max(3600).default(900),
    })
    .strict(),
  get_project_asset_download: z
    .object({
      action: z.literal("get_project_asset_download"),
      project_id: projectId,
      asset_type: z.enum(["storyboard", "manifest", "evaluation"]),
      shot_id: shotId.optional(),
      expires_seconds: z.number().int().min(60).max(3600).default(900),
    })
    .strict()
    .superRefine((value, context) => {
      const storyboard = value.asset_type === "storyboard";
      if (storyboard !== Boolean(value.shot_id)) {
        context.addIssue({
          code: "custom",
          path: ["shot_id"],
          message: "故事板必须指定 shot_id，报告不能指定 shot_id",
        });
      }
    }),
  save_preferences: z
    .object({
      action: z.literal("save_preferences"),
      content_locale: locale.optional(),
      preferences: z
        .object({
          visual_style: z.string().min(2).max(200).optional(),
          pacing: z.string().min(2).max(100).optional(),
          color_palette: z.string().min(2).max(100).optional(),
          aspect_ratio: z.string().min(2).max(20).optional(),
          camera_movement: z.string().min(2).max(100).optional(),
          content_avoidances: z
            .array(z.string().min(1).max(200))
            .max(10)
            .default([]),
        })
        .strict(),
    })
    .strict(),
  get_preferences: z
    .object({
      action: z.literal("get_preferences"),
      content_locale: locale.optional(),
    })
    .strict(),
};

export const allowedActions = new Set(Object.keys(actionSchemas));

export function parseAction(input) {
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new z.ZodError([
      {
        code: "custom",
        path: [],
        message: "请求必须是 JSON 对象",
      },
    ]);
  }
  const action = input.action;
  if (typeof action !== "string" || !allowedActions.has(action)) {
    throw new z.ZodError([
      {
        code: "custom",
        path: ["action"],
        message: "不支持的 action",
      },
    ]);
  }
  const responseLocale = locale.parse(
    input.response_locale || "zh-CN",
  );
  const actionInput = { ...input };
  delete actionInput.response_locale;
  const parsed = {
    ...actionSchemas[action].parse(actionInput),
    response_locale: responseLocale,
  };
  if (
    parsed.action === "save_preferences" &&
    Object.values(parsed.preferences).every(
      (value) =>
        value === undefined ||
        (Array.isArray(value) && value.length === 0),
    )
  ) {
    throw new z.ZodError([
      {
        code: "custom",
        path: ["preferences"],
        message: "至少填写一项偏好",
      },
    ]);
  }
  return parsed;
}
