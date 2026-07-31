import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import {
  I18nProvider,
  LanguageSwitcher,
  translateKnownMessage,
  useI18n,
} from "./i18n";

function Example() {
  const { t } = useI18n();
  return (
    <>
      <LanguageSwitcher />
      <p>{t("欢迎回来")}</p>
    </>
  );
}

describe("i18n", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("switches languages and persists the preference", async () => {
    window.localStorage.setItem("cineagent.locale", "zh-CN");
    render(
      <I18nProvider>
        <Example />
      </I18nProvider>,
    );

    await userEvent.selectOptions(
      screen.getByRole("combobox"),
      "en",
    );

    expect(screen.getByText("Welcome back")).toBeInTheDocument();
    expect(window.localStorage.getItem("cineagent.locale")).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(translateKnownMessage("口令不正确")).toBe(
      "Incorrect password.",
    );
  });
});
