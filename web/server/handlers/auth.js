import {
  clearedOidcTransactionCookie,
  clearedSessionCookie,
  createSessionToken,
  oidcTransactionFromRequest,
  requireSession,
  sessionCookie,
} from "../auth.js";
import {
  assertSameOrigin,
  errorResponse,
  HttpError,
  jsonResponse,
} from "../http.js";
import {
  buildLoginResponse,
  exchangeAuthorizationCode,
} from "../oidc.js";

export async function beginLogin(request) {
  try {
    return await buildLoginResponse(request);
  } catch (error) {
    return errorResponse(error);
  }
}

export async function oidcCallback(request) {
  try {
    const transaction = oidcTransactionFromRequest(request);
    if (!transaction) {
      throw new HttpError(400, "登录事务已失效，请重新登录");
    }
    const identity = await exchangeAuthorizationCode(request, transaction);
    const headers = new Headers({
      Location: "/",
      "Cache-Control": "no-store",
    });
    headers.append(
      "Set-Cookie",
      sessionCookie(createSessionToken(identity), request),
    );
    headers.append(
      "Set-Cookie",
      clearedOidcTransactionCookie(request),
    );
    return new Response(null, { status: 302, headers });
  } catch (error) {
    console.error("oidc_callback_failed", {
      error_type: error?.name || "Error",
    });
    const headers = new Headers({
      Location: "/login?error=oidc",
      "Cache-Control": "no-store",
    });
    headers.append(
      "Set-Cookie",
      clearedOidcTransactionCookie(request),
    );
    return new Response(null, { status: 302, headers });
  }
}

export async function logout(request) {
  try {
    assertSameOrigin(request);
    return jsonResponse(
      { ok: true, authenticated: false },
      200,
      { "Set-Cookie": clearedSessionCookie(request) },
    );
  } catch (error) {
    return errorResponse(error);
  }
}

export async function getSession(request) {
  try {
    const session = requireSession(request);
    return jsonResponse({
      ok: true,
      authenticated: true,
      user: {
        id: session.userId,
        display_name: session.displayName || null,
        avatar_url: session.avatarUrl || null,
      },
    });
  } catch (error) {
    return errorResponse(error);
  }
}
