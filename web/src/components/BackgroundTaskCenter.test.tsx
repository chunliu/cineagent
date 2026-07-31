import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../lib/api";
import {
  BackgroundTasksProvider,
  useBackgroundTasks,
} from "../lib/backgroundTasks";
import { I18nProvider } from "../lib/i18n";
import type { ProjectActionResponse } from "../types";
import { BackgroundTaskCenter } from "./BackgroundTaskCenter";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, resolve, reject };
}

function StartTask() {
  const { startTask } = useBackgroundTasks();
  return (
    <button
      onClick={() =>
        startTask({
          projectId: "cine_background_test",
          title: "生成三张分镜",
          payload: {
            action: "generate_storyboards",
            project_id: "cine_background_test",
            confirm_cost: true,
          },
        })
      }
    >
      start
    </button>
  );
}

function renderCenter(queryClient: QueryClient) {
  return render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <BackgroundTasksProvider>
          <MemoryRouter>
            <StartTask />
            <BackgroundTaskCenter />
          </MemoryRouter>
        </BackgroundTasksProvider>
      </I18nProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("BackgroundTaskCenter", () => {
  it("keeps a paid request running outside a modal and announces completion", async () => {
    const request = deferred<ProjectActionResponse>();
    vi.spyOn(api, "action").mockReturnValue(request.promise);
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    renderCenter(queryClient);

    await userEvent.click(screen.getByRole("button", { name: "start" }));
    expect(screen.getByText("后台处理中")).toBeVisible();
    expect(
      screen.getByText("你可以继续浏览或处理其他项目。"),
    ).toBeVisible();
    expect(
      screen.getByRole("link", { name: "返回项目列表" }),
    ).toHaveAttribute("href", "/");

    request.resolve({
      ok: true,
      action: "generate_storyboards",
      project_id: "cine_background_test",
      stage: "storyboards_ready",
      approval_status: "pending",
      allowed_actions: [],
      project: { project_id: "cine_background_test" },
    } as unknown as ProjectActionResponse);

    expect(await screen.findByText("任务已完成")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "查看项目" }),
    ).toHaveAttribute("href", "/projects/cine_background_test");
    await waitFor(() =>
      expect(
        queryClient.getQueryData([
          "project",
          "cine_background_test",
        ]),
      ).toBeTruthy(),
    );

    await userEvent.click(
      screen.getByRole("button", { name: "关闭通知" }),
    );
    expect(screen.queryByText("任务已完成")).not.toBeInTheDocument();
  });

  it("shows a safe failure message", async () => {
    vi.spyOn(api, "action").mockRejectedValue(new Error("模型暂时不可用"));
    const queryClient = new QueryClient();
    renderCenter(queryClient);

    await userEvent.click(screen.getByRole("button", { name: "start" }));
    expect(await screen.findByText("任务失败")).toBeVisible();
    expect(screen.getByText("模型暂时不可用")).toBeVisible();
  });
});
