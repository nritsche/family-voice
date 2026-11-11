"""Sign in to Yoto (OAuth PKCE, loopback redirect) and keep a valid access token.

Run directly to sign in once:  python3 yoto_auth.py
Other scripts call get_access_token(), which refreshes and saves tokens as needed.
Flow per https://yoto.dev/authentication/headless-cli-auth
"""
import base64
import hashlib
import http.server
import json
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser

from storage import load_json, save_json

CLIENT_ID = load_json("family.json")["yoto_client_id"]
REDIRECT_URI = "http://127.0.0.1:8787/callback"
SCOPES = "user:content:manage offline_access"
AUTHORIZE_URL = "https://login.yotoplay.com/authorize"
TOKEN_URL = "https://login.yotoplay.com/oauth/token"
TOKEN_FILE = ".tokens.json"


def _post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


def _save(tokens):
    save_json(TOKEN_FILE, tokens)


def _is_expired(access_token):
    payload = access_token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    exp = json.loads(base64.urlsafe_b64decode(payload))["exp"]
    return exp < time.time() + 30


def login():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {
        "audience": "https://api.yotoplay.com",
        "scope": SCOPES,
        "response_type": "code",
        "client_id": CLIENT_ID,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "redirect_uri": REDIRECT_URI,
    }
    result = {}

    class Callback(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<p>Login complete. You can close this tab.</p>")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8787), Callback)
    url = AUTHORIZE_URL + "?" + urllib.parse.urlencode(params)
    print("Opening browser to sign in. If it doesn't open, visit:\n" + url)
    webbrowser.open(url)
    while "code" not in result and "error" not in result:
        server.handle_request()
    server.server_close()
    if "error" in result:
        raise SystemExit(f"Sign-in failed: {result.get('error')} {result.get('error_description', '')}")

    tokens = _post_form(TOKEN_URL, {
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "code_verifier": verifier,
        "code": result["code"],
        "redirect_uri": REDIRECT_URI,
    })
    _save(tokens)
    print("Signed in. Tokens saved to", TOKEN_FILE)


def get_access_token():
    tokens = load_json(TOKEN_FILE)
    if not tokens:
        raise SystemExit("Not signed in. Run: python3 yoto_auth.py")
    if _is_expired(tokens["access_token"]):
        # Refresh tokens are single-use, so always store the new one.
        fresh = _post_form(TOKEN_URL, {
            "grant_type": "refresh_token",
            "client_id": CLIENT_ID,
            "refresh_token": tokens["refresh_token"],
        })
        tokens["access_token"] = fresh["access_token"]
        tokens["refresh_token"] = fresh.get("refresh_token", tokens["refresh_token"])
        _save(tokens)
    return tokens["access_token"]


if __name__ == "__main__":
    login()
