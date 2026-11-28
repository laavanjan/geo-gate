# Security

## Reporting a problem

Please open a private security advisory on GitHub (Security → Report a vulnerability)
instead of a public issue. I aim to reply within a week.

## How the deployment is protected

- `POST /check` and `POST /track` need a bearer token stored in SSM Parameter Store as a
  SecureString. The token is compared in constant time. The report pages are public by
  design and contain only answers about public companies.
- `POST /check` can fetch a URL for the caller. The fetcher only allows http(s) URLs that
  resolve to public addresses, re-checks every redirect, and limits size (3 MB) and time
  (10 s), so it cannot be pointed at localhost, private networks or the instance metadata
  endpoint.
- Request bodies are capped at 1 MB. Errors return a generic message; details go to
  CloudWatch only.
- Each Lambda role can only read the SSM parameters and S3 bucket it needs. With Claude
  Platform on AWS, inference is limited to one workspace ARN.
- The S3 bucket blocks public access, is encrypted, and keeps 30 days of old versions.

## Known limits

- DNS is resolved once before the fetch, so DNS rebinding between the check and the
  connection is not fully prevented. The Lambda runs outside any VPC, which limits what
  a rebinding attack could reach.
- There is no per-caller rate limit; anyone holding the token can call the API as often
  as Lambda concurrency allows.
