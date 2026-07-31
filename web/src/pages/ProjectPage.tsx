import { FormEvent, useEffect, useRef, useState } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { AppShell } from "../components/AppShell";
import { CostDialog } from "../components/CostDialog";
import { StatusBadge } from "../components/StatusBadge";
import { api, ApiError } from "../lib/api";
import { useBackgroundTasks } from "../lib/backgroundTasks";
import { useI18n } from "../lib/i18n";
import {
  stageLabels,
  stageProgress,
  stages,
} from "../lib/stages";
import type {
  AgentPayload,
  ProjectActionResponse,
  ProjectSummary,
  Shot,
} from "../types";

interface PendingCost {
  payload: AgentPayload;
  title: string;
  description: string;
}

export function ProjectPage() {
  const { t } = useI18n();
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const { startTask, isProjectRunning } = useBackgroundTasks();
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [pollingExpired, setPollingExpired] = useState(false);
  const [pendingCost, setPendingCost] =
    useState<PendingCost | null>(null);
  const pollStarted = useRef(Date.now());
  const activePollKey = useRef("");

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () =>
      api.action<ProjectActionResponse>({
        action: "get_project",
        project_id: projectId,
      }),
    retry: (count, reason) =>
      !(reason instanceof ApiError && reason.status < 500) && count < 2,
  });

  const mutation = useMutation({
    mutationFn: (payload: AgentPayload) =>
      api.action<ProjectActionResponse>(payload),
    onSuccess: (response) => {
      if (response.project) {
        queryClient.setQueryData(
          ["project", projectId],
          response,
        );
      }
      setNotice(t("操作已提交，项目状态已更新。"));
      setError("");
    },
    onError: async (reason) => {
      setError(
        reason instanceof Error ? reason.message : t("操作失败"),
      );
      if (reason instanceof ApiError && reason.status === 409) {
        await queryClient.invalidateQueries({
          queryKey: ["project", projectId],
        });
      }
    },
  });

  const response = projectQuery.data;
  const project = response?.project;
  const backgroundTaskRunning = isProjectRunning(projectId);
  const projectBusy = mutation.isPending || backgroundTaskRunning;

  useEffect(() => {
    if (!project || projectBusy) return;

    let payload: AgentPayload | null = null;
    let pollKey = "";
    let baseDelay = 5000;
    if (response.allowed_actions.includes("refresh_video_task")) {
      const task = Object.entries(project.video_tasks).find(
        ([, value]) =>
          value.status === "queued" || value.status === "running",
      );
      if (task) {
        payload = {
          action: "refresh_video_task",
          project_id: projectId,
          shot_id: task[0],
        };
        pollKey = `video:${task[0]}:${task[1].task_id}`;
        baseDelay = 15000;
      }
    } else if (
      response.allowed_actions.includes("refresh_video_artifacts")
    ) {
      const task = Object.entries(project.archive_tasks).find(
        ([, value]) =>
          value.status === "queued" ||
          value.status === "running" ||
          value.status === "unknown",
      );
      if (task) {
        payload = {
          action: "refresh_video_artifacts",
          project_id: projectId,
          shot_id: task[0],
        };
        pollKey = `archive:${task[0]}:${task[1].task_id}`;
      }
    } else if (
      response.allowed_actions.includes("refresh_assembly")
    ) {
      payload = {
        action: "refresh_assembly",
        project_id: projectId,
      };
      pollKey = `assembly:${project.assembly?.task_id || "pending"}`;
    }
    if (!payload) return;

    if (activePollKey.current !== pollKey) {
      activePollKey.current = pollKey;
      pollStarted.current = Date.now();
      setPollingExpired(false);
    }
    if (Date.now() - pollStarted.current > 20 * 60 * 1000) {
      setPollingExpired(true);
      return;
    }

    const delay = document.hidden ? 30000 : baseDelay;
    const timer = window.setTimeout(
      () => mutation.mutate(payload as AgentPayload),
      delay,
    );
    return () => window.clearTimeout(timer);
  }, [
    project,
    projectId,
    response,
    projectBusy,
  ]);

  function requestCost(
    payload: AgentPayload,
    title: string,
    description: string,
  ) {
    if (projectBusy) return;
    setPendingCost({ payload, title, description });
  }

  if (projectQuery.isLoading) {
    return (
      <AppShell>
        <div className="page loading-page">{t("正在恢复项目状态…")}</div>
      </AppShell>
    );
  }
  if (projectQuery.error || !project || !response) {
    return (
      <AppShell>
        <div className="page error-page">
          <span className="eyebrow dark">PROJECT UNAVAILABLE</span>
          <h1>{t("无法打开这个项目")}</h1>
          <p>
            {projectQuery.error instanceof Error
              ? projectQuery.error.message
              : t("项目不存在或当前用户无权访问。")}
          </p>
          <Link to="/" className="button primary">
            {t("返回项目列表")}
          </Link>
        </div>
      </AppShell>
    );
  }

  const allowed = new Set(response.allowed_actions);
  const progress = stageProgress(project.stage);

  return (
    <AppShell>
      <div className="page project-workspace">
        <nav className="breadcrumb" aria-label={t("面包屑")}>
          <Link to="/">{t("项目")}</Link>
          <span>/</span>
          <span>{project.project_id}</span>
        </nav>

        <header className="project-header">
          <div>
            <span className="eyebrow dark">{project.project_id}</span>
            <h1>{project.brief.theme}</h1>
            <div className="header-badges">
              <StatusBadge value={project.approval_status} />
              <span className="stage-label">{t(stageLabels[project.stage])}</span>
              <span>
                {t("作品语言")} ·{" "}
                {project.content_locale === "en" ? "English" : t("简体中文")}
              </span>
              <span>30 SEC · 16:9 · 3 SHOTS</span>
            </div>
          </div>
          <button
            className="button ghost"
            onClick={() => {
              pollStarted.current = Date.now();
              setPollingExpired(false);
              projectQuery.refetch();
            }}
            disabled={projectQuery.isFetching}
          >
            {projectQuery.isFetching ? t("刷新中…") : t("刷新状态")}
          </button>
        </header>

        <ol className="stepper" aria-label={t("制作进度")}>
          {stages.map((stage, index) => (
            <li
              key={stage.id}
              className={
                index < progress
                  ? "complete"
                  : index === progress
                    ? "current"
                    : ""
              }
            >
              <span>{index < progress ? "✓" : index + 1}</span>
              <strong>{t(stage.label)}</strong>
            </li>
          ))}
        </ol>

        {notice && <p className="notice success">{notice}</p>}
        {error && <p className="notice error">{error}</p>}
        {pollingExpired && (
          <p className="notice">
            {t(
              "已停止自动查询，但任务不一定失败。请使用“刷新状态”继续检查。",
            )}
          </p>
        )}

        <section className="workspace-section brief-section">
          <div className="section-heading">
            <div>
              <span className="section-number">01</span>
              <h2>{t("创意与导演方案")}</h2>
            </div>
            <span>{project.brief.style}</span>
          </div>
          <div className="brief-grid">
            <article className="brief-card">
              <span className="eyebrow dark">CREATIVE BRIEF</span>
              <h3>{project.brief.theme}</h3>
              <dl>
                <div>
                  <dt>{t("观众")}</dt>
                  <dd>{project.brief.audience}</dd>
                </div>
                <div>
                  <dt>{t("约束")}</dt>
                  <dd>{project.brief.constraints.join(" · ")}</dd>
                </div>
              </dl>
            </article>
            <article className="synopsis-card">
              <span className="eyebrow">DIRECTOR'S NOTE</span>
              <p>{project.plan?.synopsis || t("导演正在构思方案。")}</p>
            </article>
          </div>
          {project.plan && (
            <div className="shot-list">
              {project.plan.shots.map((shot, index) => (
                <ShotPlan key={shot.shot_id} shot={shot} index={index} />
              ))}
            </div>
          )}
        </section>

        <section className="workspace-section">
          <div className="section-heading">
            <div>
              <span className="section-number">02</span>
              <h2>{t("分镜与人工审核")}</h2>
            </div>
            <StatusBadge value={project.approval_status} />
          </div>
          {Object.keys(project.storyboards).length === 0 ? (
            <div className="action-callout">
              <div>
                <h3>{t("导演方案已经就绪")}</h3>
                <p>{t("下一步将调用图片模型生成三张分镜。")}</p>
                <p className="action-hint">
                  {t("生成完成后，可在每张分镜上分别选择驳回或批准。")}
                </p>
              </div>
              <button
                className="button primary"
                disabled={
                  projectBusy || !allowed.has("generate_storyboards")
                }
                onClick={() =>
                  requestCost(
                    {
                      action: "generate_storyboards",
                      project_id: projectId,
                      confirm_cost: true,
                      force: false,
                    },
                    t("生成三张分镜"),
                    t("该操作会调用方舟图片模型并产生费用。"),
                  )
                }
              >
                {t("生成分镜")}
              </button>
            </div>
          ) : (
            <div className="storyboard-grid">
              {(project.plan?.shots || []).map((shot) => (
                <StoryboardCard
                  key={shot.shot_id}
                  project={project}
                  shot={shot}
                  allowed={allowed}
                  busy={projectBusy}
                  onAction={(payload) => mutation.mutate(payload)}
                />
              ))}
            </div>
          )}
          {allowed.has("regenerate_rejected_storyboards") && (
            <div className="section-footer">
              <button
                className="button primary"
                disabled={projectBusy}
                onClick={() =>
                  requestCost(
                    {
                      action: "regenerate_rejected_storyboards",
                      project_id: projectId,
                      confirm_cost: true,
                    },
                    t("重新生成被驳回的分镜"),
                    t("审核意见会加入提示词，并再次调用图片模型。"),
                  )
                }
              >
                {t("重生成被驳回镜头")}
              </button>
            </div>
          )}
        </section>

        <section className="workspace-section">
          <div className="section-heading">
            <div>
              <span className="section-number">03</span>
              <h2>{t("视频生成与素材归档")}</h2>
            </div>
            <span>SEEDANCE · SANDBOX · TOS</span>
          </div>
          <div className="task-list">
            {(project.plan?.shots || []).map((shot) => (
              <VideoTaskRow
                key={shot.shot_id}
                project={project}
                shot={shot}
                allowed={allowed}
                canSubmit={
                  allowed.has("submit_video_task") &&
                  project.plan?.shots.find(
                    (candidate) =>
                      !project.video_tasks[candidate.shot_id],
                  )?.shot_id === shot.shot_id
                }
                busy={projectBusy}
                onAction={(payload) => mutation.mutate(payload)}
                onCost={requestCost}
              />
            ))}
          </div>
        </section>

        <section className="workspace-section delivery-section">
          <div className="section-heading">
            <div>
              <span className="section-number">04</span>
              <h2>{t("自动剪辑与最终交付")}</h2>
            </div>
            {project.assembly && (
              <StatusBadge value={project.assembly.status} />
            )}
          </div>
          <DeliveryPanel
            project={project}
            allowed={allowed}
            busy={projectBusy}
            onAction={async (payload) => mutation.mutateAsync(payload)}
            onCost={requestCost}
          />
        </section>
      </div>

      <CostDialog
        open={Boolean(pendingCost)}
        title={pendingCost?.title || ""}
        description={pendingCost?.description || ""}
        onCancel={() => setPendingCost(null)}
        onConfirm={() => {
          if (!pendingCost) return;
          const task = pendingCost;
          const started = startTask({
            payload: task.payload,
            projectId,
            title: task.title,
          });
          setPendingCost(null);
          if (started) {
            setNotice(
              t("任务已转入后台处理。完成后会在这里提醒你。"),
            );
            setError("");
          }
        }}
      />
    </AppShell>
  );
}

