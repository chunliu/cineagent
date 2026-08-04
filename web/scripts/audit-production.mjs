import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const ALLOWED_RSC_ADVISORY =
  "https://github.com/advisories/GHSA-qwww-vcr4-c8h2";

function auditReport() {
  try {
    return JSON.parse(
      execFileSync("npm", ["audit", "--omit=dev", "--json"], {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "pipe"],
      }),
    );
  } catch (error) {
    if (error.stdout) {
      return JSON.parse(error.stdout);
    }
    throw error;
  }
}

function assertNoRscExecutionPath() {
  const packageJson = JSON.parse(
    readFileSync(resolve("package.json"), "utf8"),
  );
  const names = new Set([
    ...Object.keys(packageJson.dependencies || {}),
    ...Object.keys(packageJson.devDependencies || {}),
  ]);
  for (const name of names) {
    if (name.startsWith("react-server-dom-")) {
      throw new Error(
        `RSC package ${name} is installed; the audit exception is invalid`,
      );
    }
  }

  const sources = [
    readFileSync(resolve("src/main.tsx"), "utf8"),
    readFileSync(resolve("src/App.tsx"), "utf8"),
  ].join("\n");
  if (/unstable_.*RSC|["']use server["']/.test(sources)) {
    throw new Error(
      "RSC or server-action code is present; the audit exception is invalid",
    );
  }
}

function isScopedRscFinding(name, finding) {
  if (!new Set(["react-router", "react-router-dom"]).has(name)) {
    return false;
  }
  return finding.via.every(
    (item) =>
      item === "react-router" ||
      (typeof item === "object" && item.url === ALLOWED_RSC_ADVISORY),
  );
}

assertNoRscExecutionPath();
const report = auditReport();
const blocking = Object.entries(report.vulnerabilities || {}).filter(
  ([name, finding]) => !isScopedRscFinding(name, finding),
);

if (blocking.length > 0) {
  console.error("Production dependency audit failed:");
  for (const [name, finding] of blocking) {
    console.error(`- ${name}: ${finding.severity}`);
  }
  process.exit(1);
}

const scoped = Object.entries(report.vulnerabilities || {}).filter(
  ([name, finding]) => isScopedRscFinding(name, finding),
);
if (scoped.length > 0) {
  console.log(
    "Production dependency audit passed with the documented React Router " +
      "RSC-only advisory excluded; CineAgent has no RSC execution path.",
  );
} else {
  console.log("Production dependency audit passed with no findings.");
}
