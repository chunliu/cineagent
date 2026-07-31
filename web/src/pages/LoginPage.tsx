import { useSearchParams } from "react-router-dom";

import { LanguageSwitcher, useI18n } from "../lib/i18n";

export function LoginPage() {
  const { t } = useI18n();
  const [searchParams] = useSearchParams();
  const failed = searchParams.get("error") === "oidc";

  function signIn() {
    window.location.assign("/api/auth/login");
  }

  return (
    <div className="login-page">
      <section className="login-visual" aria-hidden="true">
        <div className="film-frame frame-one" />
        <div className="film-frame frame-two" />
        <div className="film-frame frame-three" />
        <div className="login-copy">
          <span className="eyebrow">FROM BRIEF TO SCREEN</span>
          <h1>
            {t("把一句灵感，")}
            <br />
            {t("变成一支短片。")}
          </h1>
          <p>{t("导演方案、故事板、视频生成与自动剪辑，一站完成。")}</p>
        </div>
      </section>
      <section className="login-panel">
        <div className="login-language">
          <LanguageSwitcher />
        </div>
        <div className="login-form-wrap">
          <div className="brand login-brand">
            <span className="brand-mark">C</span>
            <span>
              <strong>CineAgent</strong>
              <small>AI SHORT FILM STUDIO</small>
            </span>
          </div>
          <div>
            <span className="eyebrow dark">PRIVATE WORKSPACE</span>
            <h2>{t("欢迎回来")}</h2>
            <p className="muted">{t("使用组织账号登录 CineAgent。")}</p>
          </div>
          {failed && (
            <p className="form-error" role="alert">
              {t("登录失败或登录事务已过期，请重试。")}
            </p>
          )}
          <button
            className="button primary full"
            type="button"
            onClick={signIn}
          >
            {t("使用组织账号登录")}
          </button>
          <p className="login-footnote">
            {t("身份由 UserPool 验证，生成费用始终需要逐步确认。")}
          </p>
        </div>
      </section>
    </div>
  );
}
