import { Link } from "react-router-dom";

import { useBackgroundTasks } from "../lib/backgroundTasks";
import { useI18n } from "../lib/i18n";

export function BackgroundTaskCenter() {
  const { tasks, dismissTask } = useBackgroundTasks();
  const { t } = useI18n();

  if (!tasks.length) return null;

  return (
    <aside
      className="background-task-center"
      aria-label={t("后台任务")}
      aria-live="polite"
    >
      {tasks.slice(0, 6).map((task) => (
        <article
          className={`background-task-card ${task.status}`}
          key={task.id}
        >
          <span className="background-task-status" aria-hidden="true">
            {task.status === "running" ? "" : task.status === "succeeded" ? "✓" : "!"}
          </span>
          <div className="background-task-copy">
            <strong>
              {task.status === "running"
                ? t("后台处理中")
                : task.status === "succeeded"
                  ? t("任务已完成")
                  : t("任务失败")}
            </strong>
            <p>{task.title}</p>
            {task.status === "running" ? (
              <small>{t("你可以继续浏览或处理其他项目。")}</small>
            ) : task.error ? (
              <small>{task.error}</small>
            ) : null}
            <div className="background-task-actions">
              {task.status === "running" ? (
                <Link to="/">{t("返回项目列表")}</Link>
              ) : (
                <Link to={`/projects/${task.projectId}`}>
                  {t("查看项目")}
                </Link>
              )}
            </div>
          </div>
          {task.status !== "running" && (
            <button
              type="button"
              className="background-task-dismiss"
              aria-label={t("关闭通知")}
              onClick={() => dismissTask(task.id)}
            >
              ×
            </button>
          )}
        </article>
      ))}
    </aside>
  );
}
