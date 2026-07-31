import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Link,
  useNavigate,
  useSearchParams,
} from "react-router-dom";

import { AppShell } from "../components/AppShell";
import { StatusBadge } from "../components/StatusBadge";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { stageLabels } from "../lib/stages";
import type { AgentPayload } from "../types";

function splitLines(value: string) {
  return value
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function DashboardPage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.projects(),
  });
  const [showCreate, setShowCreate] = useState(false);
  const showPreferences = searchParams.get("panel") === "preferences";
  const [openId, setOpenId] = useState("");
  const [error, setError] = useState("");

  const action = useMutation({
    mutationFn: (payload: AgentPayload) => api.action(payload),
    onError: (reason) =>
      setError(reason instanceof Error ? reason.message : t("操作失败")),
  });

  function openProject(event: FormEvent) {
    event.preventDefault();
    if (openId.trim()) navigate(`/projects/${openId.trim()}`);
  }

  return (
    <AppShell>
      <div className="page dashboard">
        <section className="hero-row">
          <div>
            <span className="eyebrow dark">DIRECTOR WORKSPACE</span>
            <h1>{t("你的短片项目")}</h1>
            <p className="muted">
              {t("从创意 Brief 出发，逐步完成故事板、镜头与最终成片。")}
            </p>
          </div>
          <div className="hero-actions">
            <button
              className="button primary"
              onClick={() => setShowCreate(true)}
            >
              {t("＋ 新建短片")}
            </button>
          </div>
        </section>

        <form className="open-project" onSubmit={openProject}>
          <label htmlFor="open-project-id">{t("已有项目 ID")}</label>
          <input
            id="open-project-id"
            value={openId}
            onChange={(event) => setOpenId(event.target.value)}
            placeholder="cine_example_01"
            pattern="cine_[a-z0-9][a-z0-9_-]{2,63}"
          />
          <button className="button secondary">{t("打开项目")}</button>
        </form>

        {error && <p className="notice error">{error}</p>}
        {projects.isLoading && (
          <div className="loading-card">{t("读取项目中…")}</div>
        )}
        {projects.error && (
          <div className="notice error">
            {projects.error instanceof Error
              ? projects.error.message
              : t("无法读取项目")}
          </div>
        )}
        <section className="project-grid" aria-label={t("项目列表")}>
          {projects.data?.projects.map((project, index) => (
            <Link
              to={`/projects/${project.project_id}`}
              className="project-card"
              key={project.project_id}
            >
              <div className={`project-poster poster-${(index % 4) + 1}`}>
                <span>{String(index + 1).padStart(2, "0")}</span>
                <div className="poster-lines" />
              </div>
              <div className="project-card-body">
                <div className="card-kicker">
                  <StatusBadge value={project.approval_status} />
                  <span>v{project.state_version}</span>
                </div>
                <h2>{project.theme}</h2>
                <p>{project.project_id}</p>
                <div className="project-meta">
                  <span>{t(stageLabels[project.stage])}</span>
                  <span>
                    {project.content_locale === "en"
                      ? "EN"
                      : "中文"}
                  </span>
                  <span>{project.shot_count || 3} SHOTS</span>
                </div>
              </div>
            </Link>
          ))}
          {!projects.isLoading && projects.data?.projects.length === 0 && (
            <button
              className="project-card empty-project"
              onClick={() => setShowCreate(true)}
            >
              <span>＋</span>
              <strong>{t("创建第一支短片")}</strong>
              <small>{t("从一句创意开始")}</small>
            </button>
          )}
        </section>
      </div>

      {showCreate && (
        <CreateProjectPanel
          busy={action.isPending}
          onClose={() => setShowCreate(false)}
          onSubmit={async (payload) => {
            const response = await action.mutateAsync(payload);
            await queryClient.invalidateQueries({ queryKey: ["projects"] });
            navigate(`/projects/${response.project_id}`);
          }}
        />
      )}
      {showPreferences && (
        <PreferencesPanel
          busy={action.isPending}
          onClose={() => {
            const next = new URLSearchParams(searchParams);
            next.delete("panel");
            setSearchParams(next, { replace: true });
          }}
          onSubmit={async (payload) => {
            await action.mutateAsync(payload);
            const next = new URLSearchParams(searchParams);
            next.delete("panel");
            setSearchParams(next, { replace: true });
          }}
        />
      )}
    </AppShell>
  );
}

