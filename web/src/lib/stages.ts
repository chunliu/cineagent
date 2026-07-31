import type { ProjectStage } from "../types";

export const stages: Array<{
  id: ProjectStage;
  label: string;
}> = [
  { id: "plan_ready", label: "导演方案" },
  { id: "storyboards_ready", label: "故事板审核" },
  { id: "storyboards_approved", label: "视频生成" },
  { id: "videos_submitted", label: "视频生成" },
  { id: "videos_ready", label: "自动剪辑" },
  { id: "assembled", label: "最终交付" },
];

const stageOrder: Record<ProjectStage, number> = {
  brief_received: 0,
  plan_ready: 1,
  storyboards_ready: 2,
  storyboards_approved: 3,
  videos_submitted: 3,
  videos_ready: 4,
  assembled: 5,
};

export function stageProgress(stage: ProjectStage) {
  return stageOrder[stage];
}

export const stageLabels: Record<ProjectStage, string> = {
  brief_received: "已收到创意",
  plan_ready: "导演方案就绪",
  storyboards_ready: "故事板待审核",
  storyboards_approved: "故事板已批准",
  videos_submitted: "视频生成中",
  videos_ready: "视频片段已就绪",
  assembled: "短片已完成",
};
