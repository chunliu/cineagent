# Security Policy

## Reporting a vulnerability

Please report suspected vulnerabilities through a private GitHub Security
Advisory for this repository. Do not include credentials, private deployment
identifiers, presigned URLs, personal data, or exploit details in a public
issue.

Include the affected commit or version, reproduction steps, impact, and any
suggested mitigation. Maintainers will acknowledge the report, validate its
scope, and coordinate a fix before public disclosure.

## Repository security boundary

The public repository contains source code and reusable configuration
templates only. Real deployment configuration, credentials, resource IDs,
endpoints, validation evidence, generated media, and local state must remain
in ignored local files or managed secret stores.

Before every public release:

1. run the Python and Web test suites;
2. run dependency and secret scans;
3. verify that `agentkit.yaml`, private deployment records, `.env` files, and
   generated artifacts are not tracked;
4. inspect the release diff for credentials, private endpoints, presigned
   URLs, and cloud resource identifiers.

## React Router audit note

The Web UI is a client-side SPA. It uses React Router only for browser-side
navigation and does not enable React Server Components, server actions,
server-side rendering, prerendered redirects, `ScrollRestoration`, or React
Router data actions.

At the time of the initial public snapshot, the current React Router release
may be reported by `npm audit` for an RSC/Server Action CSRF advisory. That
execution path is not present in CineAgent. This is a scoped applicability
assessment, not a waiver: maintainers must continue monitoring upstream
releases and upgrade as soon as a compatible fixed version is available.
