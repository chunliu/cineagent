import { cp, mkdir, readFile, rm } from "node:fs/promises";
import { resolve } from "node:path";

import { build } from "esbuild";

const outputDirectory = resolve(".vefaas-output");
const ignorePatterns = (await readFile(resolve(".vefaasignore"), "utf8"))
  .split(/\r?\n/)
  .map((line) => line.trim())
  .filter((line) => line && !line.startsWith("#"));
if (ignorePatterns.includes("dist") || ignorePatterns.includes("dist/")) {
  throw new Error(
    ".vefaasignore must not exclude dist/ because it is part of the deployment package",
  );
}

await rm(outputDirectory, { recursive: true, force: true });
await mkdir(outputDirectory, { recursive: true });
await cp(resolve("dist"), resolve(outputDirectory, "dist"), {
  recursive: true,
});
await build({
  entryPoints: ["server/start.js"],
  outfile: resolve(outputDirectory, "server.mjs"),
  bundle: true,
  platform: "node",
  format: "esm",
  target: "node20",
  sourcemap: false,
  minify: false,
});
