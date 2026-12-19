"""
Enhanced Spotify API Client
Handles authentication and provides methods for interacting with Spotify Web API
Supports both Client Credentials Flow (public data) and Authorization Code Flow
with PKCE (personal data)
"""

import os
import base64
import hashlib
import html
import json
import math
import queue
import secrets
import socket
import tempfile
import time
import webbrowser
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Optional, Dict, List, Any, Tuple
import requests
from requests import post, RequestException
from dotenv import load_dotenv
from urllib.parse import urlencode, parse_qs, urlparse
from http.server import HTTPServer, BaseHTTPRequestHandler

from classifier import classify
from playlist_tools import (ITEM_URI, compare_restoration, entry_item, item_uri, playlist_item_uri,
                            playlist_rows, valid_item_id, valid_playlist_id, valid_snapshot,
                            validate_source, validated_saved_entries, write_backup)

load_dotenv()

TOKEN_URL = "https://accounts.spotify.com/api/token"
AUTHORIZE_URL = "https://accounts.spotify.com/authorize"

# Spotify only accepts loopback IP literals for plain-http redirect URIs
# ("localhost" is rejected since 2025). This must match the dashboard exactly.
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8888/callback"

TOKEN_PATH = Path.home() / ".config" / "spotify-cleanup" / "tokens.json"
GENRE_CACHE_PATH = TOKEN_PATH.parent / "artist_genres.json"
GENRE_CACHE_MAX_AGE_SECONDS = 90 * 24 * 3600  # re-check an artist's genres after 90 days
GENRE_FETCH_WORKERS = 2                        # parallel artist lookups (gentle on rate limits)

LOGIN_TIMEOUT_SECONDS = 300

API_BASE = "https://api.spotify.com/v1"
MAX_RETRIES = 5                  # for 429 / 5xx / network errors
MAX_RETRY_AFTER_SECONDS = 120    # give up instead of sleeping longer than this
PAGE_LIMIT = 50                  # max page size for /me/tracks, /me/playlists, ...
SEARCH_PAGE_LIMIT = 10           # /search max since Feb 2026
SEARCH_MAX_OFFSET = 1000
ARTIST_ALBUMS_PAGE_LIMIT = 10    # /artists/{id}/albums max
PLAYLIST_BATCH_SIZE = 100        # /playlists/{id}/items add/remove max
LIBRARY_BATCH_SIZE = 40          # /me/library save/remove max

SCOPES = [
    "user-read-private",
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-public",
    "playlist-modify-private",
    "user-library-read",
    "user-library-modify",
    "user-top-read",
    "user-read-recently-played",
]


class SpotifyAuthError(Exception):
    """Raised when logging in to Spotify fails"""

    def __init__(self, message, *, status_code=None, error_code=None):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


class SpotifyAPIError(Exception):
    """Raised when a Spotify Web API request fails"""

    def __init__(self, status_code: Optional[int], message: str, url: str,
                 retry_after: Optional[int] = None, *, quota_exceeded=False):
        self.status_code = status_code
        self.retry_after = retry_after
        self.quota_exceeded = quota_exceeded
        self.message = message
        self.url = url
        path = urlparse(url).path
        prefix = f"Spotify API error {status_code}" if status_code else "Spotify API error"
        super().__init__(f"{prefix} on {path}: {message}")


@dataclass(frozen=True)
class GenreEvidence:
    state: str
    genres: tuple = ()
    expired: bool = False


def _valid_genres(value):
    return isinstance(value, list) and all(isinstance(g, str) and g.strip() for g in value)


def _valid_genre_row(row, now):
    return (isinstance(row, dict) and _valid_seconds(row.get("t")) and row["t"] <= now
            and _valid_genres(row.get("g")))


@contextmanager
def _genre_writer_lock():
    """Lock a stable sibling, since publishing replaces the cache inode."""
    try:
        import fcntl
    except ImportError:
        raise OSError("Shared genre caching requires POSIX file locking.") from None
    path = GENRE_CACHE_PATH
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        deadline = time.monotonic() + 2
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Artist cache is busy. Retry later.") from None
                time.sleep(0.02)
        yield
    finally:
        # Closing releases flock even on cancellation. Never unlink the shared lock.
        os.close(fd)


def _rate_limit(response):
    """Return a terminal quota signal separately from ordinary throttling."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    quota = isinstance(error, dict) and error.get("reason") == "QUOTA_EXCEEDED"
    header = response.headers.get("Retry-After")
    try:
        delay = int(header)
    except (ValueError, TypeError):
        try:
            delay = math.ceil(parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError, OSError):
            delay = MAX_RETRY_AFTER_SECONDS if quota else 1
    return quota, max(1, delay)


class _GenreRun:
    """Coordinate admission to the HTTP transport and the first terminal stop."""

    def __init__(self):
        self.lock = threading.RLock()
        self.stopped = threading.Event()
        self.requests = self.active = self.in_flight_at_stop = 0
        self.blocked_until = 0
        self.reason = None

    def stop(self, reason, until=0):
        with self.lock:
            if not self.stopped.is_set():
                self.in_flight_at_stop = self.active
                self.reason = reason
                self.stopped.set()
            if reason == "quota":
                self.reason = reason
            self.blocked_until = max(until, self.blocked_until)

    def check(self, url):
        if self.stopped.is_set():
            raise SpotifyAPIError(429, "Artist lookup stopped.", url)

    @contextmanager
    def request(self, url):
        with self.lock:
            self.check(url)
            self.requests += 1
            self.active += 1
        try:
            yield
        finally:
            with self.lock:
                self.active -= 1


def operation_error(exc):
    """Keep local diagnostics, never echo network exceptions or response bodies."""
    if isinstance(exc, KeyboardInterrupt):
        return "Operation cancelled."
    if isinstance(exc, RequestException):
        return "Network request failed."
    if isinstance(exc, (SpotifyAuthError, SpotifyAPIError, ValueError, OSError)):
        return str(exc) or "Operation failed."
    return "Unexpected interruption during the operation."


def _write_result(total, **details):
    """Only eligible write operations enter the four counters."""
    return dict(total=total, acknowledged=0, rejected=0, uncertain=0, not_attempted=total,
                skipped=0, already_present=0, errors=[], **details)


@dataclass
class _Attempt:
    # A rejected request stays rejected if a retry fails its preflight.
    outcome: str = "not_attempted"


@contextmanager
def _record_write(result, size):
    """Record one logical batch once, including interruptions during preflight or I/O."""
    attempt = _Attempt()
    try:
        yield attempt
        if attempt.outcome != "acknowledged":
            result["errors"].append("Missing write acknowledgement.")
    except (Exception, KeyboardInterrupt) as exc:
        result["errors"].append(operation_error(exc))
    finally:
        if attempt.outcome != "not_attempted":
            result["not_attempted"] -= size
            result[attempt.outcome] += size


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    """Read an environment variable, ignoring surrounding whitespace"""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _valid_token(value):
    return (isinstance(value, str) and bool(value) and value.isascii()
            and value.isprintable() and " " not in value)


def _validate_limit(limit):
    if type(limit) is not int or limit <= 0:
        raise ValueError("Result limit must be a positive integer.")


def _valid_seconds(value):
    # Exclude booleans, non-finite floats and dates beyond year 9999.
    return type(value) in (int, float) and 0 <= value <= 253402300799


def _pkce_pair() -> Tuple[str, str]:
    """Create a PKCE code verifier and its S256 code challenge"""
    verifier = secrets.token_urlsafe(64)  # 86 chars, within the 43-128 allowed
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


class SpotifyCallbackHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the Spotify OAuth callback.

    Reads its settings from the server object: callback_path, expected_state
    and result_queue. Puts ("code", code) or ("error", message) on the queue.
    """

    def _respond(self, status: int, title: str, color: str, body: str):
        self.send_response(status)
        self.send_header("Content-type", "text/html; charset=utf-8")
        self.end_headers()
        page = f"""
            <html>
            <head><title>{title}</title></head>
            <body style="font-family: Arial, sans-serif; text-align: center; padding: 50px;">
                <h1 style="color: {color};">{title}</h1>
                {body}
            </body>
            </html>
            """
        self.wfile.write(page.encode("utf-8"))

    def do_GET(self):
        """Handle GET request from Spotify OAuth callback"""
        parsed_url = urlparse(self.path)

        # Only the callback path counts; ignore e.g. /favicon.ico
        if parsed_url.path != self.server.callback_path:
            self.send_response(404)
            self.end_headers()
            return

        query_params = parse_qs(parsed_url.query)
        auth_code = query_params.get("code", [None])[0]
        error = query_params.get("error", [None])[0]
        state = query_params.get("state", [None])[0]

        if state != self.server.expected_state:
            message = "State mismatch: this response did not come from the login you started"
        elif auth_code:
            self._respond(
                200, "✅ Authentication Successful!", "#1DB954",
                "<p>You can close this window now.</p>"
                '<p style="color: #666;">The application will continue automatically.</p>',
            )
            self.server.result_queue.put(("code", auth_code))
            return
        else:
            message = "access_denied" if error == "access_denied" else "No authorization code received"

        self._respond(
            400, "❌ Authentication Failed", "#FF0000",
            f"<p>Error: {html.escape(message)}</p><p>Please try again.</p>",
        )
        self.server.result_queue.put(("error", message))

    def log_message(self, format, *args):
        """Suppress log messages"""
        pass


