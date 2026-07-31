import { createCineAgentWebServer } from "./app.js";

function configuredPort() {
  const raw = process.env._FAAS_RUNTIME_PORT || process.env.PORT || "8000";
  const port = Number(raw);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error("Invalid _FAAS_RUNTIME_PORT or PORT");
  }
  return port;
}

const port = configuredPort();
const server = createCineAgentWebServer();
server.listen(port, "0.0.0.0", () => {
  console.info("cineagentv2_web_started", {
    host: "0.0.0.0",
    port,
    platform: process.env._FAAS_RUNTIME_PORT ? "vefaas" : "local",
  });
});

for (const signal of ["SIGTERM", "SIGINT"]) {
  process.on(signal, () => {
    server.close(() => process.exit(0));
  });
}
