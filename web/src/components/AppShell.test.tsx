import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { describe, expect, it } from "vitest";

import { I18nProvider } from "../lib/i18n";
import { BackgroundTasksProvider } from "../lib/backgroundTasks";
import { AppShell } from "./AppShell";

function CurrentLocation() {
  return <output aria-label="current-location">{useLocation().search}</output>;
}

function renderShell(
  user: {
    id: string;
    display_name: string | null;
    avatar_url: string | null;
  },
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  queryClient.setQueryData(["session"], {
    authenticated: true,
    user,
  });
  const result = render(
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <BackgroundTasksProvider>
          <MemoryRouter initialEntries={["/projects/cine_test"]}>
            <Routes>
              <Route
                path="*"
                element={
                  <AppShell>
                    <CurrentLocation />
                  </AppShell>
                }
              />
            </Routes>
          </MemoryRouter>
        </BackgroundTasksProvider>
      </I18nProvider>
    </QueryClientProvider>,
  );
  return { ...result, queryClient };
}

describe("AppShell user menu", () => {
  it("shows the signed-in user, a fallback icon, and both menu actions", async () => {
    const { container } = renderShell({
      id: "user_0123456789abcdef0123456789abcdef",
      display_name: "Test Director",
      avatar_url: null,
    });

    const trigger = screen.getByRole("button", {
      name: "打开用户菜单",
    });
    expect(trigger).toHaveTextContent("Test Director");
    expect(container.querySelector(".user-avatar svg")).toBeInTheDocument();

    await userEvent.click(trigger);
    expect(
      screen.getByRole("menuitem", { name: "审美偏好" }),
    ).toBeVisible();
    expect(
      screen.getByRole("menuitem", { name: "退出" }),
    ).toBeVisible();

    await userEvent.click(
      screen.getByRole("menuitem", { name: "审美偏好" }),
    );
    expect(screen.getByLabelText("current-location")).toHaveTextContent(
      "?panel=preferences",
    );
  });

  it("renders the UserPool profile picture when one is available", () => {
    const { container } = renderShell({
      id: "user_0123456789abcdef0123456789abcdef",
      display_name: "Avatar User",
      avatar_url: "https://identity.example/avatar.png",
    });

    expect(container.querySelector(".user-avatar img")).toHaveAttribute(
      "src",
      "https://identity.example/avatar.png",
    );
    expect(container.querySelector(".user-avatar svg")).not.toBeInTheDocument();
  });
});
