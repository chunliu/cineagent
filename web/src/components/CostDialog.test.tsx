import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CostDialog } from "./CostDialog";
import { I18nProvider } from "../lib/i18n";

describe("CostDialog", () => {
  it("only confirms after an explicit click", async () => {
    const confirm = vi.fn();
    window.localStorage.setItem("cineagent.locale", "zh-CN");
    render(
      <I18nProvider>
        <CostDialog
          open
          title="生成视频"
          description="会产生费用"
          onCancel={() => undefined}
          onConfirm={confirm}
        />
      </I18nProvider>,
    );

    expect(confirm).not.toHaveBeenCalled();
    await userEvent.click(
      screen.getByRole("button", { name: "确认并继续" }),
    );
    expect(confirm).toHaveBeenCalledOnce();
  });
});