function ShotPlan({ shot, index }: { shot: Shot; index: number }) {
  return (
    <article className="shot-plan">
      <div className="shot-index">
        <span>SHOT</span>
        <strong>{String(index + 1).padStart(2, "0")}</strong>
      </div>
      <div>
        <div className="shot-tags">
          <span>{shot.duration_seconds}s</span>
          <span>{shot.shot_size}</span>
          <span>{shot.camera_movement}</span>
        </div>
        <h3>{shot.action}</h3>
        <p>{shot.scene_description}</p>
      </div>
    </article>
  );
}

function StoryboardCard({
  project,
  shot,
  allowed,
  busy,
  onAction,
}: {
  project: ProjectSummary;
  shot: Shot;
  allowed: Set<string>;
  busy: boolean;
  onAction: (payload: AgentPayload) => void;
}) {
  const { t } = useI18n();
  const asset = useQuery({
    queryKey: ["storyboard", project.project_id, shot.shot_id],
    queryFn: () =>
      api.action<{
        download_url: string;
        expires_at: string;
      }>({
        action: "get_project_asset_download",
        project_id: project.project_id,
        asset_type: "storyboard",
        shot_id: shot.shot_id,
        expires_seconds: 900,
      }),
    staleTime: 12 * 60 * 1000,
    enabled: Boolean(project.storyboards[shot.shot_id]),
  });
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const decision = project.review_decisions[shot.shot_id];

  return (
    <article className="storyboard-card">
      <div className="storyboard-image">
        {asset.data?.download_url ? (
          <img
            src={asset.data.download_url}
            alt={`${shot.shot_id} ${t("分镜")}`}
            onError={() => asset.refetch()}
          />
        ) : (
          <div className="image-placeholder">
            {asset.isLoading ? t("加载分镜…") : t("分镜不可用")}
          </div>
        )}
        <span>{shot.shot_id.replace("_", " ").toUpperCase()}</span>
      </div>
      <div className="storyboard-body">
        <div className="storyboard-title">
          <h3>{shot.action}</h3>
          {decision && <StatusBadge value={decision} />}
        </div>
        {rejecting ? (
          <form
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              onAction({
                action: "review_storyboard",
                project_id: project.project_id,
                shot_id: shot.shot_id,
                decision: "rejected",
                reason,
              });
              setRejecting(false);
            }}
          >
            <textarea
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              minLength={3}
              maxLength={1000}
              placeholder={t("描述需要修正的构图、角色或连续性问题")}
              required
              rows={3}
            />
            <div className="review-actions">
              <button
                type="button"
                className="button ghost compact"
                onClick={() => setRejecting(false)}
              >
                {t("取消")}
              </button>
              <button className="button danger compact" disabled={busy}>
                {t("提交驳回")}
              </button>
            </div>
          </form>
        ) : (
          <div className="review-actions">
            <button
              className="button ghost compact"
              disabled={!allowed.has("review_storyboard") || busy}
              onClick={() => setRejecting(true)}
            >
              {t("驳回")}
            </button>
            <button
              className="button secondary compact"
              disabled={!allowed.has("review_storyboard") || busy}
              onClick={() =>
                onAction({
                  action: "review_storyboard",
                  project_id: project.project_id,
                  shot_id: shot.shot_id,
                  decision: "approved",
                })
              }
            >
              {t("批准镜头")}
            </button>
          </div>
        )}
        <p>{shot.continuity_notes}</p>
      </div>
    </article>
  );
}

