// @vitest-environment node

import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  createCineAgentWebServer,
  resolveDefaultDistDirectory,
} from "../server/app.js";

describe("veFaaS Web Application server", () => {
  let distDirectory;
  let server;
  let origin;

  beforeEach(async () => {
    distDirectory = await mkdtemp(join(tmpdir(), "cineagentv2-web-"));
    await writeFile(
      join(distDirectory, "index.html"),
      "<!doctype html><title>CineAgent v2</title>",
    );
    server = createCineAgentWebServer({ distDirectory });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    origin = `http://127.0.0.1:${server.address().port}`;
  });

  afterEach(async () => {
    await new Promise((resolve) => server.close(resolve));
    await rm(distDirectory, { recursive: true, force: true });
  });

  it("serves health checks with hardened headers", async () => {
    const response = await fetch(`${origin}/healthz`);
    expect(response.status).toBe(200);
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
    expect(await response.json()).toMatchObject({
      ok: true,
      platform: "vefaas",
    });
  });

  it("serves the SPA entry point for client routes", async () => {
    const response = await fetch(`${origin}/projects/cine_demo_01`);
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toContain("text/html");
    expect(await response.text()).toContain("CineAgent v2");
  });

  it("prefers a dist directory colocated with bundled server.mjs", () => {
    const moduleUrl = pathToFileURL("/opt/cineagent/server.mjs").href;
    expect(
      resolveDefaultDistDirectory(
        moduleUrl,
        (candidate) => candidate === "/opt/cineagent/dist",
      ),
    ).toBe("/opt/cineagent/dist");
  });

  it("does not turn unknown API paths into SPA responses", async () => {
    const response = await fetch(`${origin}/api/unknown`);
    expect(response.status).toBe(404);
    expect(response.headers.get("content-type")).toContain("application/json");
  });
});
