import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../lib/api";
import { LanguageSwitcher, useI18n } from "../lib/i18n";
import { BackgroundTaskCenter } from "./BackgroundTaskCenter";

export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { t } = useI18n();
  const menuRef = useRef<HTMLDivElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [avatarFailed, setAvatarFailed] = useState(false);
  const session = useQuery({
    queryKey: ["session"],
    queryFn: api.session,
    retry: false,
    staleTime: 60_000,
  });
  const displayName =
    session.data?.user?.display_name?.trim() || t("当前用户");
  const avatarUrl = session.data?.user?.avatar_url;

  useEffect(() => {
    if (!menuOpen) return;
    function closeOnOutsideClick(event: PointerEvent) {
      if (
        menuRef.current &&
        !menuRef.current.contains(event.target as Node)
      ) {
        setMenuOpen(false);
      }
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
      }
    }
    document.addEventListener("pointerdown", closeOnOutsideClick);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [menuOpen]);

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
          <div className="user-menu" ref={menuRef}>
            <button
              type="button"
              className="user-menu-trigger"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              aria-label={t("打开用户菜单")}
              onClick={() => setMenuOpen((open) => !open)}
            >
              <span className="user-avatar" aria-hidden="true">
                {avatarUrl && !avatarFailed ? (
                  <img
                    src={avatarUrl}
                    alt=""
                    referrerPolicy="no-referrer"
                    onError={() => setAvatarFailed(true)}
                  />
                ) : (
                  <UserIcon />
                )}
              </span>
              <span className="user-name">{displayName}</span>
              <span className="user-menu-chevron" aria-hidden="true">
                ▾
              </span>
            </button>
            {menuOpen && (
              <div className="user-menu-popover" role="menu">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    navigate("/?panel=preferences");
                  }}
                >
                  <PreferencesIcon />
                  {t("审美偏好")}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={async () => {
                    setMenuOpen(false);
                    await api.logout();
                    queryClient.clear();
                    navigate("/login", { replace: true });
                  }}
                >
                  <LogoutIcon />
                  {t("退出")}
                </button>
              </div>
            )}
          </div>
        </div>
      </header>
      <main>{children}</main>
      <BackgroundTaskCenter />
    </div>
  );
}

function UserIcon() {
  return (
    <svg viewBox="0 0 24 24" focusable="false">
      <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 8a7 7 0 0 1 14 0" />
    </svg>
  );
}

function PreferencesIcon() {
  return (
    <svg viewBox="0 0 24 24" focusable="false" aria-hidden="true">
      <path d="M4 7h10M18 7h2M4 17h2M10 17h10M14 4v6M6 14v6" />
    </svg>
  );
}

function LogoutIcon() {
  return (
    <svg viewBox="0 0 24 24" focusable="false" aria-hidden="true">
      <path d="M10 5H5v14h5M14 8l4 4-4 4M8 12h10" />
    </svg>
  );
}