function CreateProjectPanel({
  busy,
  onClose,
  onSubmit,
}: {
  busy: boolean;
  onClose: () => void;
  onSubmit: (payload: AgentPayload) => Promise<void>;
}) {
  const { locale, t } = useI18n();
  const [projectId, setProjectId] = useState(
    `cine_${new Date().toISOString().slice(0, 10).replaceAll("-", "")}_`,
  );
  const [theme, setTheme] = useState("");
  const [style, setStyle] = useState(t("写实电影感、克制的科幻悬疑"));
  const [audience, setAudience] = useState(t("喜欢悬疑短片的年轻观众"));
  const [constraints, setConstraints] = useState(
    t("保持单角色和单场景\n不出现血腥画面"),
  );
  const [contentLocale, setContentLocale] = useState(locale);

  return (
    <div className="drawer-backdrop" role="presentation">
      <aside className="drawer" aria-label={t("新建短片")}>
        <header>
          <div>
            <span className="eyebrow dark">NEW PROJECT</span>
            <h2>{t("写下你的短片创意")}</h2>
          </div>
          <button
            className="icon-button"
            onClick={onClose}
            aria-label={t("关闭")}
          >
            ×
          </button>
        </header>
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            await onSubmit({
              action: "create_project",
              project_id: projectId,
              content_locale: contentLocale,
              brief: {
                theme,
                style,
                audience,
                constraints: splitLines(constraints),
              },
            });
          }}
        >
          <label>
            {t("项目 ID")}
            <input
              value={projectId}
              onChange={(event) => setProjectId(event.target.value)}
              pattern="cine_[a-z0-9][a-z0-9_-]{2,63}"
              required
            />
          </label>
          <label>
            {t("作品语言")}
            <select
              value={contentLocale}
              onChange={(event) =>
                setContentLocale(event.target.value as "zh-CN" | "en")
              }
            >
              <option value="zh-CN">{t("简体中文")}</option>
              <option value="en">English</option>
            </select>
            <small>
              {t("作品语言创建后不可更改，导演方案和生成提示词将使用该语言。")}
            </small>
          </label>
          <label>
            {t("创意主题")}
            <textarea
              value={theme}
              onChange={(event) => setTheme(event.target.value)}
              placeholder={t(
                "例如：凌晨的植物园里，女孩发现池水倒影比自己提前十秒行动。",
              )}
              minLength={3}
              maxLength={400}
              rows={4}
              required
            />
          </label>
          <label>
            {t("视觉风格")}
            <input
              value={style}
              onChange={(event) => setStyle(event.target.value)}
              required
            />
          </label>
          <label>
            {t("目标观众")}
            <input
              value={audience}
              onChange={(event) => setAudience(event.target.value)}
              required
            />
          </label>
          <label>
            {t("创作约束（每行一项）")}
            <textarea
              value={constraints}
              onChange={(event) => setConstraints(event.target.value)}
              rows={4}
            />
          </label>
          <div className="drawer-actions">
            <button type="button" className="button ghost" onClick={onClose}>
              {t("取消")}
            </button>
            <button className="button primary" disabled={busy}>
              {busy ? t("导演构思中…") : t("生成导演方案")}
            </button>
          </div>
        </form>
      </aside>
    </div>
  );
}

function PreferencesPanel({
  busy,
  onClose,
  onSubmit,
}: {
  busy: boolean;
  onClose: () => void;
  onSubmit: (payload: AgentPayload) => Promise<void>;
}) {
  const { locale, t } = useI18n();
  const [visualStyle, setVisualStyle] = useState(t("写实电影感"));
  const [pacing, setPacing] = useState(t("慢节奏"));
  const [palette, setPalette] = useState(t("冷蓝色调"));
  const [camera, setCamera] = useState(t("固定镜头与缓慢推进"));
  const [avoidances, setAvoidances] = useState(
    t("避免血腥画面\n避免快速手持晃动"),
  );

  return (
    <div className="drawer-backdrop">
      <aside className="drawer">
        <header>
          <div>
            <span className="eyebrow dark">MEMORY</span>
            <h2>{t("长期审美偏好")}</h2>
          </div>
          <button
            className="icon-button"
            onClick={onClose}
            aria-label={t("关闭")}
          >
            ×
          </button>
        </header>
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            await onSubmit({
              action: "save_preferences",
              content_locale: locale,
              preferences: {
                visual_style: visualStyle,
                pacing,
                color_palette: palette,
                aspect_ratio: "16:9",
                camera_movement: camera,
                content_avoidances: splitLines(avoidances),
              },
            });
          }}
        >
          <label>
            {t("视觉质感")}
            <input
              value={visualStyle}
              onChange={(event) => setVisualStyle(event.target.value)}
            />
          </label>
          <label>
            {t("节奏")}
            <input value={pacing} onChange={(event) => setPacing(event.target.value)} />
          </label>
          <label>
            {t("色彩")}
            <input value={palette} onChange={(event) => setPalette(event.target.value)} />
          </label>
          <label>
            {t("运镜偏好")}
            <input value={camera} onChange={(event) => setCamera(event.target.value)} />
          </label>
          <label>
            {t("避免内容（每行一项）")}
            <textarea
              value={avoidances}
              onChange={(event) => setAvoidances(event.target.value)}
              rows={4}
            />
          </label>
          <div className="drawer-actions">
            <button type="button" className="button ghost" onClick={onClose}>
              {t("取消")}
            </button>
            <button className="button primary" disabled={busy}>
              {busy ? t("保存中…") : t("保存到 Memory")}
            </button>
          </div>
        </form>
      </aside>
    </div>
  );
}
