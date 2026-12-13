"""One-time helper: sign in to Google and print a Search Console refresh token.

1. In Google Cloud console: create a project, enable "Google Search Console API", and create an
   OAuth client of type "Desktop app". Note its client id and secret.
2. Run:  python infra/gsc_auth.py --client-id ... --client-secret ...
3. Sign in with the Google account that has access to the Search Console property.
4. Paste the printed refresh token into infra/set-secrets.ps1 when it asks for it.
"""

import argparse
import http.server
import json
import urllib.parse
import urllib.request
import webbrowser

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--client-id", required=True)
    ap.add_argument("--client-secret", required=True)
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    redirect = f"http://127.0.0.1:{args.port}/"
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            result.update(
                {
                    k: v[0]
                    for k, v in urllib.parse.parse_qs(
                        urllib.parse.urlsplit(self.path).query
                    ).items()
                }
            )
            self.send_response(200)
            self.send_header("content-type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Signed in. You can close this tab and return to the terminal.")

        def log_message(self, *a: object) -> None:
            pass

    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(
        {
            "client_id": args.client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    print("Opening your browser. If it does not open, visit:\n" + url)
    webbrowser.open(url)
    with http.server.HTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.handle_request()
    if "code" not in result:
        raise SystemExit(f"sign-in failed: {result.get('error', 'no code returned')}")
    body = urllib.parse.urlencode(
        {
            "code": result["code"],
            "client_id": args.client_id,
            "client_secret": args.client_secret,
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        }
    ).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", body, timeout=30) as resp:
        token = json.loads(resp.read())
    if "refresh_token" not in token:
        raise SystemExit(
            "Google returned no refresh token: remove the app at "
            "myaccount.google.com/permissions and retry"
        )
    print("\nRefresh token (keep it secret):\n" + token["refresh_token"])


if __name__ == "__main__":
    main()