class _IPv6HTTPServer(HTTPServer):
    address_family = socket.AF_INET6


class SpotifyClient:
    """Enhanced client for interacting with Spotify Web API with user authentication"""

    def __init__(self, use_user_auth: bool = False):
        self.client_id = _env("CLIENT_ID")
        self.client_secret = _env("CLIENT_SECRET")
        self.redirect_uri = _env("REDIRECT_URI", DEFAULT_REDIRECT_URI)
        self.access_token = None
        self.refresh_token = None
        self.token_expires_at = 0
        self.use_user_auth = use_user_auth
        self.session = requests.Session()
        self._token_lock = threading.RLock()  # artist lookups run in parallel
        # A personal client belongs to one invocation. Never transfer its work
        # (including selections already read) to another account.
        self._account_id = None
        self._verified_token = None
        self._profile = None
        self._auth_interrupted = False
        self._artist_genre_cache: Optional[Dict[str, Dict[str, Any]]] = None
        self._genre_cache_stamp = None
        self._genre_blocked_until = 0.0
        self._genre_block_reason = None
        self._genre_run = None
        self._artist_absences = {}
        self.genre_evidence = {}
        self.genre_coverage = {}

        if not self.client_id:
            raise ValueError("CLIENT_ID must be set in .env file")
        # The user login uses PKCE and needs no secret; public-data mode does.
        if not use_user_auth and not self.client_secret:
            raise ValueError("CLIENT_SECRET must be set in .env file")

    def _get_client_credentials_token(self) -> str:
        """Get access token using client credentials flow (for public data)"""
        if self.access_token and time.time() < self.token_expires_at:
            return self.access_token

        auth_string = f"{self.client_id}:{self.client_secret}"
        auth_base64 = base64.b64encode(auth_string.encode("utf-8")).decode("utf-8")

        headers = {
            "Authorization": f"Basic {auth_base64}",
            "Content-Type": "application/x-www-form-urlencoded"
        }
        data = {"grant_type": "client_credentials"}

        try:
            result = post(TOKEN_URL, headers=headers, data=data, timeout=30)
            result.raise_for_status()
            json_result = result.json()

            self.access_token = json_result["access_token"]
            self.token_expires_at = time.time() + json_result["expires_in"] - 60

            return self.access_token
        except (RequestException, KeyError, TypeError, ValueError):
            raise SpotifyAuthError("Could not obtain a catalog token. Check the client configuration.") from None

    def _get_user_auth_token(self) -> str:
        """Get access token using authorization code flow (for personal data)"""
        if self.access_token and time.time() < self.token_expires_at:
            return self.access_token

        # If we have a refresh token, try to refresh
        if self.refresh_token:
            return self._refresh_access_token()

        # Otherwise, we need to authenticate the user
        return self._authenticate_user()

    def ensure_logged_in(self):
        """Log in now (opening the browser if needed) so it doesn't happen mid-command"""
        if self.use_user_auth:
            self._get_auth_header()

    def _parse_redirect_uri(self) -> Tuple[str, int, str]:
        """Validate REDIRECT_URI and return (host, port, path)"""
        parsed = urlparse(self.redirect_uri)
        host = parsed.hostname or ""
        fix_hint = (
            f"Set REDIRECT_URI={DEFAULT_REDIRECT_URI} in .env and register the exact "
            "same URI in your app's settings on https://developer.spotify.com/dashboard"
        )

        if host == "localhost":
            raise SpotifyAuthError(
                f"REDIRECT_URI is '{self.redirect_uri}', but Spotify no longer accepts "
                f"'localhost'. {fix_hint}"
            )
        if parsed.scheme != "http" or host not in ("127.0.0.1", "::1") or not parsed.port:
            raise SpotifyAuthError(
                f"REDIRECT_URI '{self.redirect_uri}' must be a loopback address with a "
                f"port, like {DEFAULT_REDIRECT_URI}. {fix_hint}"
            )
        return host, parsed.port, parsed.path or "/"

    def _start_callback_server(self, expected_state: str):
        """Start a local server on REDIRECT_URI to receive the OAuth callback"""
        host, port, path = self._parse_redirect_uri()
        server_class = _IPv6HTTPServer if ":" in host else HTTPServer

        try:
            server = server_class((host, port), SpotifyCallbackHandler)
        except OSError as e:
            raise SpotifyAuthError(
                f"Can't listen on {host}:{port} for the Spotify login ({e}). Close "
                "whatever is using that port, or choose another port and update "
                "REDIRECT_URI both in .env and in the Spotify dashboard."
            )

        server.callback_path = path
        server.expected_state = expected_state
        server.result_queue = queue.Queue()

        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        return server

    def _authenticate_user(self) -> str:
        """Log the user in through the browser (Authorization Code with PKCE)"""
        state = secrets.token_urlsafe(16)
        code_verifier, code_challenge = _pkce_pair()

        server = self._start_callback_server(state)

        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
        }
        auth_url_with_params = f"{AUTHORIZE_URL}?{urlencode(params)}"

        print("\n🔐 Please log in to Spotify in your browser...")
        print("If the browser didn't open, paste this URL into it:")
        print(f"{auth_url_with_params}\n")

        try:
            webbrowser.open(auth_url_with_params)
            kind, value = server.result_queue.get(timeout=LOGIN_TIMEOUT_SECONDS)
        except queue.Empty:
            raise SpotifyAuthError("Login timed out after 5 minutes. Please try again.")
        finally:
            server.shutdown()
            server.server_close()

        if kind == "error":
            raise SpotifyAuthError(f"Spotify login failed: {value}")

        print("✅ Authentication successful! Processing...")
        return self._exchange_code_for_token(value, code_verifier)

    def _request_user_token(self, data: Dict[str, str]) -> Dict[str, Any]:
        """Validate token responses without printing credentials or response bodies."""
        try:
            result = post(
                TOKEN_URL,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data=data,
                timeout=30,
            )
        except RequestException:
            raise SpotifyAuthError("Could not reach the Spotify token service.") from None

        try:
            body = result.json()
        except ValueError:
            body = None
        if result.status_code != 200:
            code = body.get("error") if isinstance(body, dict) else None
            messages = {
                "invalid_grant": "Spotify rejected the authorization grant.",
                "invalid_request": "Spotify rejected the token request format.",
                "invalid_client": "Check the Spotify client configuration.",
                "unauthorized_client": "The Spotify client is not authorized.",
            }
            if not isinstance(code, str):
                code = None
            if result.status_code >= 500 or result.status_code == 429:
                message = "Spotify token service temporarily unavailable."
            else:
                message = messages.get(code, "Spotify token request failed.")
            raise SpotifyAuthError(f"{message} (HTTP {result.status_code})",
                                   status_code=result.status_code, error_code=code)
        if (not isinstance(body, dict) or not _valid_token(body.get("access_token"))
                or not _valid_seconds(body.get("expires_in")) or not body["expires_in"]
                or ("refresh_token" in body and not _valid_token(body["refresh_token"]))):
            raise SpotifyAuthError("Malformed Spotify token response.")
        return body

    def _exchange_code_for_token(self, auth_code: str, code_verifier: str) -> str:
        """Exchange authorization code for access token"""
        json_result = self._request_user_token({
            "grant_type": "authorization_code",
            "code": auth_code,
            "redirect_uri": self.redirect_uri,
            "client_id": self.client_id,
            "code_verifier": code_verifier,
        })

        self._verified_token = None
        self.access_token = json_result["access_token"]
        self.refresh_token = json_result.get("refresh_token")
        self.token_expires_at = time.time() + json_result["expires_in"] - 60
        self._save_tokens()

        return self.access_token

    def _refresh_access_token(self) -> str:
        """Only a rejected grant justifies discarding the saved login."""
        try:
            json_result = self._request_user_token({
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
                "client_id": self.client_id,
            })
        except SpotifyAuthError as e:
            if e.error_code == "invalid_grant" and e.status_code in (400, 401):
                # Revoked or invalid refresh token: forget it and log in again
                print("🔄 Saved Spotify login is no longer valid, logging in again...")
                self._clear_tokens()
                return self._authenticate_user()
            raise

        self._verified_token = None
        self.access_token = json_result["access_token"]
        # Spotify may rotate the refresh token; keep the new one if given
        self.refresh_token = json_result.get("refresh_token", self.refresh_token)
        self.token_expires_at = time.time() + json_result["expires_in"] - 60
        self._save_tokens()

        return self.access_token

    def _save_tokens(self):
        """Save tokens to a file only the current user can read"""
        if not self.refresh_token:
            return
        tokens = {
            "client_id": self.client_id,
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.token_expires_at,
        }
        temporary = None
        try:
            TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            # NamedTemporaryFile creates a private file on the same filesystem.
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                             dir=TOKEN_PATH.parent, prefix=".tokens-") as f:
                temporary = Path(f.name)
                json.dump(tokens, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, TOKEN_PATH)
            temporary = None
        except OSError:
            raise SpotifyAuthError("Could not save Spotify credentials safely.") from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    raise SpotifyAuthError("Could not remove the temporary credential file.") from None

    def _load_tokens(self):
        """Load tokens from file if available and issued for this app"""
        try:
            with open(TOKEN_PATH, "r", encoding="utf-8") as f:
                tokens = json.load(f)
        except (FileNotFoundError, ValueError, RecursionError):
            return
        except OSError:
            raise SpotifyAuthError("Could not read the Spotify credential cache.") from None

        if (not isinstance(tokens, dict) or tokens.get("client_id") != self.client_id
                or not _valid_token(tokens.get("access_token"))
                or not _valid_token(tokens.get("refresh_token"))
                or not _valid_seconds(tokens.get("expires_at"))):
            return

        self.access_token = tokens.get("access_token")
        self.refresh_token = tokens.get("refresh_token")
        self.token_expires_at = tokens.get("expires_at", 0)

    def _clear_tokens(self):
        """Forget the current tokens and delete the token file"""
        self.access_token = None
        self.refresh_token = None
        self.token_expires_at = 0
        try:
            TOKEN_PATH.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            raise SpotifyAuthError("Could not clear the rejected Spotify login.") from None

    def _get_token(self) -> str:
        """Get access token based on authentication mode"""
        with self._token_lock:
            return self._get_token_unlocked()

    def _get_token_unlocked(self) -> str:
        if self.use_user_auth:
            # Try to load existing tokens first
            if not self.access_token and not self.refresh_token:
                self._load_tokens()
            return self._get_user_auth_token()
        else:
            return self._get_client_credentials_token()

    def _get_auth_header(self) -> Dict[str, str]:
        """Only issue personal requests with a token verified for this invocation."""
        if not self.use_user_auth:
            return {"Authorization": f"Bearer {self._get_token()}"}
        with self._token_lock:
            if self._auth_interrupted:
                raise SpotifyAuthError("Authentication interrupted. Start a fresh invocation.")
            try:
                if (self._verified_token is None or self.access_token != self._verified_token
                        or time.time() >= self.token_expires_at):
                    self._verify_account()
                return {"Authorization": f"Bearer {self._verified_token}"}
            except SpotifyAuthError:
                self._auth_interrupted = True
                self._profile = None
                self._verified_token = None
                raise

    def _verify_account(self):
        """Called under the token lock, including after refresh or browser login."""
        try:
            profile = self._request_with_retries(API_BASE + "/me", identity_check=True)
        except SpotifyAPIError:
            raise SpotifyAuthError(
                "Could not verify the Spotify account. Start a fresh invocation."
            ) from None
        account_id = profile.get("id") if isinstance(profile, dict) else None
        if (not isinstance(account_id, str) or not account_id
                or account_id != account_id.strip() or not account_id.isprintable()):
            raise SpotifyAuthError("Could not verify the Spotify account. Start a fresh invocation.")
        if self._account_id is not None and account_id != self._account_id:
            raise SpotifyAuthError("Spotify account changed. Selection discarded. Start a fresh invocation.")
        self._account_id = account_id
        self._profile = profile
        self._verified_token = self.access_token

    # ------------------------------------------------------------------
    # HTTP layer
    # ------------------------------------------------------------------
    def _invalidate_access_token(self):
        """Force the next request to refresh (or re-fetch) the access token"""
        with self._token_lock:
            self.token_expires_at = 0
            self._verified_token = None

    def _make_request(self, url: str, params: Optional[Dict] = None, method: str = "GET",
                      data: Optional[Dict] = None, *, before_retry=None, write=None) -> Dict[str, Any]:
        """Retry safe reads and explicit short rate limits or authentication rejections."""
        if not url.startswith("http"):
            url = API_BASE + url
        return self._request_with_retries(url, params, method.upper(), data,
                                          before_retry=before_retry, write=write)

    def _request_with_retries(self, url, params=None, method="GET", data=None, *,
                              identity_check=False, before_retry=None, write=None):
        # Only the identity probe itself may use an unverified personal token.
        if identity_check and (method != "GET" or url != API_BASE + "/me"):
            raise ValueError("Invalid account verification request.")
        refreshed = False
        if method != "GET" and write is None:
            write = _Attempt()

        run = self._genre_run
        for attempt in range(MAX_RETRIES + 1):
            if run:
                if attempt:
                    self._check_genre_block(run)
                run.check(url)
            if attempt and before_retry is not None:
                before_retry()
            if identity_check:
                headers = {"Authorization": f"Bearer {self._get_token()}"}
            else:
                headers = self._get_auth_header()
            if run:
                # Authorization may have paused while another process published a stop.
                self._check_genre_block(run)
                run.check(url)
            if write is not None:
                # A redirect can replay a mutation without running the safety checks.
                write.outcome = "uncertain"
            try:
                with run.request(url) if run and not identity_check else nullcontext():
                    result = self.session.request(method, url, headers=headers, params=params,
                                                  json=data, timeout=30, allow_redirects=False)
            except RequestException:
                if write is not None:
                    raise SpotifyAPIError(None, "Network interruption during write.", url) from None
                if attempt < MAX_RETRIES:
                    time.sleep(2 ** attempt)
                    continue
                raise SpotifyAPIError(None, "Network error while reading Spotify.", url) from None

            status = result.status_code
            if type(status) is not int:
                raise SpotifyAPIError(None, "Invalid HTTP response.", url)
            if write is not None and 400 <= status < 500 and status != 408:
                write.outcome = "rejected"

            if status in (429, 403):
                quota, wait = _rate_limit(result)
                if quota or (status == 429 and (wait > MAX_RETRY_AFTER_SECONDS or attempt == MAX_RETRIES)):
                    if run:
                        run.stop("quota" if quota else "rate limit", time.time() + wait)
                        # Other clients must see the stop even while our earlier reads drain.
                        with run.lock:
                            self._remember_genre_block(run.blocked_until, run.reason)
                            self._save_genre_cache()
                    reason = "Spotify quota exhausted (QUOTA_EXCEEDED)" if quota else "Spotify rate limit"
                    raise SpotifyAPIError(
                        status, f"{reason}. Retry after {wait} seconds.",
                        url, retry_after=wait, quota_exceeded=quota)
            if status == 429:
                print(f"⏳ Rate limited by Spotify, waiting {wait}s...")
                time.sleep(wait + 1)
                continue

            if status == 401 and refreshed and self.use_user_auth:
                with self._token_lock:
                    self._auth_interrupted = True
                raise SpotifyAuthError("Spotify rejected the renewed login. Start a fresh invocation.")
            if status == 401 and not refreshed and attempt < MAX_RETRIES:
                refreshed = True
                self._invalidate_access_token()
                continue

            if status >= 500 and write is None and attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue

            if not 200 <= status < 300:
                if write is not None and write.outcome == "uncertain":
                    raise SpotifyAPIError(status, "No reliable response to the write.", url)
                raise SpotifyAPIError(status, "Request rejected." if status < 500 else "Service unavailable.", url)

            if write is not None:
                if url == API_BASE + "/me/library" and method in ("PUT", "DELETE"):
                    if status in (200, 204) and result.content == b"":
                        write.outcome = "acknowledged"
                        return {}
                    raise SpotifyAPIError(status, "Unexpected library write response.", url)
                if status not in (200, 201):
                    raise SpotifyAPIError(status, "Unexpected playlist write status.", url)
            try:
                body = result.json()
            except ValueError:
                raise SpotifyAPIError(status, "Invalid JSON response.", url) from None
            if not isinstance(body, dict) or "error" in body:
                raise SpotifyAPIError(status, "Invalid response from Spotify.", url)
            if write is not None:
                if not valid_snapshot(body.get("snapshot_id")):
                    raise SpotifyAPIError(status, "Invalid snapshot in write response.", url)
                if url == API_BASE + "/me/playlists":
                    owner = body.get("owner")
                    if (not valid_playlist_id(body.get("id")) or not isinstance(body.get("name"), str)
                            or not body["name"].strip() or type(body.get("public")) is not bool
                            or not isinstance(owner, dict) or not isinstance(owner.get("id"), str)
                            or not owner["id"].strip()):
                        raise SpotifyAPIError(status, "Incomplete playlist creation response.", url)
                write.outcome = "acknowledged"
            return body

        raise SpotifyAPIError(None, "Gave up after repeated retries", url)

    def _paginate(self, url: str, params: Optional[Dict] = None,
                  max_items: Optional[int] = None) -> List[Dict[str, Any]]:
        """Check page continuity before treating an absence as evidence."""
        if max_items is not None:
            _validate_limit(max_items)
        items: List[Dict[str, Any]] = []
        next_url: Optional[str] = url
        next_params = params
        endpoint = API_BASE + url
        inventory = url == "/me/playlists"
        require_total = inventory or url.startswith("/playlists/")
        playlist_ids = set()
        total = None
        while next_url:
            page = self._make_request(next_url, next_params)
            if not isinstance(page, dict) or not isinstance(page.get("items"), list) or "next" not in page:
                raise SpotifyAPIError(None, "Incomplete page from Spotify", url)
            batch = page["items"]
            if "offset" in page and (type(page["offset"]) is not int or page["offset"] != len(items)):
                raise SpotifyAPIError(None, "Unexpected page offset", url)
            if "limit" in page and (type(page["limit"]) is not int or page["limit"] < max(1, len(batch))):
                raise SpotifyAPIError(None, "Invalid page limit", url)
            if require_total or "total" in page or total is not None:
                reported = page.get("total")
                if type(reported) is not int or reported < 0 or (total is not None and total != reported):
                    raise SpotifyAPIError(None, "Missing or inconsistent page total", url)
                total = reported
            if inventory:
                for playlist in batch:
                    pid = playlist.get("id") if isinstance(playlist, dict) else None
                    if not valid_playlist_id(pid) or pid in playlist_ids:
                        raise SpotifyAPIError(None, "Invalid or repeated playlist ID in inventory", url)
                    playlist_ids.add(pid)
            items.extend(batch)
            next_url = page.get("next")
            if total is not None and (len(items) > total or (next_url is None) != (len(items) == total)):
                raise SpotifyAPIError(None, f"Incomplete listing ({len(items)} of {total}). Try again.", url)
            if next_url is not None:
                if not batch or not isinstance(next_url, str) or not next_url.startswith(endpoint + "?"):
                    raise SpotifyAPIError(None, "Invalid pagination link or empty intermediate page", url)
                link = urlparse(next_url)
                try:
                    query = parse_qs(link.query, keep_blank_values=True, strict_parsing=True)
                except ValueError:
                    raise SpotifyAPIError(None, "Malformed pagination query", url) from None
                if link.fragment or query.get("offset") != [str(len(items))]:
                    raise SpotifyAPIError(None, "Pagination link skips or repeats entries", url)
                if "limit" in query:
                    limits = query["limit"]
                    if len(limits) != 1 or not limits[0].isascii() or not limits[0].isdigit() or not limits[0].strip("0"):
                        raise SpotifyAPIError(None, "Invalid continuation limit", url)
            if max_items is not None and len(items) >= max_items:
                return items[:max_items]
            next_params = None  # the `next` URL already carries the query
        return items

    def _require_user_auth(self):
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")

    @staticmethod
    def _source_tracks(tracks):
        """Liked Songs is track-only, so a bare ID here has a known type."""
        for track in tracks:
            if not track or track.get("is_local"):
                continue
            uri = item_uri(track, default_type="track")
            if uri is not None:
                if not uri.startswith("spotify:track:"):
                    raise ValueError("Expected a Spotify track in the source selection.")
                yield uri, track

    @classmethod
    def track_uris(cls, tracks: List[Dict[str, Any]]) -> Tuple[List[str], int]:
        """Preserve order and repeats for explicit creation."""
        uris = [uri for uri, _ in cls._source_tracks(tracks)]
        return uris, len(tracks) - len(uris)

    # ------------------------------------------------------------------
    # Public data methods (work with both auth modes)
    # ------------------------------------------------------------------
    @staticmethod
    def _search_continuation(link, query, item_type, end):
        """Check the next raw position without following a server-supplied URL."""
        if not isinstance(link, str) or not link.startswith(API_BASE + "/search?"):
            raise SpotifyAPIError(None, "Invalid search continuation.", "/search")
        parsed = urlparse(link)
        try:
            fields = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            raise SpotifyAPIError(None, "Invalid search continuation.", "/search") from None
        # Every nonterminal page is nonempty, so a repeated link cannot match the new end.
        if (parsed.fragment or fields.get("offset") != [str(end)]
                or fields.get("q", [query]) != [query] or fields.get("type", [item_type]) != [item_type]):
            raise SpotifyAPIError(None, "Search continuation skipped or repeated positions or changed the query.",
                                  "/search")
        sizes = fields.get("limit", [str(SEARCH_PAGE_LIMIT)])
        if len(sizes) != 1 or sizes[0] not in {str(n) for n in range(1, SEARCH_PAGE_LIMIT + 1)}:
            raise SpotifyAPIError(None, "Invalid search continuation limit.", "/search")
        return int(sizes[0])

    def _search(self, query: str, item_type: str, limit: int) -> List[Dict[str, Any]]:
        """Count raw positions for paging and distinct usable IDs for the result limit."""
        _validate_limit(limit)
        results: List[Dict[str, Any]] = []
        seen_ids = set()
        offset = 0
        total = None
        page_size = min(SEARCH_PAGE_LIMIT, limit)
        while len(results) < limit:
            if offset > SEARCH_MAX_OFFSET:
                raise SpotifyAPIError(None, "Incomplete search. The catalog offset limit was reached.", "/search")
            response = self._make_request("/search", {
                "q": query, "type": item_type, "limit": page_size, "offset": offset,
            })
            page = response.get(f"{item_type}s")
            if not isinstance(page, dict) or not isinstance(page.get("items"), list) or "next" not in page:
                raise SpotifyAPIError(None, "Incomplete search response.", "/search")
            batch = page["items"]
            reported_size = page.get("limit", page_size)
            reported_offset = page.get("offset", offset)
            if (type(reported_offset) is not int or reported_offset != offset
                    or type(reported_size) is not int or not max(1, len(batch)) <= reported_size <= page_size):
                raise SpotifyAPIError(None, "Invalid search page offset or size.", "/search")
            end = offset + len(batch)
            next_link = page["next"]
            if "total" in page or total is not None:
                reported = page.get("total")
                if (type(reported) is not int or reported < end or (total is not None and total != reported)
                        or (next_link is None) != (end == reported)):
                    raise SpotifyAPIError(None, "Incomplete search or inconsistent total.", "/search")
                total = reported
            if next_link is not None:
                if not batch:
                    raise SpotifyAPIError(None, "Empty intermediate search page.", "/search")
                page_size = self._search_continuation(next_link, query, item_type, end)

            for item in batch:
                if item is None:
                    continue
                if (not isinstance(item, dict) or not valid_item_id(item.get("id"))
                        or item.get("type", item_type) != item_type):
                    raise SpotifyAPIError(None, "Invalid search result.", "/search")
                if item["id"] not in seen_ids:
                    seen_ids.add(item["id"])
                    results.append(item)
            if next_link is None:
                break
            offset = end
        return results[:limit]

    def search_artist(self, artist_name: str) -> Optional[Dict[str, Any]]:
        """Search for an artist by name and return the best match"""
        artists = self._search(artist_name, "artist", 1)
        return artists[0] if artists else None

    def search_tracks(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Search for tracks"""
        return self._search(query, "track", limit)

    def get_artist_albums(self, artist_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Get albums and singles for an artist (paged 10 at a time)"""
        _validate_limit(limit)
        return self._paginate(f"/artists/{artist_id}/albums",
                              {"limit": ARTIST_ALBUMS_PAGE_LIMIT, "include_groups": "album,single"},
                              max_items=limit)

    def get_playlist(self, playlist_id: str) -> Dict[str, Any]:
        """Get playlist details"""
        return self._make_request(f"/playlists/{playlist_id}")

    def get_track_details(self, track_id: str) -> Dict[str, Any]:
        """Get detailed track information including release date"""
        return self._make_request(f"/tracks/{track_id}")

    # ------------------------------------------------------------------
    # Personal data methods (require user authentication)
    # ------------------------------------------------------------------
    def get_current_user_profile(self) -> Dict[str, Any]:
        """Get current user's profile"""
        self._require_user_auth()
        with self._token_lock:
            self.ensure_logged_in()
            return self._profile.copy()

    def get_user_playlists(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Get the current user's playlists (all of them unless limit is given)"""
        if limit is not None:
            _validate_limit(limit)
        self._require_user_auth()
        return self._paginate("/me/playlists", {"limit": PAGE_LIMIT}, max_items=limit)

    def get_owned_playlists(self):
        """Only return a complete, validated inventory. Never cache a failed read."""
        owned, _ = self._playlist_inventory()
        return owned

    def _playlist_inventory(self):
        """Keep ordered identities even for followed playlists that shift page boundaries."""
        me = self.get_current_user_profile().get("id")
        if not me:
            raise SpotifyAPIError(None, "Could not identify your Spotify account", "/me")
        owned = []
        inventory = []
        for playlist in self.get_user_playlists():
            owner = playlist.get("owner")
            if (not isinstance(playlist.get("name"), str) or not playlist["name"].strip()
                    or not isinstance(owner, dict) or not isinstance(owner.get("id"), str)
                    or not owner["id"].strip() or owner["id"] != owner["id"].strip()):
                raise SpotifyAPIError(None, "Incomplete playlist metadata", "/me/playlists")
            inventory.append((playlist["id"], owner["id"], playlist["name"]))
            if owner["id"] == me:
                owned.append(playlist)
        return owned, tuple(inventory)

    def _organizer_target(self, name, public):
        """Pin the ordered inventory and return a bounded check for each write attempt."""
        def select():
            owned, inventory = self._playlist_inventory()
            matches = [p for p in owned if p["name"] == name]
            if len(matches) > 1:
                ids = ", ".join(p["id"] for p in matches)
                raise ValueError(f"Multiple playlists named {name!r} ({ids}). Rename one before continuing.")
            if matches:
                self._validate_destination(matches[0], matches[0]["id"], public)
            return (matches[0] if matches else None), inventory

        original, baseline = select()

        def confirm(expected=None):
            current, inventory = select()
            if original is None and expected is not None:
                # After our own creation, only the new ID may have appeared.
                inventory = tuple(row for row in inventory if row[0] != expected["id"])
            if inventory != baseline or (current is None) != (expected is None):
                raise ValueError("Playlist inventory changed. Inspect it and run again.")
            if current is not None and (current["id"] != expected["id"]
                                        or current["snapshot_id"] != expected["snapshot_id"]):
                raise ValueError("Selected playlist changed. Inspect it and run again.")

        return original, confirm

    def get_playlist_info(self, playlist_id):
        self._require_user_auth()
        if not valid_playlist_id(playlist_id):
            raise ValueError("Invalid playlist ID.")
        info = self._make_request(f"/playlists/{playlist_id}", {
            "fields": "id,name,description,owner(id),public,snapshot_id,external_urls"
        })
        if (not isinstance(info, dict) or info.get("id") != playlist_id
                or not isinstance(info.get("name"), str)):
            raise ValueError(f"Could not verify playlist {playlist_id}.")
        return info

    def _validate_destination(self, info, playlist_id, public):
        """Check both inventory/creation metadata and fresh reads against explicit intent."""
        me = self.get_current_user_profile()["id"]
        if (not valid_playlist_id(playlist_id) or info.get("id") != playlist_id
                or not isinstance(info.get("name"), str) or not info["name"].strip()):
            raise ValueError("Cannot verify the intended playlist.")
        owner = info.get("owner")
        if not isinstance(owner, dict) or owner.get("id") != me:
            raise ValueError(f"Cannot confirm ownership of playlist {playlist_id}.")
        if type(public) is not bool or info.get("public") is not public:
            expected = "public" if public else "private"
            raise ValueError(f"Cannot confirm {expected} visibility for {playlist_id}. "
                             "Check the playlist's privacy in Spotify.")
        if not valid_snapshot(info.get("snapshot_id")):
            raise ValueError(f"Cannot verify the snapshot of playlist {playlist_id}.")

    def get_destination(self, playlist_id, *, public=False, expected=None):
        """Read an owned destination, optionally pinned to an earlier name and snapshot."""
        info = self.get_playlist_info(playlist_id)
        self._validate_destination(info, playlist_id, public)
        if expected is not None:
            self._validate_destination(expected, playlist_id, public)
            if info["snapshot_id"] != expected["snapshot_id"] or info["name"] != expected["name"]:
                raise ValueError(f"Playlist {playlist_id} changed. Inspect it before continuing.")
        return info

    def get_playlist_entries(self, playlist_id):
        """Fetch all slots, including local files, deleted tracks and episodes."""
        self._require_user_auth()
        return self._paginate(f"/playlists/{playlist_id}/items", {
            "limit": PAGE_LIMIT, "additional_types": "track,episode",
        })

    def get_playlist_tracks(self, playlist_id: str) -> List[Dict[str, Any]]:
        """Return catalog tracks in order. Use get_playlist_entries for all slots."""
        tracks = []
        for entry in self.get_playlist_entries(playlist_id):
            uri = playlist_item_uri(entry)
            if uri and uri.startswith("spotify:track:"):
                tracks.append(entry_item(entry))
        return tracks

    def find_unavailable(self, playlist_id=None):
        """Report potential playback issues without changing anything. None means Liked Songs."""
        self._require_user_auth()
        entries = (self.get_saved_entries() if playlist_id is None
                   else self.get_playlist_entries(playlist_id))
        return len(entries), [row for row in playlist_rows(entries) if row["issue"]]

    def _read_owned_entries(self, playlist, *, public):
        """A backup or duplicate check must describe a single playlist version."""
        playlist_id = playlist["id"]
        self._validate_destination(playlist, playlist_id, public)
        entries = self.get_playlist_entries(playlist_id)
        self.get_destination(playlist_id, public=public, expected=playlist)
        return entries

    def backup_playlist(self, playlist_id, output=None):
        """Write an explicit personal export of one owned playlist."""
        info = self.get_playlist_info(playlist_id)
        return write_backup(info, self._read_owned_entries(info, public=info.get("public")), output)

    def prepare_append(self, playlist_id, *, public=False, backup=False, dry_run=False, expected=None):
        """Preview and live direct additions share the same target and backup reads."""
        info = self.get_destination(playlist_id, public=public, expected=expected)
        if backup:
            entries = self._read_owned_entries(info, public=public)
            for entry in entries:
                playlist_item_uri(entry)
            if not dry_run:
                print(f"Backup saved to {write_backup(info, entries)}")
        return info

    def get_saved_entries(self):
        """Check every slot before filtering, classification or destination selection."""
        self._require_user_auth()
        return validated_saved_entries(self._paginate("/me/tracks", {"limit": PAGE_LIMIT}))

    def get_user_saved_tracks(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get the current user's most recently saved tracks"""
        _validate_limit(limit)
        self._require_user_auth()
        items = self._paginate("/me/tracks", {"limit": min(limit, PAGE_LIMIT)}, max_items=limit)
        return [t for t in map(entry_item, validated_saved_entries(items)) if t]

    def get_all_user_saved_tracks(self) -> List[Dict[str, Any]]:
        """Get all of the user's saved tracks (Liked Songs)"""
        return [t for t in map(entry_item, self.get_saved_entries()) if t]

    def get_user_top_tracks(self, limit: int = 20, time_range: str = "medium_term") -> List[Dict[str, Any]]:
        """Get current user's top tracks (time_range: short_term, medium_term, long_term)"""
        _validate_limit(limit)
        self._require_user_auth()
        return self._paginate("/me/top/tracks",
                              {"limit": min(limit, PAGE_LIMIT), "time_range": time_range},
                              max_items=limit)

    def get_user_recently_played(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get current user's recently played tracks (max 50)"""
        _validate_limit(limit)
        self._require_user_auth()
        result = self._make_request("/me/player/recently-played",
                                    {"limit": min(limit, PAGE_LIMIT)})
        return [item["track"] for item in result.get("items", []) if item.get("track")]

    @staticmethod
    def validate_new_playlist(name, public):
        if not isinstance(name, str) or not name.strip() or type(public) is not bool:
            raise ValueError("A playlist name and explicit visibility are required.")

    def create_playlist(self, name: str, description: str = "", public: bool = False, *,
                        _check_absence=None) -> Dict[str, Any]:
        """Account for creation independently of target verification and population."""
        self._require_user_auth()
        self.validate_new_playlist(name, public)
        result = _write_result(1, playlist=None, playlist_id=None)
        with _record_write(result, 1) as write:
            if _check_absence:
                _check_absence()
            created = self._make_request("/me/playlists", method="POST", write=write,
                                         before_retry=_check_absence, data={
                "name": name, "description": description, "public": public,
            })
            result["playlist_id"] = created["id"]
            verified = self.get_destination(created["id"], public=public, expected=created)
            if verified["name"] != name:
                raise ValueError("The created playlist name differs from the requested name.")
            result["playlist"] = verified
        return result

    def create_restore_destination(self, original, name):
        """A restore must start with an empty private copy distinct from the source."""
        validate_source(original)
        source_id = original["id"]
        creation = self.create_playlist(name, original.get("description") or "", public=False)
        if not creation["errors"]:
            target = creation["playlist"]
            try:
                if target["id"] == source_id:
                    raise ValueError("Refusing to restore into the original playlist.")
                if self._read_owned_entries(target, public=False):
                    raise ValueError("Restore destination is not empty. No entries added.")
            except (Exception, KeyboardInterrupt) as exc:
                creation["errors"].append(operation_error(exc))
                creation["playlist"] = None
        return creation

    def _batched_playlist_change(self, playlist_id: str, track_uris: List[str],
                                 method: str, *, public=False, expected=None, backup=False,
                                 check_selection=None) -> Dict[str, Any]:
        """Stop at the first incomplete batch. Only a valid acknowledgement advances the snapshot."""
        self._require_user_auth()
        result = _write_result(len(track_uris))
        path = f"/playlists/{playlist_id}/items"

        def check_target(pinned):
            if check_selection:
                check_selection(pinned)
            return self.get_destination(playlist_id, public=public, expected=pinned)

        for i in range(0, len(track_uris), PLAYLIST_BATCH_SIZE):
            batch = track_uris[i:i + PLAYLIST_BATCH_SIZE]
            with _record_write(result, len(batch)) as write:
                if backup and i == 0:
                    prepared = self.prepare_append(playlist_id, public=public, backup=True, expected=expected)
                    if expected is None:
                        expected = prepared
                target = check_target(expected)
                if method == "POST":
                    data = {"uris": batch}
                else:
                    data = {"items": [{"uri": uri} for uri in batch],
                            "snapshot_id": target["snapshot_id"]}
                change = self._make_request(
                    path, method=method, data=data, write=write,
                    before_retry=lambda: check_target(target))
                expected = {**target, "snapshot_id": change["snapshot_id"]}
                result["snapshot_id"] = change["snapshot_id"]
            if result["errors"]:
                break
        return result

    def add_tracks_to_playlist(self, playlist_id: str, track_uris: List[str], *,
                               public=False, expected=None, backup=False) -> Dict[str, Any]:
        """Append in order, preserving repeated occurrences."""
        return self._batched_playlist_change(playlist_id, track_uris, "POST", public=public,
                                             expected=expected, backup=backup)

    def add_tracks_to_existing_playlist(self, playlist_id: str, track_uris: List[str], *,
                                        public=False) -> Dict[str, Any]:
        """Add tracks to an existing playlist"""
        return self.add_tracks_to_playlist(playlist_id, track_uris, public=public)

    def remove_tracks_from_playlist(self, playlist_id: str, track_uris: List[str], *,
                                    public=False) -> Dict[str, Any]:
        """Report removal requests independently of actual occurrence counts."""
        return self._batched_playlist_change(playlist_id, track_uris, "DELETE", public=public)

    def _library_change(self, track_ids: List[str], method: str) -> Dict[str, Any]:
        """Stop on the first interruption, including a lost reply to a PUT or DELETE."""
        if not isinstance(track_ids, (list, tuple)):
            raise ValueError("Supply a list of individual Spotify track IDs.")
        ids = tuple(track_ids)
        result = _write_result(len(ids))
        if not all(valid_item_id(identifier) for identifier in ids):
            result["errors"].append("Invalid Spotify track ID. Supply individual alphanumeric IDs only.")
            return result
        self._require_user_auth()
        uris = [f"spotify:track:{identifier}" for identifier in ids]
        for i in range(0, len(uris), LIBRARY_BATCH_SIZE):
            batch = uris[i:i + LIBRARY_BATCH_SIZE]
            with _record_write(result, len(batch)) as write:
                self._make_request("/me/library", {"uris": ",".join(batch)}, method=method, write=write)
            if result["errors"]:
                break
        return result

    def save_tracks(self, track_ids: List[str]) -> Dict[str, Any]:
        """Save tracks to the user's library (Liked Songs)"""
        return self._library_change(track_ids, "PUT")

    def remove_saved_tracks(self, track_ids: List[str]) -> Dict[str, Any]:
        """Remove tracks from the user's library (Liked Songs)"""
        return self._library_change(track_ids, "DELETE")

    def save_track(self, track_id: str) -> Dict[str, Any]:
        """Save a track to user's library"""
        return self.save_tracks([track_id])

    def remove_saved_track(self, track_id: str) -> Dict[str, Any]:
        """Remove a track from user's library"""
        return self.remove_saved_tracks([track_id])

    def _populate_new_playlist(self, creation, uris, skipped=0, *, check_selection=None):
        playlist = creation["playlist"]
        if creation["errors"]:
            result = _write_result(len(uris))
            result["errors"] = creation["errors"].copy()
        else:
            result = self._batched_playlist_change(playlist["id"], uris, "POST", public=playlist["public"],
                                                   expected=playlist, check_selection=check_selection)
        result.update(playlist=playlist, creation=creation, skipped=skipped)
        return result

    def create_playlist_with_tracks(self, name: str, tracks: List[Dict[str, Any]],
                                    description: str = "", public: bool = False) -> Dict[str, Any]:
        """Return addition counts alongside a separate one-operation creation result."""
        uris, skipped = self.track_uris(tracks)
        return self._populate_new_playlist(self.create_playlist(name, description, public), uris, skipped)

    def restore_playlist(self, original, name, uris, skipped=0, *, positions=None):
        """Verify the new copy against the last acknowledged version without retrying writes."""
        if any(not isinstance(uri, str) or not ITEM_URI.fullmatch(uri) for uri in uris):
            raise ValueError("Invalid restore URI.")
        if not uris and skipped:
            raise ValueError("No restorable Spotify items in this backup.")
        if positions is None:
            positions = list(range(1, len(uris) + 1))
        if len(positions) != len(uris):
            raise ValueError("Missing source positions for restoration.")
        creation = self.create_restore_destination(original, name)
        result = self._populate_new_playlist(creation, uris, skipped)
        result["verification"] = "not_attempted"
        if result["errors"]:
            return result

        target = creation["playlist"]
        expected = {**target, "snapshot_id": result.get("snapshot_id", target["snapshot_id"])}
        try:
            before = self.get_destination(target["id"], public=False, expected=expected)
            entries = self._read_owned_entries(before, public=False)
            differences = compare_restoration(uris, positions, entries)
        except (Exception, KeyboardInterrupt) as exc:
            result["verification"] = "uncertain"
            result["errors"].append(f"Restoration uncertain. {operation_error(exc)}")
        else:
            result["verification"] = "incomplete" if differences else "verified"
            if differences:
                result["errors"].append("Restoration incomplete. " + " ".join(differences))
        return result

    # ------------------------------------------------------------------
    # Artist genres (cached on disk) and classical classification
    # ------------------------------------------------------------------
    def _remember_genre_block(self, until, reason):
        if not _valid_seconds(until) or until <= time.time():
            return
        if until > self._genre_blocked_until or (until == self._genre_blocked_until and reason == "quota"):
            self._genre_blocked_until = until
            self._genre_block_reason = "quota" if reason == "quota" else "rate limit"

    def _genre_cache(self, *, force=False):
        """Refresh from atomic publications, retaining newer in-flight results."""
        if self._artist_genre_cache is None:
            self._artist_genre_cache = {}
        cache = self._artist_genre_cache
        try:
            stat = GENRE_CACHE_PATH.stat()
            stamp = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            if not force and stamp == self._genre_cache_stamp:
                return cache
            data = json.loads(GENRE_CACHE_PATH.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._genre_cache_stamp = None
            return cache
        except (ValueError, RecursionError):
            print("Ignoring an unreadable artist cache.")
            return cache
        self._genre_cache_stamp = stamp
        if (not isinstance(data, dict) or type(data.get("version")) is not int
                or data["version"] not in (1, 2)):
            return cache
        self._remember_genre_block(data.get("blocked_until"), data.get("reason"))
        artists = data.get("artists")
        now = time.time()
        if isinstance(artists, dict):
            for artist, row in artists.items():
                # Keep expired timestamps for coverage reporting, never as usable labels.
                if not _valid_genre_row(row, now) or (not row["g"] and data["version"] == 1):
                    continue
                local = cache.get(artist)
                if not _valid_genre_row(local, now) or row["t"] >= local["t"]:
                    cache[artist] = {"g": row["g"], "t": row["t"]}
        return cache

    def _check_genre_block(self, run):
        """A peer can publish a block between artists or during a short retry wait."""
        with run.lock:
            if not run.stopped.is_set():
                self._genre_cache()
                if self._genre_blocked_until > time.time():
                    run.stop(self._genre_block_reason or "rate limit", self._genre_blocked_until)

    def _save_genre_cache(self):
        with _genre_writer_lock():
            cache = self._genre_cache(force=True)
            now = time.time()
            for artist, row in list(cache.items()):
                if not _valid_genre_row(row, now) or now - row["t"] >= GENRE_CACHE_MAX_AGE_SECONDS:
                    del cache[artist]
            if self._genre_blocked_until <= now:
                self._genre_blocked_until = 0
                self._genre_block_reason = None
            temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                               prefix=".genres-", dir=GENRE_CACHE_PATH.parent)
            try:
                with temp:
                    json.dump({"version": 2, "artists": cache,
                               "blocked_until": self._genre_blocked_until,
                               "reason": self._genre_block_reason}, temp)
                    temp.flush()
                    os.fsync(temp.fileno())
                os.replace(temp.name, GENRE_CACHE_PATH)
            finally:
                Path(temp.name).unlink(missing_ok=True)

    def _fetch_artist_genres(self, artist_id):
        try:
            body = self._make_request(f"/artists/{artist_id}")
        except SpotifyAPIError as exc:
            if exc.status_code == 429 or exc.quota_exceeded:
                return GenreEvidence("blocked")
            return GenreEvidence("unavailable" if exc.status_code == 404 else "failed")
        if not isinstance(body, dict) or body.get("id", artist_id) != artist_id:
            return GenreEvidence("failed")
        if "genres" not in body:
            return GenreEvidence("missing")
        genres = body["genres"]
        if not _valid_genres(genres):
            return GenreEvidence("failed")
        return GenreEvidence("fresh" if genres else "empty", tuple(genres))

    def _lookup_genres(self, pending, run):
        """Workers take one ID at a time. Drain accepted work before persisting the cache."""
        cache = self._genre_cache()
        queue_ids = iter(pending)
        saved = 0

        def worker():
            nonlocal saved
            try:
                while True:
                    with run.lock:
                        if run.stopped.is_set():
                            return
                        artist = next(queue_ids, None)
                        if artist is None:
                            return
                        self._check_genre_block(run)
                        if run.stopped.is_set():
                            return
                        row = cache.get(artist)
                        if row and 0 <= time.time() - row["t"] < GENRE_CACHE_MAX_AGE_SECONDS:
                            self.genre_evidence[artist] = GenreEvidence(
                                "fresh" if row["g"] else "empty", tuple(row["g"]))
                            continue
                    evidence = self._fetch_artist_genres(artist)
                    with run.lock:
                        if evidence.state in ("fresh", "empty"):
                            cache[artist] = {"g": list(evidence.genres), "t": time.time()}
                            saved += 1
                            if saved % 250 == 0:
                                self._save_genre_cache()
                        elif evidence.state in ("missing", "unavailable"):
                            self._artist_absences[artist] = evidence
                        self.genre_evidence[artist] = evidence
            except (Exception, KeyboardInterrupt):
                run.stop("interrupted")
                raise

        self._genre_run = run
        try:
            self._get_auth_header()
            with ThreadPoolExecutor(max_workers=GENRE_FETCH_WORKERS) as pool:
                tasks = []
                try:
                    for _ in range(min(GENRE_FETCH_WORKERS, len(pending))):
                        if not run.stopped.is_set():
                            tasks.append(pool.submit(worker))
                    for future in as_completed(tasks):
                        future.result()
                finally:
                    if any(not task.done() for task in tasks):
                        run.stop("interrupted")
                        for task in tasks:
                            task.cancel()
        finally:
            self._genre_run = None
            self._remember_genre_block(run.blocked_until, run.reason)
            self._save_genre_cache()
            if run.blocked_until and self._genre_blocked_until > run.blocked_until:
                run.stop(self._genre_block_reason, self._genre_blocked_until)

    def get_artist_genres(self, artist_ids: List[str]) -> Dict[str, List[str]]:
        """Return usable labels only. Keep per-artist evidence for this exact classification."""
        cache = self._genre_cache(force=True)
        now = time.time()
        self.genre_evidence = {}
        pending = []
        expired = set()
        for artist in dict.fromkeys(a for a in artist_ids if a):
            row = cache.get(artist)
            if row and 0 <= now - row["t"] < GENRE_CACHE_MAX_AGE_SECONDS:
                self.genre_evidence[artist] = GenreEvidence("fresh" if row["g"] else "empty", tuple(row["g"]))
            elif artist in self._artist_absences:
                self.genre_evidence[artist] = self._artist_absences[artist]
            else:
                if row:
                    expired.add(artist)
                    del cache[artist]
                pending.append(artist)

        run = _GenreRun()
        if pending and self._genre_blocked_until > now:
            run.stop(self._genre_block_reason or "rate limit", self._genre_blocked_until)
            if expired:
                self._save_genre_cache()
        elif pending:
            self._lookup_genres(pending, run)

        for artist in pending:
            evidence = self.genre_evidence.get(artist, GenreEvidence("blocked"))
            if artist in expired and evidence.state in ("blocked", "failed"):
                evidence = GenreEvidence(evidence.state, expired=True)
            self.genre_evidence[artist] = evidence

        # A long scan or retry can cross the expiry boundary after the first cache read.
        finished = time.time()
        for artist, evidence in self.genre_evidence.items():
            row = cache.get(artist)
            if row and 0 <= finished - row["t"] < GENRE_CACHE_MAX_AGE_SECONDS:
                self.genre_evidence[artist] = GenreEvidence("fresh" if row["g"] else "empty", tuple(row["g"]))
            elif evidence.state in ("fresh", "empty"):
                expired.add(artist)
                self.genre_evidence[artist] = GenreEvidence("expired", expired=True)

        counts = Counter(e.state for e in self.genre_evidence.values())
        self.genre_coverage = {
            "states": dict(counts), "artists": len(self.genre_evidence), "expired": len(expired),
            "requests": run.requests, "in_flight_at_stop": run.in_flight_at_stop,
            "stop": run.reason, "blocked_until": run.blocked_until,
        }
        if self.genre_evidence:
            detail = ", ".join(f"{n} {state}" for state, n in sorted(counts.items()))
            print(f"Genre coverage · {detail} · {len(expired)} expired records ignored · "
                  f"{run.requests} artist requests")
        if run.reason:
            label = "QUOTA_EXCEEDED" if run.reason == "quota" else "temporary rate limit"
            delay = max(0, math.ceil(run.blocked_until - time.time()))
            print(f"Incomplete classification · {label} · {run.in_flight_at_stop} other requests "
                  f"in flight at stop · retry after {delay} seconds.")
        return {artist: list(e.genres) for artist, e in self.genre_evidence.items()
                if e.state in ("fresh", "empty")}

    def require_complete_classification(self):
        """Apply after printing read-only summaries and before any dependent Spotify work."""
        if self.genre_coverage.get("stop"):
            raise ValueError("Classification interrupted by a Spotify limit. Retry after the reported wait.")
        states = self.genre_coverage.get("states", {})
        if states.get("failed"):
            raise ValueError("Classification incomplete. An artist request failed or returned invalid data.")
        if states.get("expired"):
            raise ValueError("Classification incomplete. Genre evidence expired during the scan.")

    def classify_tracks(self, tracks: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], bool, List[str]]]:
        """Classify many tracks at once: [(track, is_classical, reasons)]"""
        # Look up the most useful artists first (in case Spotify caps lookups):
        # main artists of many songs, then main artists, then featured artists.
        main_counts: Dict[str, int] = {}
        other_counts: Dict[str, int] = {}
        for t in tracks:
            for position, artist in enumerate(t.get("artists") or []):
                if artist.get("id"):
                    counts = main_counts if position == 0 else other_counts
                    counts[artist["id"]] = counts.get(artist["id"], 0) + 1
        artist_ids = sorted(main_counts, key=main_counts.get, reverse=True)
        artist_ids += [a for a in sorted(other_counts, key=other_counts.get, reverse=True)
                       if a not in main_counts]
        genres = self.get_artist_genres(artist_ids)
        results = []
        partial = fallback = 0
        for track in tracks:
            classical, reasons = classify(track, genres)
            credits = self._artist_evidence(track)
            known = [c for c in credits if c["genres"]]
            if known and not classical:
                reasons.append("Available artist genres have no classical match. Text rules were not used.")
            if not known:
                fallback += 1
                reasons.append("No usable genres. Applied conservative text rules."
                               if classical else "No usable genres. No conservative text rule matched.")
            if not credits:
                partial += 1
                reasons.append("No credited artists available.")
            elif len(known) < len(credits):
                partial += 1
                reasons.append(f"Incomplete genre coverage: {len(known)} of {len(credits)} credits have labels.")
            results.append((track, classical, reasons))
        self.genre_coverage.update(fallback_tracks=fallback, incomplete_tracks=partial)
        if fallback or partial:
            print(f"Incomplete genre coverage for {partial} tracks · {fallback} using fallback rules.")
        return results

    def _artist_evidence(self, track):
        credits = []
        for artist in track.get("artists") or []:
            artist_id = artist.get("id")
            evidence = self.genre_evidence.get(artist_id, GenreEvidence("missing"))
            credits.append({"id": artist_id, "name": artist.get("name") or artist_id or "Unknown artist",
                            "state": evidence.state, "genres": list(evidence.genres),
                            "expired": evidence.expired})
        return credits

    def is_classical_music(self, track: Dict[str, Any]) -> bool:
        """Detect if a single track is classical music (see classifier.py)"""
        return self.classify_tracks([track])[0][1]

    def _explain_track(self, track: Dict[str, Any]) -> Dict[str, Any]:
        """Classification of one track with the genres and reasons behind it"""
        _, is_classical, reasons = self.classify_tracks([track])[0]
        credits = self._artist_evidence(track)
        return {
            "track_name": track.get("name"),
            "artist_name": ", ".join(a.get("name", "") for a in track.get("artists", [])),
            "album_name": (track.get("album") or {}).get("name", ""),
            "is_classical": is_classical,
            "reasons": reasons,
            "artist_genres": {c["name"]: c["genres"] for c in credits},
            "artist_evidence": credits,
        }

    @staticmethod
    def _release_year(track: Dict[str, Any]) -> Optional[int]:
        release_date = (track.get("album") or {}).get("release_date") or ""
        try:
            return int(release_date.split("-")[0])
        except ValueError:
            return None

    # ------------------------------------------------------------------
    # Organizing Liked Songs
    # ------------------------------------------------------------------
    def analyze_saved_tracks_by_year(self, exclude_classical: bool = True,
                                     saved_tracks: Optional[List[Dict[str, Any]]] = None
                                     ) -> Dict[int, List[Dict[str, Any]]]:
        """Group saved tracks by release year (optionally without classical)"""
        self._require_user_auth()

        print("📊 Analyzing your saved tracks by release year...")
        if saved_tracks is None:
            saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")

        if exclude_classical:
            print("🎼 Excluding classical music from year-based analysis...")
            classified = self.classify_tracks(saved_tracks)
        else:
            classified = [(t, False, []) for t in saved_tracks]

        tracks_by_year: Dict[int, List[Dict[str, Any]]] = {}
        classical_count = 0
        for track, is_classical, _ in classified:
            year = self._release_year(track)
            if year is None:
                continue
            if is_classical:
                classical_count += 1
                continue
            tracks_by_year.setdefault(year, []).append(track)

        if classical_count:
            print(f"🎼 Excluded {classical_count} classical tracks from year-based analysis")

        return tracks_by_year

    def upsert_playlist_with_tracks(self, name: str, tracks: List[Dict[str, Any]],
                                    description: str = "", public: bool = False, *,
                                    dry_run=False, backup=False) -> Dict[str, Any]:
        """Use identical selection and membership checks for preview and execution."""
        self._require_user_auth()
        self.validate_new_playlist(name, public)
        playlist = {"name": name, "public": public}
        already_present = None
        backup_path = None
        new_uris = []
        skipped = duplicates = 0
        try:
            candidates = list(self._source_tracks(tracks))
            by_uri = dict(candidates)
            skipped = len(tracks) - len(candidates)
            duplicates = len(candidates) - len(by_uri)
            new_uris = list(by_uri)
            target = None
            if new_uris:
                target, confirm = self._organizer_target(name, public)
            if target:
                playlist = target
                self.get_destination(target["id"], public=public, expected=target)
                entries = self._read_owned_entries(target, public=public)
                existing = {playlist_item_uri(entry) for entry in entries}
                new_uris = [uri for uri in by_uri if uri not in existing]
                already_present = len(by_uri) - len(new_uris)
                if backup and new_uris and not dry_run:
                    backup_path = write_backup(target, entries)
                    print(f"Backup saved to {backup_path}")
            else:
                already_present = 0
            if by_uri and (dry_run or not new_uris):
                confirm(target)
        except (Exception, KeyboardInterrupt) as exc:
            result = _write_result(0 if dry_run else len(new_uris))
            result["errors"].append(operation_error(exc))
        else:
            if dry_run or not new_uris:
                result = _write_result(0)
            elif target is None:
                creation = self.create_playlist(name, description, public, _check_absence=confirm)
                result = self._populate_new_playlist(creation, new_uris, check_selection=confirm)
                playlist = result["playlist"] or playlist
            else:
                result = self._batched_playlist_change(target["id"], new_uris, "POST", public=public,
                                                       expected=target, check_selection=confirm)

        preview_tracks = []
        if dry_run and not result["errors"]:
            preview_tracks = [by_uri[uri] for uri in new_uris]
        result.update(
            playlist=playlist, dry_run=dry_run, planned_uris=new_uris, preview_tracks=preview_tracks,
            backup_path=str(backup_path) if backup_path else None,
            already_present=already_present, skipped=skipped, duplicates=duplicates,
        )
        return result

    def _tracks_for_years(self, start_year, end_year, exclude_classical=True):
        if not 1 <= start_year <= end_year <= 9999:
            raise ValueError("Choose a valid year range with the start before or equal to the end.")
        selected = [track for track in self.get_all_user_saved_tracks()
                    if start_year <= (self._release_year(track) or 0) <= end_year]
        result = self.analyze_saved_tracks_by_year(exclude_classical, saved_tracks=selected)
        if exclude_classical:
            self.require_complete_classification()
        return result

    def create_decade_playlists(self, decade_start: int, decade_end: int = None, *,
                                dry_run=False, backup=False) -> List[Dict[str, Any]]:
        """Plan or update one playlist per year, stopping on incomplete writes."""
        self._require_user_auth()
        if decade_end is None:
            decade_end = decade_start + 9
        tracks_by_year = self._tracks_for_years(decade_start, decade_end)
        years = sorted(tracks_by_year)
        if not years:
            return []
        results = []
        for index, year in enumerate(years):
            try:
                result = self.upsert_playlist_with_tracks(
                    f"Liked Songs {year}", tracks_by_year[year], f"Your liked songs released in {year}",
                    dry_run=dry_run, backup=backup)
            except (Exception, KeyboardInterrupt) as exc:
                # An interruption outside the batch handler can leave no current-year report.
                completed = ", ".join(f"{r['year']} ({r['acknowledged']} acknowledged)"
                                      for r in results) or "none"
                remaining = ", ".join(map(str, years[index + 1:])) or "none"
                raise ValueError(f"Completed years: {completed}. Stopped at {year} without a report. "
                                 f"Years not started: {remaining}. {operation_error(exc)}") from None
            result["year"] = year
            results.append(result)
            if result["errors"]:
                result["remaining_years"] = years[index + 1:]
                break
        return results

    def create_year_range_playlist(self, start_year: int, end_year: int,
                                   playlist_name: str = None, exclude_classical: bool = True, *,
                                   dry_run=False, backup=False) -> Dict[str, Any]:
        """Create (or update) a single playlist for a range of years"""
        self._require_user_auth()

        if not playlist_name:
            years = str(start_year) if start_year == end_year else f"{start_year}-{end_year}"
            playlist_name = f"Liked Songs {years}"

        tracks_by_year = self._tracks_for_years(start_year, end_year, exclude_classical)

        all_tracks = []
        for year in range(start_year, end_year + 1):
            all_tracks.extend(tracks_by_year.get(year, []))

        description = f"Your liked songs released between {start_year} and {end_year}"
        if exclude_classical:
            description += " (classical music excluded)"

        result = self.upsert_playlist_with_tracks(playlist_name, all_tracks, description,
                                                  dry_run=dry_run, backup=backup)
        result["year_range"] = f"{start_year}-{end_year}"
        return result

    def create_classical_playlist(self, playlist_name: str = None, *,
                                  dry_run=False, backup=False) -> Dict[str, Any]:
        """Create (or update) a playlist with all classical saved tracks"""
        self._require_user_auth()

        playlist_name = playlist_name or "My Classical Collection"

        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")

        classical_tracks = [t for t, is_classical, _ in self.classify_tracks(saved_tracks) if is_classical]
        self.require_complete_classification()
        result = self.upsert_playlist_with_tracks(
            playlist_name, classical_tracks, "Your classical music collection",
            dry_run=dry_run, backup=backup)
        result["type"] = "classical"
        return result

    # ------------------------------------------------------------------
    # Debugging the classifier (all use classifier.classify's own reasons)
    # ------------------------------------------------------------------
    def debug_classical_detection(self, track_name: str, artist_name: str = None) -> Dict[str, Any]:
        """Explain how a track found by search is classified"""
        query = f"{track_name} {artist_name}" if artist_name else track_name
        tracks = self.search_tracks(query, limit=1)
        if not tracks:
            return {"error": "Track not found"}
        return self._explain_track(tracks[0])

    def debug_saved_track(self, track_name: str) -> Dict[str, Any]:
        """Explain how a track from your saved songs is classified"""
        self._require_user_auth()
        needle = track_name.lower()
        for track in self.get_all_user_saved_tracks():
            if needle in (track.get("name") or "").lower():
                return self._explain_track(track)
        return {"error": f"Track '{track_name}' not found in saved tracks"}

    def analyze_classical_playlist_debug(self) -> Dict[str, Any]:
        """Classify every saved track and list the classical ones with reasons"""
        self._require_user_auth()

        print("🎼 Analyzing your saved tracks for classical music...")
        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")

        classical, non_classical = [], []
        for track, is_classical, reasons in self.classify_tracks(saved_tracks):
            info = {
                "name": track.get("name", ""),
                "artist": ", ".join(a.get("name", "") for a in track.get("artists", [])),
                "album": (track.get("album") or {}).get("name", ""),
                "is_classical": is_classical,
                "reasons": reasons,
            }
            (classical if is_classical else non_classical).append(info)

        return {
            "classical": classical,
            "non_classical": non_classical,
            "total_classical": len(classical),
            "total_non_classical": len(non_classical),
        }

    def get_comprehensive_decade_breakdown(self) -> Dict[str, Any]:
        """Breakdown of saved tracks by decade, classical vs non-classical"""
        self._require_user_auth()

        print("📊 Creating comprehensive decade breakdown...")
        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")

        decades: Dict[int, Dict[str, int]] = {}
        classical_total = 0
        non_classical_total = 0
        for track, is_classical, _ in self.classify_tracks(saved_tracks):
            if is_classical:
                classical_total += 1
            else:
                non_classical_total += 1
            year = self._release_year(track)
            if year is None:
                continue
            counts = decades.setdefault((year // 10) * 10, {"classical": 0, "non_classical": 0})
            if is_classical:
                counts["classical"] += 1
            else:
                counts["non_classical"] += 1

        summary = {
            "total_tracks": len(saved_tracks),
            "classical_tracks": classical_total,
            "non_classical_tracks": non_classical_total,
            "undated_tracks": len(saved_tracks) - sum(sum(counts.values()) for counts in decades.values()),
            "decades": {},
            "decade_summary": {},
        }
        for decade in sorted(decades):
            counts = decades[decade]
            data = {
                "total": counts["classical"] + counts["non_classical"],
                "classical": counts["classical"],
                "non_classical": counts["non_classical"],
            }
            summary["decades"][decade] = data
            summary["decade_summary"][f"{decade}s"] = data

        return summary