function VideoTaskRow({
  project,
  shot,
  allowed,
  canSubmit,
  busy,
  onAction,
  onCost,
}: {
  project: ProjectSummary;
  shot: Shot;
  allowed: Set<string>;
  canSubmit: boolean;
  busy: boolean;
  onAction: (payload: AgentPayload) => void;
  onCost: (
    payload: AgentPayload,
    title: string,
    description: string,
  ) => void;
}) {
  const { t } = useI18n();
  const task = project.video_tasks[shot.shot_id];
  const archive = project.archive_tasks[shot.shot_id];
  const archived =
    project.archived_clip_shot_ids.includes(shot.shot_id) &&
    project.archived_last_frame_shot_ids.includes(shot.shot_id);
  return (
    <article className="task-row">
      <div className="task-number">{shot.shot_id.slice(-1)}</div>
      <div className="task-main">
        <strong>{shot.action}</strong>
        <span>
          {task
            ? `${t("视频任务")} ${task.task_id}`
            : t("等待提交视频生成任务")}
        </span>
      </div>
      <div className="task-state">
        {task && <StatusBadge value={task.status} />}
        {archive && <StatusBadge value={archive.status} />}
        {archived && (
          <span className="archive-complete">{t("已归档 TOS")}</span>
        )}
      </div>
      <div className="task-actions">
        {!task && (
          <button
            className="button secondary compact"
            disabled={!canSubmit || busy}
            onClick={() =>
              onCost(
                {
                  action: "submit_video_task",
                  project_id: project.project_id,
                  shot_id: shot.shot_id,
                  confirm_cost: true,
                },
                `${t("生成视频")} · ${shot.shot_id}`,
                t("该操作会提交真实视频生成任务并产生模型费用。"),
              )
            }
          >
            {t("生成视频")}
          </button>
        )}
        {task?.status === "failed" && (
          <button
            className="button danger compact"
            disabled={!allowed.has("retry_video_task") || busy}
            onClick={() =>
              onCost(
                {
                  action: "retry_video_task",
                  project_id: project.project_id,
                  shot_id: shot.shot_id,
                  confirm_cost: true,
                },
                `${t("重试视频")} · ${shot.shot_id}`,
                t("重试会再次调用视频模型并产生费用。"),
              )
            }
          >
            {t("重试视频")}
          </button>
        )}
        {task?.status === "succeeded" &&
          !archived &&
          (!archive || archive.status === "failed") && (
          <button
            className="button secondary compact"
            disabled={!allowed.has("archive_video_artifacts") || busy}
            onClick={() =>
              onCost(
                {
                  action: "archive_video_artifacts",
                  project_id: project.project_id,
                  shot_id: shot.shot_id,
                  confirm_sandbox_cost: true,
                },
                `${
                  t(archive ? "重新归档" : "归档素材")
                } · ${shot.shot_id}`,
                t("Sandbox 将下载、校验并写入私有 TOS，会产生计算费用。"),
              )
            }
          >
            {t(archive ? "重新归档" : "归档素材")}
          </button>
        )}
        {(task?.status === "queued" || task?.status === "running") && (
          <button
            className="button ghost compact"
            disabled={busy}
            onClick={() =>
              onAction({
                action: "refresh_video_task",
                project_id: project.project_id,
                shot_id: shot.shot_id,
              })
            }
          >
            {t("刷新")}
          </button>
        )}
      </div>
    </article>
  );
}

