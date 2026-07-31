export type ProjectStage =
  | "brief_received"
  | "plan_ready"
  | "storyboards_ready"
  | "storyboards_approved"
  | "videos_submitted"
  | "videos_ready"
  | "assembled";

export type SupportedLocale = "zh-CN" | "en";

export type TaskStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "unknown";

export interface CreativeBrief {
  theme: string;
  style: string;
  audience: string;
  duration_seconds: 30;
  aspect_ratio: "16:9";
  max_characters: 1;
  max_locations: 1;
  constraints: string[];
}

export interface Shot {
  shot_id: "shot_1" | "shot_2" | "shot_3";
  duration_seconds: number;
  location_id: string;
  scene_description: string;
  character_id: string;
  character_description: string;
  action: string;
  shot_size: string;
  camera_angle: string;
  camera_movement: string;
  lighting: string;
  continuity_notes: string;
  storyboard_prompt: string;
  video_prompt: string;
}

export interface ProjectSummary {
  project_id: string;
  content_locale: SupportedLocale;
  stage: ProjectStage;
  approval_status: "pending" | "partial" | "approved" | "rejected";
  brief: CreativeBrief;
  plan: { synopsis: string; shots: Shot[] } | null;
  shot_count: number;
  storyboards: Record<
    string,
    {
      sha256: string | null;
      size_bytes: number | null;
      content_type: string | null;
    }
  >;
  approved_shot_ids: string[];
  review_decisions: Record<string, string>;
  video_tasks: Record<
    string,
    {
      task_id: string;
      model: string;
      status: TaskStatus;
      video_url_available: boolean;
      last_frame_url_available: boolean;
      error_code: string | null;
    }
  >;
  archive_tasks: Record<
    string,
    {
      task_id: string;
      status: TaskStatus;
      error_code: string | null;
    }
  >;
  archived_clip_shot_ids: string[];
  archived_last_frame_shot_ids: string[];
  assembly: {
    task_id: string;
    status: TaskStatus;
    output_available: boolean;
    error_code: string | null;
  } | null;
  last_error_available: boolean;
}

export interface ProjectActionResponse {
  ok: true;
  action: string;
  project_id: string;
  stage: ProjectStage;
  approval_status: string;
  allowed_actions: string[];
  project: ProjectSummary;
  request_id?: string;
  runtime_session_id?: string;
  delivery?: {
    overall_status: string;
    passed: number;
    failed: number;
  };
}

export interface ProjectListItem {
  project_id: string;
  content_locale: SupportedLocale;
  theme: string;
  stage: ProjectStage;
  approval_status: string;
  shot_count: number;
  state_version: number;
  allowed_actions: string[];
}

export interface ListProjectsResponse {
  ok: true;
  action: "list_projects";
  projects: ProjectListItem[];
  next_cursor: string | null;
}

export interface CinematicPreferences {
  visual_style?: string | null;
  pacing?: string | null;
  color_palette?: string | null;
  aspect_ratio?: string | null;
  camera_movement?: string | null;
  content_avoidances: string[];
}

export interface GetPreferencesResponse {
  action: "get_preferences";
  status: "found" | "empty";
  preferences: CinematicPreferences | null;
  session_id: string;
}

export type AgentPayload = Record<string, unknown> & { action: string };
