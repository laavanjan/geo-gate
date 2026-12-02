# Security

## Reporting a problem

Please open a private security advisory on GitHub (Security → Report a vulnerability)
instead of a public issue. I aim to reply within a week.

## How the deployment is protected

**Authentication.** `POST /check` and `POST /track` need a bearer token stored in SSM
Parameter Store as a SecureString (or `GEO_GATE_API_TOKEN` when self-hosted). It is
compared in constant time. With no token configured, those routes answer 503 instead of
running unauthenticated. The report pages are public by design and contain only answers
about public companies.

**Fetching URLs (SSRF).** `/api/try` and `/check` can fetch a page for the caller, so the
fetcher (`geo_gate/fetch.py`) is a security boundary:

- only `http`/`https`, only ports 80, 443, 8080 and 8443;
- the host is resolved once and **every** address must be public: no localhost, private
  ranges, link-local, multicast or the 169.254.169.254 metadata endpoint;
- the connection goes to the exact address that was checked (TLS still verifies the host
  name), so DNS rebinding between the check and the connect is not possible;
- each redirect is checked the same way, at most 4 of them;
- 3 MB and 20 seconds for the whole fetch, enforced while reading, and only HTML or
  plain text responses are accepted.

**Input and output.** Request bodies are capped at 1 MB (200 KB on the public route) and
validated field by field; bad input is a 4xx, never a stack trace. Unexpected errors return
a generic message plus a request id; details go to the logs only. The public route never
calls a model, so it cannot run up a bill.

**Browser.** Pages are served with a strict Content-Security-Policy (`default-src 'none'`,
inline script and style allowed only by SHA-256 hash, `frame-ancestors 'none'`), plus
`nosniff`, `no-referrer`, HSTS and a restrictive Permissions-Policy. Every value from the
server is written to the page with `textContent`, never as HTML.

**AWS.** GitHub Actions deploys with OIDC; no AWS keys are stored. The deploy role can only
be assumed from `main` of this repository and can only drive the `geo-gate` stack, through
a CloudFormation role limited to `geo-gate-*` resources. Each Lambda role reads only the
SSM parameters and S3 bucket it needs; with Claude Platform on AWS, inference is limited to
one workspace ARN and no model API key exists. The bucket blocks public access, is
encrypted, and keeps 30 days of old versions.

**Supply chain.** Third-party GitHub Actions are pinned to commit SHAs and kept current by
Dependabot. CodeQL scans every push and pull request, dependency review blocks pull requests
that add a dependency with a known high-severity vulnerability, and Ruff's bandit rules run
in CI. The container runs as a non-root user.

## Known limits

- There is no per-caller rate limit; anyone holding the token can call the API as often as
  Lambda concurrency allows, and the public route is limited only by concurrency. Put the
  function URL behind CloudFront with AWS WAF rate-based rules for a high-traffic
  deployment.
- `geo-gate serve` uses the standard library's HTTP server. It is fine for a team tool or
  behind a reverse proxy, not as a public edge server on its own.