function DeliveryPanel({
  project,
  allowed,
  busy,
  onAction,
  onCost,
}: {
  project: ProjectSummary;
  allowed: Set<string>;
  busy: boolean;
  onAction: (payload: AgentPayload) => Promise<unknown>;
  onCost: (
    payload: AgentPayload,
    title: string,
    description: string,
  ) => void;
}) {
  const { t } = useI18n();
  const [videoUrl, setVideoUrl] = useState("");
  const [report, setReport] = useState<{
    overall_status: string;
    passed: number;
    failed: number;
  } | null>(null);

  if (!project.assembly) {
    return (
      <div className="action-callout dark-callout">
        <div>
          <h3>{t("将三个镜头剪成约 30 秒成片")}</h3>
          <p>{t("Sandbox 会统一编码、音轨和帧率，并生成最终 Manifest。")}</p>
        </div>
        <button
          className="button light"
          disabled={!allowed.has("submit_assembly") || busy}
          onClick={() =>
            onCost(
              {
                action: "submit_assembly",
                project_id: project.project_id,
                confirm_sandbox_cost: true,
              },
              t("提交最终拼接"),
              t("Sandbox 将运行 FFmpeg 拼接三个镜头，会产生计算费用。"),
            )
          }
        >
          {t("开始自动剪辑")}
        </button>
      </div>
    );
  }

  return (
    <div className="delivery-grid">
      <div className="video-stage">
        {videoUrl ? (
          <video src={videoUrl} controls playsInline />
        ) : (
          <div className="video-placeholder">
            <span>30s</span>
            <strong>
              {project.assembly.status === "succeeded"
                ? t("成片已就绪")
                : t("Sandbox 正在剪辑")}
            </strong>
          </div>
        )}
      </div>
      <div className="delivery-actions">
        <StatusBadge value={project.assembly.status} />
        <h3>{t("最终短片")}</h3>
        <p>
          {project.assembly.output_available
            ? t("已通过 FFprobe 与 SHA-256 校验，可安全播放和下载。")
            : t("完成后将在这里提供最终 MP4。")}
        </p>
        {project.assembly.status === "failed" && (
          <button
            className="button danger"
            disabled={!allowed.has("retry_assembly") || busy}
            onClick={() =>
              onCost(
                {
                  action: "retry_assembly",
                  project_id: project.project_id,
                  confirm_sandbox_cost: true,
                },
                t("重试最终拼接"),
                t("该操作会再次运行 Sandbox FFmpeg 任务。"),
              )
            }
          >
            {t("重试拼接")}
          </button>
        )}
        {allowed.has("build_report") && (
          <button
            className="button secondary"
            disabled={busy}
            onClick={async () => {
              const result = (await onAction({
                action: "build_report",
                project_id: project.project_id,
              })) as ProjectActionResponse;
              if (result.delivery) setReport(result.delivery);
            }}
          >
            {t("生成 Manifest 与评测")}
          </button>
        )}
        {allowed.has("get_final_video_download") && (
          <button
            className="button primary"
            disabled={busy}
            onClick={async () => {
              const result = (await api.action<{
                download_url: string;
              }>({
                action: "get_final_video_download",
                project_id: project.project_id,
                expires_seconds: 900,
              })) as { download_url: string };
              setVideoUrl(result.download_url);
            }}
          >
            {t("播放最终成片")}
          </button>
        )}
        {videoUrl && (
          <a
            className="button ghost"
            href={videoUrl}
            target="_blank"
            rel="noreferrer"
          >
            {t("下载 MP4")}
          </a>
        )}
        {report && (
          <div className="report-result">
            <strong>
              {t("评测：")}
              {report.overall_status}
            </strong>
            <span>
              {report.passed} {t("通过")} · {report.failed} {t("未通过")}
            </span>
          </div>
        )}
        {project.stage === "assembled" && (
          <div className="report-links">
            {(["manifest", "evaluation"] as const).map((assetType) => (
              <button
                key={assetType}
                className="text-button"
                onClick={async () => {
                  const result = await api.action<{
                    download_url: string;
                  }>({
                    action: "get_project_asset_download",
                    project_id: project.project_id,
                    asset_type: assetType,
                    expires_seconds: 900,
                  });
                  window.open(
                    result.download_url,
                    "_blank",
                    "noopener,noreferrer",
                  );
                }}
              >
                {t(
                  assetType === "manifest"
                    ? "下载项目清单"
                    : "下载评测报告",
                )}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
