import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

export type Locale = "zh-CN" | "en";

const STORAGE_KEY = "cineagent.locale";

function normalizeChineseTerminology(source: string) {
  return source.replaceAll("故事板", "分镜");
}

const english: Record<string, string> = {
  "CineAgent 首页": "CineAgent home",
  "语言": "Language",
  "Runtime 已连接": "Runtime connected",
  "退出": "Sign out",
  "当前用户": "Current user",
  "打开用户菜单": "Open user menu",
  "登录失败": "Sign-in failed",
  "使用组织账号登录 CineAgent。":
    "Sign in to CineAgent with your organization account.",
  "使用组织账号登录": "Sign in with organization account",
  "登录失败或登录事务已过期，请重试。":
    "Sign-in failed or the login transaction expired. Please try again.",
  "身份由 UserPool 验证，生成费用始终需要逐步确认。":
    "Identity is verified by UserPool, and generation costs still require confirmation at every step.",
  "把一句灵感，": "Turn one idea",
  "变成一支短片。": "into a short film.",
  "导演方案、分镜、视频生成与自动剪辑，一站完成。":
    "Directing, storyboards, video generation, and editing in one workspace.",
  "欢迎回来": "Welcome back",
  "请输入工作台访问口令。": "Enter your workspace password.",
  "访问口令": "Password",
  "至少 12 位": "At least 12 characters",
  "验证中…": "Signing in…",
  "进入工作台": "Enter workspace",
  "访问由安全 Cookie 保护，生成费用始终需要逐步确认。":
    "A secure cookie protects access. Every paid generation requires confirmation.",
  "操作失败": "Action failed",
  "你的短片项目": "Your short film projects",
  "从创意 Brief 出发，逐步完成分镜、镜头与最终成片。":
    "Start with a creative brief, then build storyboards, shots, and the final film.",
  "审美偏好": "Creative preferences",
  "＋ 新建短片": "+ New short film",
  "已有项目 ID": "Existing project ID",
  "打开项目": "Open project",
  "读取项目中…": "Loading projects…",
  "无法读取项目": "Unable to load projects",
  "项目列表": "Project list",
  "创建第一支短片": "Create your first short film",
  "从一句创意开始": "Start with one idea",
  "新建短片": "New short film",
  "写下你的短片创意": "Describe your short film idea",
  "关闭": "Close",
  "项目 ID": "Project ID",
  "作品语言": "Content language",
  "简体中文": "Simplified Chinese",
  "作品语言创建后不可更改，导演方案和生成提示词将使用该语言。":
    "Content language cannot be changed after creation. The director plan and generation prompts will use it.",
  "创意主题": "Creative theme",
  "例如：凌晨的植物园里，女孩发现池水倒影比自己提前十秒行动。":
    "Example: At dawn in a botanical garden, a woman sees her reflection move ten seconds early.",
  "视觉风格": "Visual style",
  "目标观众": "Target audience",
  "创作约束（每行一项）": "Creative constraints (one per line)",
  "取消": "Cancel",
  "导演构思中…": "Directing…",
  "生成导演方案": "Generate director plan",
  "写实电影感、克制的科幻悬疑":
    "Cinematic realism with restrained sci-fi suspense",
  "喜欢悬疑短片的年轻观众":
    "Young audiences who enjoy suspense shorts",
  "保持单角色和单场景\n不出现血腥画面":
    "Keep one character and one location\nNo graphic violence",
  "长期审美偏好": "Long-term creative preferences",
  "视觉质感": "Visual treatment",
  "节奏": "Pacing",
  "色彩": "Color palette",
  "运镜偏好": "Camera movement",
  "避免内容（每行一项）": "Avoid (one per line)",
  "保存中…": "Saving…",
  "保存到 Memory": "Save to Memory",
  "正在读取 Memory…": "Loading from Memory…",
  "无法读取长期审美偏好": "Unable to load long-term creative preferences",
  "重新读取": "Try again",
  "写实电影感": "Cinematic realism",
  "慢节奏": "Slow pacing",
  "冷蓝色调": "Cool blue palette",
  "固定镜头与缓慢推进": "Locked shots and slow push-ins",
  "避免血腥画面\n避免快速手持晃动":
    "Avoid graphic violence\nAvoid fast handheld shake",
  "操作已提交，项目状态已更新。":
    "Action submitted. Project status updated.",
  "正在恢复项目状态…": "Restoring project…",
  "无法打开这个项目": "Unable to open this project",
  "项目不存在或当前用户无权访问。":
    "The project does not exist or you do not have access.",
  "返回项目列表": "Back to projects",
  "面包屑": "Breadcrumb",
  "项目": "Projects",
  "刷新中…": "Refreshing…",
  "刷新状态": "Refresh status",
  "制作进度": "Production progress",
  "已停止自动查询，但任务不一定失败。请使用“刷新状态”继续检查。":
    "Automatic polling stopped, but the task may still be running. Use Refresh status to continue.",
  "创意与导演方案": "Brief and director plan",
  "观众": "Audience",
  "约束": "Constraints",
  "导演正在构思方案。": "The director is preparing the plan.",
  "分镜与人工审核": "Storyboards and review",
  "导演方案已经就绪": "Director plan is ready",
  "下一步将调用图片模型生成三张分镜。":
    "Next, generate three storyboards with the image model.",
  "生成完成后，可在每张分镜上分别选择驳回或批准。":
    "After generation, each storyboard can be rejected or approved separately.",
  "生成三张分镜": "Generate three storyboards",
  "该操作会调用方舟图片模型并产生费用。":
    "This calls the image model and incurs usage charges.",
  "生成分镜": "Generate storyboards",
  "重新生成被驳回的分镜": "Regenerate rejected storyboards",
  "审核意见会加入提示词，并再次调用图片模型。":
    "Review notes will be added to the prompt before calling the image model again.",
  "重生成被驳回镜头": "Regenerate rejected shots",
  "视频生成与素材归档": "Video generation and asset archive",
  "自动剪辑与最终交付": "Automatic editing and delivery",
  "分镜": "storyboard",
  "加载分镜…": "Loading storyboard…",
  "分镜不可用": "Storyboard unavailable",
  "描述需要修正的构图、角色或连续性问题":
    "Describe the composition, character, or continuity issue",
  "提交驳回": "Submit rejection",
  "驳回": "Reject",
  "批准镜头": "Approve shot",
  "等待提交视频生成任务": "Waiting to submit video generation",
  "视频任务": "Video task",
  "已归档 TOS": "Archived to TOS",
  "该操作会提交真实视频生成任务并产生模型费用。":
    "This submits a real video generation task and incurs model charges.",
  "生成视频": "Generate video",
  "重试会再次调用视频模型并产生费用。":
    "Retrying calls the video model again and incurs charges.",
  "重试视频": "Retry video",
  "Sandbox 将下载、校验并写入私有 TOS，会产生计算费用。":
    "Sandbox will download, verify, and write to private TOS, incurring compute charges.",
  "归档素材": "Archive assets",
  "重新归档": "Retry archive",
  "刷新": "Refresh",
  "将三个镜头剪成约 30 秒成片":
    "Edit the three shots into a 30-second film",
  "Sandbox 会统一编码、音轨和帧率，并生成最终 Manifest。":
    "Sandbox will normalize codecs, audio, and frame rate, then create the final manifest.",
  "提交最终拼接": "Submit final assembly",
  "Sandbox 将运行 FFmpeg 拼接三个镜头，会产生计算费用。":
    "Sandbox will run FFmpeg to assemble the three shots, incurring compute charges.",
  "开始自动剪辑": "Start automatic edit",
  "成片已就绪": "Final film ready",
  "Sandbox 正在剪辑": "Sandbox is editing",
  "最终短片": "Final short film",
  "已通过 FFprobe 与 SHA-256 校验，可安全播放和下载。":
    "Validated with FFprobe and SHA-256. Ready to play or download.",
  "完成后将在这里提供最终 MP4。":
    "The final MP4 will appear here when complete.",
  "重试最终拼接": "Retry final assembly",
  "该操作会再次运行 Sandbox FFmpeg 任务。":
    "This runs the Sandbox FFmpeg task again.",
  "重试拼接": "Retry assembly",
  "生成 Manifest 与评测": "Generate manifest and evaluation",
  "播放最终成片": "Play final film",
  "下载 MP4": "Download MP4",
  "评测：": "Evaluation: ",
  "通过": "passed",
  "未通过": "failed",
  "下载项目清单": "Download project manifest",
  "下载评测报告": "Download evaluation report",
  "提交中…": "Submitting…",
  "确认并继续": "Confirm and continue",
  "排队中": "Queued",
  "处理中": "Running",
  "已完成": "Succeeded",
  "失败": "Failed",
  "待确认": "Unknown",
  "待审核": "Pending review",
  "部分审核": "Partially reviewed",
  "已批准": "Approved",
  "已驳回": "Rejected",
  "导演方案": "Director plan",
  "分镜审核": "Storyboard review",
  "视频生成": "Video generation",
  "素材归档": "Asset archive",
  "自动剪辑": "Automatic edit",
  "最终交付": "Final delivery",
  "已收到创意": "Brief received",
  "导演方案就绪": "Director plan ready",
  "分镜待审核": "Storyboards awaiting review",
  "分镜已批准": "Storyboards approved",
  "视频生成中": "Generating video",
  "视频片段已就绪": "Video clips ready",
  "短片已完成": "Short film complete",
  "请求失败，请稍后重试": "Request failed. Please try again.",
  "Agent Runtime 暂时不可用":
    "Agent Runtime is temporarily unavailable.",
  "请求无法执行，请刷新项目状态":
    "The action could not be completed. Refresh the project status.",
  "服务暂时不可用，请稍后重试":
    "The service is temporarily unavailable. Please try again.",
  "登录已失效，请重新登录":
    "Your session has expired. Please sign in again.",
  "口令不正确": "Incorrect password.",
  "登录请求无效": "Invalid sign-in request.",
  "请求参数无效": "Invalid request parameters.",
  "请求缺少 Origin": "The request is missing its Origin header.",
  "拒绝跨站请求": "Cross-site requests are not allowed.",
  "驳回分镜时必须填写原因":
    "A reason is required when rejecting a storyboard.",
  "分镜必须指定 shot_id，报告不能指定 shot_id":
    "Storyboard requests require a shot_id; report requests must not include one.",
  "请求必须是 JSON 对象": "The request must be a JSON object.",
  "不支持的 action": "Unsupported action.",
  "至少填写一项偏好": "Enter at least one preference.",
  "后台任务": "Background tasks",
  "后台处理中": "Running in background",
  "任务已完成": "Task completed",
  "任务失败": "Task failed",
  "你可以继续浏览或处理其他项目。":
    "You can continue browsing or work on another project.",
  "查看项目": "View project",
  "关闭通知": "Dismiss notification",
  "任务已转入后台处理。完成后会在这里提醒你。":
    "The task is running in the background. You will be notified here when it finishes.",
};

