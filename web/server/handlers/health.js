import { jsonResponse } from "../http.js";

export async function getHealth() {
  return jsonResponse({
    ok: true,
    service: "cineagentv2-web",
    platform: "vefaas",
  });
}
