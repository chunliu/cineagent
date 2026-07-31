import { z } from "zod";

import { parseAction } from "../actions.js";
import { requireSession } from "../auth.js";
import {
  assertSameOrigin,
  errorResponse,
  jsonResponse,
  readJson,
} from "../http.js";
import { invokeRuntime } from "../runtime.js";

export async function invokeAction(request) {
  try {
    assertSameOrigin(request);
    const session = requireSession(request);
    const payload = parseAction(await readJson(request));
    const result = await invokeRuntime(
      payload,
      session,
      session.userId,
    );
    return jsonResponse({
      ...result.body,
      request_id: result.requestId,
      runtime_session_id: result.sessionId,
    });
  } catch (error) {
    if (error instanceof z.ZodError) {
      return jsonResponse(
        {
          ok: false,
          error: "请求参数无效",
          issues: error.issues.map((issue) => ({
            path: issue.path.join("."),
            message: issue.message,
          })),
        },
        400,
      );
    }
    return errorResponse(error);
  }
}
