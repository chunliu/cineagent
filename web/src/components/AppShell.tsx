import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../lib/api";
import { LanguageSwitcher, useI18n } from "../lib/i18n";

export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { t } = useI18n();
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/" className="brand" aria-label={t("CineAgent 首页")}>
          <span className="brand-mark" aria-hidden="true">
            C
          </span>
          <span>
            <strong>CineAgent</strong>
            <small>AI SHORT FILM STUDIO</small>
          </span>
        </Link>
        <div className="topbar-actions">
          <span className="runtime-dot">{t("Runtime 已连接")}</span>
          <LanguageSwitcher />
          <button
            className="button ghost compact"
            onClick={async () => {
              await api.logout();
              navigate("/login", { replace: true });
            }}
          >
            {t("退出")}
          </button>
        </div>
      </header>
      <main>{children}</main>
    </div>
  );
}
