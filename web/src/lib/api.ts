import type {
  AgentPayload,
  ListProjectsResponse,
  ProjectActionResponse,
} from "../types";
import { translateKnownMessage } from "./i18n";

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init.headers,
    },
  });
  const body = (await response.json().catch(() => ({}))) as {
    error?: string;
    error_code?: string;
  };
  if (!response.ok) {
    throw new ApiError(
      response.status,
      translateKnownMessage(
        body.error || "请求失败，请稍后重试",
      ),
      body.error_code,
    );
  }
  return body as T;
}

function responseLocale() {
  return window.localStorage.getItem("cineagent.locale") === "en"
    ? "en"
    : "zh-CN";
}

export const api = {
  session: () =>
    request<{
      authenticated: boolean;
      user?: {
        id: string;
        display_name: string | null;
        avatar_url: string | null;
      };
    }>("/api/auth/session"),
  logout: () =>
    request<{ authenticated: boolean }>("/api/auth/logout", {
      method: "POST",
      body: "{}",
    }),
  action: <T = ProjectActionResponse>(payload: AgentPayload) =>
    request<T>("/api/agent/action", {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        response_locale: responseLocale(),
      }),
    }),
  projects: (cursor?: string | null) =>
    request<ListProjectsResponse>("/api/agent/action", {
      method: "POST",
      body: JSON.stringify({
        action: "list_projects",
        limit: 50,
        cursor: cursor || undefined,
        response_locale: responseLocale(),
      }),
    }),
};