interface I18nContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (source: string) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

function initialLocale(): Locale {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (stored === "zh-CN" || stored === "en") return stored;
  return "zh-CN";
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocale] = useState<Locale>(initialLocale);

  useEffect(() => {
    window.localStorage.setItem(STORAGE_KEY, locale);
    document.documentElement.lang = locale;
  }, [locale]);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      setLocale,
      t: (source) => {
        const normalized = normalizeChineseTerminology(source);
        return locale === "en"
          ? english[normalized] || normalized
          : normalized;
      },
    }),
    [locale],
  );

  return (
    <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
  );
}

export function useI18n() {
  const value = useContext(I18nContext);
  if (!value) throw new Error("useI18n must be used inside I18nProvider");
  return value;
}

export function translateKnownMessage(message: string): string {
  const normalized = normalizeChineseTerminology(message);
  return window.localStorage.getItem(STORAGE_KEY) === "en"
    ? english[normalized] || normalized
    : normalized;
}

export function LanguageSwitcher() {
  const { locale, setLocale, t } = useI18n();
  return (
    <label className="language-switcher">
      <span className="sr-only">{t("语言")}</span>
      <select
        aria-label={t("语言")}
        value={locale}
        onChange={(event) => setLocale(event.target.value as Locale)}
      >
        <option value="zh-CN">中文</option>
        <option value="en">English</option>
      </select>
    </label>
  );
}
