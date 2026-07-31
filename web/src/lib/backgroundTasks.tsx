import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react";

import type {
  AgentPayload,
  ProjectActionResponse,
} from "../types";
import { api } from "./api";
import { useI18n } from "./i18n";

export type BackgroundTaskStatus =
  | "running"
  | "succeeded"
  | "failed";

export interface BackgroundTask {
  id: string;
  key: string;
  projectId: string;
  title: string;
  status: BackgroundTaskStatus;
  startedAt: number;
  completedAt?: number;
  error?: string;
}

interface StartTaskInput {
  payload: AgentPayload;
  projectId: string;
  title: string;
}

interface BackgroundTasksContextValue {
  tasks: BackgroundTask[];
  startTask: (input: StartTaskInput) => boolean;
  dismissTask: (id: string) => void;
  isProjectRunning: (projectId: string) => boolean;
}

const BackgroundTasksContext =
  createContext<BackgroundTasksContextValue | null>(null);

function taskKey(input: StartTaskInput) {
  const shotId =
    typeof input.payload.shot_id === "string"
      ? input.payload.shot_id
      : "";
  return `${input.projectId}:${input.payload.action}:${shotId}`;
}

function taskId() {
  return `task-${Date.now()}-${crypto.randomUUID()}`;
}

export function BackgroundTasksProvider({
  children,
}: {
  children: ReactNode;
}) {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  const [tasks, setTasks] = useState<BackgroundTask[]>([]);
  const runningKeys = useRef(new Set<string>());

  const startTask = useCallback(
    (input: StartTaskInput) => {
      const key = taskKey(input);
      if (runningKeys.current.has(key)) return false;

      const id = taskId();
      runningKeys.current.add(key);
      setTasks((current) => [
        {
          id,
          key,
          projectId: input.projectId,
          title: input.title,
          status: "running",
          startedAt: Date.now(),
        },
        ...current,
      ]);

      void api
        .action<ProjectActionResponse>(input.payload)
        .then((response) => {
          if (response.project) {
            queryClient.setQueryData(
              ["project", input.projectId],
              response,
            );
          }
          void queryClient.invalidateQueries({ queryKey: ["projects"] });
          setTasks((current) =>
            current.map((task) =>
              task.id === id
                ? {
                    ...task,
                    status: "succeeded",
                    completedAt: Date.now(),
                  }
                : task,
            ),
          );
          notifyWhenHidden(
            t("任务已完成"),
            input.title,
          );
        })
        .catch((reason: unknown) => {
          const error =
            reason instanceof Error ? reason.message : t("操作失败");
          setTasks((current) =>
            current.map((task) =>
              task.id === id
                ? {
                    ...task,
                    status: "failed",
                    completedAt: Date.now(),
                    error,
                  }
                : task,
            ),
          );
          notifyWhenHidden(t("任务失败"), input.title);
        })
        .finally(() => {
          runningKeys.current.delete(key);
        });

      return true;
    },
    [queryClient, t],
  );

  const dismissTask = useCallback((id: string) => {
    setTasks((current) => current.filter((task) => task.id !== id));
  }, []);

  const isProjectRunning = useCallback(
    (projectId: string) =>
      tasks.some(
        (task) =>
          task.projectId === projectId && task.status === "running",
      ),
    [tasks],
  );

  const value = useMemo(
    () => ({ tasks, startTask, dismissTask, isProjectRunning }),
    [tasks, startTask, dismissTask, isProjectRunning],
  );

  return (
    <BackgroundTasksContext.Provider value={value}>
      {children}
    </BackgroundTasksContext.Provider>
  );
}

export function useBackgroundTasks() {
  const value = useContext(BackgroundTasksContext);
  if (!value) {
    throw new Error(
      "useBackgroundTasks must be used inside BackgroundTasksProvider",
    );
  }
  return value;
}

function notifyWhenHidden(title: string, body: string) {
  if (
    typeof document === "undefined" ||
    !document.hidden ||
    typeof Notification === "undefined" ||
    Notification.permission !== "granted"
  ) {
    return;
  }
  new Notification(title, { body });
}
