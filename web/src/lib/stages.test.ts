import { describe, expect, it } from "vitest";

import { stageProgress } from "./stages";

describe("stageProgress", () => {
  it("maps workflow stages to the guided stepper", () => {
    expect(stageProgress("plan_ready")).toBe(1);
    expect(stageProgress("storyboards_approved")).toBe(3);
    expect(stageProgress("videos_submitted")).toBe(3);
    expect(stageProgress("assembled")).toBe(5);
  });
});
