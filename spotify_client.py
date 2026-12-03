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
import queue
import secrets
import socket
import time
import webbrowser
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Any, Tuple
import requests
from requests import post, RequestException
from dotenv import load_dotenv
from urllib.parse import urlencode, parse_qs, urlparse
from http.server import HTTPServer, BaseHTTPRequestHandler

from classifier import classify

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


class SpotifyAPIError(Exception):
    """Raised when a Spotify Web API request fails"""

    def __init__(self, status_code: Optional[int], message: str, url: str,
                 retry_after: Optional[int] = None):
        self.status_code = status_code
        self.retry_after = retry_after
        self.message = message
        self.url = url
        path = url.replace(API_BASE, "")
        prefix = f"Spotify API error {status_code}" if status_code else "Spotify API error"
        super().__init__(f"{prefix} on {path}: {message}")


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    """Read an environment variable, ignoring surrounding whitespace"""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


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
            message = error or "No authorization code received"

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
        self._artist_genre_cache: Optional[Dict[str, Dict[str, Any]]] = None
        self._genre_blocked_until = 0.0
        self._own_playlists: Optional[Dict[str, Dict[str, Any]]] = None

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
            result = post(TOKEN_URL, headers=headers, data=data)
            result.raise_for_status()
            json_result = result.json()

            self.access_token = json_result["access_token"]
            self.token_expires_at = time.time() + json_result["expires_in"] - 60

            return self.access_token
        except RequestException as e:
            raise Exception(f"Failed to get access token: {e}")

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
            self._get_token()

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

        webbrowser.open(auth_url_with_params)

        try:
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
        """POST to the token endpoint; raise SpotifyAuthError with Spotify's message"""
        try:
            result = post(
                TOKEN_URL,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data=data,
            )
        except RequestException as e:
            raise SpotifyAuthError(f"Could not reach Spotify: {e}")

        if result.status_code != 200:
            try:
                body = result.json()
                detail = body.get("error_description") or body.get("error") or result.text
            except ValueError:
                body, detail = {}, result.text
            error = SpotifyAuthError(f"Spotify token request failed ({result.status_code}): {detail}")
            error.status_code = result.status_code
            error.error_code = body.get("error") if isinstance(body, dict) else None
            raise error

        return result.json()

    def _exchange_code_for_token(self, auth_code: str, code_verifier: str) -> str:
        """Exchange authorization code for access token"""
        json_result = self._request_user_token({
            "grant_type": "authorization_code",
            "code": auth_code,
            "redirect_uri": self.redirect_uri,
            "client_id": self.client_id,
            "code_verifier": code_verifier,
        })

        self.access_token = json_result["access_token"]
        self.refresh_token = json_result.get("refresh_token")
        self.token_expires_at = time.time() + json_result["expires_in"] - 60
        self._save_tokens()

        return self.access_token

    def _refresh_access_token(self) -> str:
        """Refresh access token; fall back to a new browser login if Spotify refuses"""
        try:
            json_result = self._request_user_token({
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
                "client_id": self.client_id,
            })
        except SpotifyAuthError as e:
            if getattr(e, "status_code", None) in (400, 401):
                # Revoked or invalid refresh token: forget it and log in again
                print("🔄 Saved Spotify login is no longer valid, logging in again...")
                self._clear_tokens()
                return self._authenticate_user()
            raise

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
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(tokens, f)
        os.chmod(TOKEN_PATH, 0o600)  # in case the file existed with looser permissions

    def _load_tokens(self):
        """Load tokens from file if available and issued for this app"""
        try:
            with open(TOKEN_PATH, "r") as f:
                tokens = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return

        if tokens.get("client_id") != self.client_id:
            return  # tokens belong to a different Spotify app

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
        """Get authorization header with current token"""
        token = self._get_token()
        return {"Authorization": f"Bearer {token}"}

    # ------------------------------------------------------------------
    # HTTP layer
    # ------------------------------------------------------------------
    def _invalidate_access_token(self):
        """Force the next request to refresh (or re-fetch) the access token"""
        self.token_expires_at = 0

    @staticmethod
    def _error_message(result) -> str:
        """Extract Spotify's error message from a failed response"""
        try:
            body = result.json()
        except ValueError:
            return result.text.strip() or result.reason
        error = body.get("error") if isinstance(body, dict) else None
        if isinstance(error, dict):
            return error.get("message") or str(error)
        if isinstance(body, dict):
            return body.get("error_description") or str(error or body)
        return str(body)

    def _make_request(self, url: str, params: Optional[Dict] = None, method: str = "GET",
                      data: Optional[Dict] = None) -> Dict[str, Any]:
        """Make an authenticated request to the Spotify API.

        Retries on rate limits (429, honouring Retry-After), server errors (5xx)
        and network errors; refreshes the token once on 401. Empty responses
        return {}. Failures raise SpotifyAPIError with Spotify's message.
        """
        if not url.startswith("http"):
            url = API_BASE + url
        method = method.upper()
        refreshed = False

        for attempt in range(MAX_RETRIES + 1):
            headers = self._get_auth_header()
            try:
                result = self.session.request(method, url, headers=headers,
                                              params=params, json=data, timeout=30)
            except RequestException as e:
                if attempt < MAX_RETRIES:
                    time.sleep(2 ** attempt)
                    continue
                raise SpotifyAPIError(None, f"Network error: {e}", url)

            status = result.status_code

            if status == 429 and attempt < MAX_RETRIES:
                try:
                    wait = int(result.headers.get("Retry-After", "1"))
                except ValueError:
                    wait = 1
                if wait > MAX_RETRY_AFTER_SECONDS:
                    raise SpotifyAPIError(
                        429, f"Rate limited by Spotify for {wait} seconds; try again later",
                        url, retry_after=wait)
                print(f"⏳ Rate limited by Spotify, waiting {wait}s...")
                time.sleep(wait + 1)
                continue

            if status == 401 and not refreshed:
                refreshed = True
                self._invalidate_access_token()
                continue

            if status >= 500 and attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue

            if not result.ok:
                raise SpotifyAPIError(status, self._error_message(result), url)

            if not result.content or not result.content.strip():
                return {}
            try:
                return result.json()
            except ValueError:
                return {}

        raise SpotifyAPIError(None, "Gave up after repeated retries", url)

    def _paginate(self, url: str, params: Optional[Dict] = None,
                  max_items: Optional[int] = None) -> List[Dict[str, Any]]:
        """Collect `items` from a paged endpoint by following `next` links"""
        items: List[Dict[str, Any]] = []
        next_url: Optional[str] = url
        next_params = params
        while next_url:
            page = self._make_request(next_url, next_params)
            items.extend(page.get("items") or [])
            if max_items is not None and len(items) >= max_items:
                return items[:max_items]
            next_url = page.get("next")
            next_params = None  # the `next` URL already carries the query
        return items

    def _require_user_auth(self):
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")

    @staticmethod
    def _playlist_entry_track(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Track inside a playlist entry (`item` since Feb 2026, `track` before)"""
        return entry.get("item") or entry.get("track")

    @staticmethod
    def track_uris(tracks: List[Dict[str, Any]]) -> Tuple[List[str], int]:
        """Spotify URIs for tracks, skipping local files and tracks without an ID.

        Returns (uris, skipped_count).
        """
        uris = []
        skipped = 0
        for track in tracks:
            if not track or track.get("is_local") or not track.get("id"):
                skipped += 1
                continue
            uris.append(f"spotify:track:{track['id']}")
        return uris, skipped

    # ------------------------------------------------------------------
    # Public data methods (work with both auth modes)
    # ------------------------------------------------------------------
    def _search(self, query: str, item_type: str, limit: int) -> List[Dict[str, Any]]:
        """Search, paging in steps of 10 (Spotify's maximum per request)"""
        results: List[Dict[str, Any]] = []
        seen_ids = set()
        offset = 0
        while len(results) < limit and offset <= SEARCH_MAX_OFFSET:
            page_size = SEARCH_PAGE_LIMIT if offset else min(SEARCH_PAGE_LIMIT, limit)
            response = self._make_request("/search", {
                "q": query, "type": item_type, "limit": page_size, "offset": offset,
            })
            page = response.get(f"{item_type}s", {})
            items = [item for item in page.get("items", []) if item]
            # Spotify's pages can overlap; skip results already returned
            for item in items:
                if item.get("id") not in seen_ids:
                    seen_ids.add(item.get("id"))
                    results.append(item)
            if len(items) < page_size or not page.get("next"):
                break
            offset += page_size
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
        return self._make_request("/me")

    def get_user_playlists(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Get the current user's playlists (all of them unless limit is given)"""
        self._require_user_auth()
        return self._paginate("/me/playlists", {"limit": PAGE_LIMIT}, max_items=limit)

    def get_playlist_tracks(self, playlist_id: str) -> List[Dict[str, Any]]:
        """Get all tracks of a playlist you own or collaborate on"""
        self._require_user_auth()
        entries = self._paginate(f"/playlists/{playlist_id}/items", {"limit": PAGE_LIMIT})
        return [t for t in (self._playlist_entry_track(e) for e in entries) if t]

    def get_user_saved_tracks(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get the current user's most recently saved tracks"""
        self._require_user_auth()
        items = self._paginate("/me/tracks", {"limit": min(limit, PAGE_LIMIT)}, max_items=limit)
        return [item["track"] for item in items if item.get("track")]

    def get_all_user_saved_tracks(self) -> List[Dict[str, Any]]:
        """Get all of the user's saved tracks (Liked Songs)"""
        self._require_user_auth()
        items = self._paginate("/me/tracks", {"limit": PAGE_LIMIT})
        return [item["track"] for item in items if item.get("track")]

    def get_user_top_tracks(self, limit: int = 20, time_range: str = "medium_term") -> List[Dict[str, Any]]:
        """Get current user's top tracks (time_range: short_term, medium_term, long_term)"""
        self._require_user_auth()
        return self._paginate("/me/top/tracks",
                              {"limit": min(limit, PAGE_LIMIT), "time_range": time_range},
                              max_items=limit)

    def get_user_recently_played(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get current user's recently played tracks (max 50)"""
        self._require_user_auth()
        result = self._make_request("/me/player/recently-played",
                                    {"limit": min(limit, PAGE_LIMIT)})
        return [item["track"] for item in result.get("items", []) if item.get("track")]

    def create_playlist(self, name: str, description: str = "", public: bool = False) -> Dict[str, Any]:
        """Create a new playlist for the current user (private by default)"""
        self._require_user_auth()
        return self._make_request("/me/playlists", method="POST", data={
            "name": name,
            "description": description,
            "public": public,
        })

    def _batched_playlist_change(self, playlist_id: str, track_uris: List[str],
                                 method: str, verb: str) -> Dict[str, Any]:
        """Add or remove playlist items in batches of 100, reporting failures"""
        self._require_user_auth()
        total = len(track_uris)
        if not total:
            return {"total": 0, "succeeded": 0, "failed": 0, "errors": []}

        total_batches = (total + PLAYLIST_BATCH_SIZE - 1) // PLAYLIST_BATCH_SIZE
        succeeded = 0
        errors = []
        print(f"📝 {verb} {total} tracks in {total_batches} batch(es)...")

        for batch_num, i in enumerate(range(0, total, PLAYLIST_BATCH_SIZE), 1):
            batch = track_uris[i:i + PLAYLIST_BATCH_SIZE]
            if method == "POST":
                data = {"uris": batch}
            else:
                data = {"items": [{"uri": uri} for uri in batch]}
            try:
                self._make_request(f"/playlists/{playlist_id}/items", method=method, data=data)
                succeeded += len(batch)
            except SpotifyAPIError as e:
                errors.append(f"Batch {batch_num}/{total_batches} ({len(batch)} tracks): {e}")
                print(f"   ❌ Batch {batch_num}/{total_batches} failed: {e}")

        return {"total": total, "succeeded": succeeded, "failed": total - succeeded, "errors": errors}

    def add_tracks_to_playlist(self, playlist_id: str, track_uris: List[str]) -> Dict[str, Any]:
        """Add tracks to a playlist. Returns total/succeeded/failed/errors."""
        return self._batched_playlist_change(playlist_id, track_uris, "POST", "Adding")

    def add_tracks_to_existing_playlist(self, playlist_id: str, track_uris: List[str]) -> Dict[str, Any]:
        """Add tracks to an existing playlist"""
        return self.add_tracks_to_playlist(playlist_id, track_uris)

    def remove_tracks_from_playlist(self, playlist_id: str, track_uris: List[str]) -> Dict[str, Any]:
        """Remove tracks from a playlist. Returns total/succeeded/failed/errors."""
        return self._batched_playlist_change(playlist_id, track_uris, "DELETE", "Removing")

    def _library_change(self, uris: List[str], method: str) -> Dict[str, Any]:
        """Save to / remove from the library in batches of 40 (Spotify's limit)"""
        self._require_user_auth()
        succeeded = 0
        errors = []
        for i in range(0, len(uris), LIBRARY_BATCH_SIZE):
            batch = uris[i:i + LIBRARY_BATCH_SIZE]
            try:
                self._make_request("/me/library", {"uris": ",".join(batch)}, method=method)
                succeeded += len(batch)
            except SpotifyAPIError as e:
                errors.append(str(e))
        return {"total": len(uris), "succeeded": succeeded,
                "failed": len(uris) - succeeded, "errors": errors}

    def save_tracks(self, track_ids: List[str]) -> Dict[str, Any]:
        """Save tracks to the user's library (Liked Songs)"""
        return self._library_change([f"spotify:track:{t}" for t in track_ids], "PUT")

    def remove_saved_tracks(self, track_ids: List[str]) -> Dict[str, Any]:
        """Remove tracks from the user's library (Liked Songs)"""
        return self._library_change([f"spotify:track:{t}" for t in track_ids], "DELETE")

    def save_track(self, track_id: str) -> Dict[str, Any]:
        """Save a track to user's library"""
        return self.save_tracks([track_id])

    def remove_saved_track(self, track_id: str) -> Dict[str, Any]:
        """Remove a track from user's library"""
        return self.remove_saved_tracks([track_id])

    def create_playlist_with_tracks(self, name: str, tracks: List[Dict[str, Any]],
                                    description: str = "", public: bool = False) -> Dict[str, Any]:
        """Create a playlist and fill it with tracks.

        Returns {"playlist", "track_count" (added), "skipped" (local/no ID),
        "failed", "errors"}.
        """
        self._require_user_auth()
        uris, skipped = self.track_uris(tracks)
        playlist = self.create_playlist(name, description, public)
        add_result = self.add_tracks_to_playlist(playlist["id"], uris)
        return {
            "playlist": playlist,
            "track_count": add_result["succeeded"],
            "skipped": skipped,
            "failed": add_result["failed"],
            "errors": add_result["errors"],
        }

    # ------------------------------------------------------------------
    # Artist genres (cached on disk) and classical classification
    # ------------------------------------------------------------------
    def _genre_cache(self) -> Dict[str, Dict[str, Any]]:
        """Artist ID -> {"g": genres, "t": fetched_at}, loaded once from disk"""
        if self._artist_genre_cache is None:
            self._artist_genre_cache = {}
            self._genre_blocked_until = 0.0
            try:
                with open(GENRE_CACHE_PATH, "r") as f:
                    data = json.load(f)
                if data.get("version") == 1:
                    self._artist_genre_cache = data.get("artists", {})
                    self._genre_blocked_until = data.get("blocked_until", 0.0)
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                pass
        return self._artist_genre_cache

    def _save_genre_cache(self):
        GENRE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = GENRE_CACHE_PATH.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump({"version": 1, "blocked_until": self._genre_blocked_until,
                       "artists": self._genre_cache()}, f)
        os.replace(tmp, GENRE_CACHE_PATH)

    def _fetch_artist_genres(self, artist_id: str) -> Tuple[str, List[str]]:
        try:
            return artist_id, self._make_request(f"/artists/{artist_id}").get("genres") or []
        except SpotifyAPIError as e:
            if e.status_code in (400, 404):  # unknown/removed artist
                return artist_id, []
            raise

    def _warn_missing_genres(self, missing_count: int):
        until = datetime.fromtimestamp(self._genre_blocked_until).strftime("%Y-%m-%d %H:%M")
        print(f"⚠️  Spotify is limiting artist lookups until {until}. {missing_count} artists "
              "have no genres yet, so their songs are classified by title rules only. "
              "Run again after that time to fill them in.")

    def get_artist_genres(self, artist_ids: List[str]) -> Dict[str, List[str]]:
        """Genres for each artist, fetched once per artist and cached on disk.

        artist_ids should be in priority order (most important first). If
        Spotify blocks artist lookups for a long time (a daily cap), the
        remaining artists are left out (unknown) instead of failing.
        """
        cache = self._genre_cache()
        now = time.time()
        unique_ids = list(dict.fromkeys(a for a in artist_ids if a))
        missing = [a for a in unique_ids
                   if a not in cache or now - cache[a].get("t", 0) > GENRE_CACHE_MAX_AGE_SECONDS]

        if missing and self._genre_blocked_until > now:
            self._warn_missing_genres(len(missing))
        elif missing:
            print(f"🎨 Looking up genres for {len(missing)} artists "
                  f"({len(unique_ids) - len(missing)} already cached)...")
            self._get_auth_header()  # make sure the token is fresh before going parallel
            pool = ThreadPoolExecutor(max_workers=GENRE_FETCH_WORKERS)
            done = 0
            try:
                futures = [pool.submit(self._fetch_artist_genres, a) for a in missing]
                for future in as_completed(futures):
                    if future.cancelled():
                        continue
                    error = future.exception()
                    if error is not None:
                        if (isinstance(error, SpotifyAPIError) and error.status_code == 429
                                and error.retry_after):
                            # Long block (daily cap): stop asking, keep what we have
                            self._genre_blocked_until = max(self._genre_blocked_until,
                                                            time.time() + error.retry_after)
                            for f in futures:
                                f.cancel()
                            continue
                        raise error
                    artist_id, genres = future.result()
                    cache[artist_id] = {"g": genres, "t": now}
                    done += 1
                    if done % 250 == 0:
                        print(f"   {done}/{len(missing)} artists...")
                        self._save_genre_cache()
            finally:
                pool.shutdown(wait=True, cancel_futures=True)
                self._save_genre_cache()

            still_missing = sum(1 for a in missing if a not in cache)
            if still_missing:
                self._warn_missing_genres(still_missing)

        return {a: cache[a]["g"] for a in unique_ids if a in cache}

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
        return [(t, *classify(t, genres)) for t in tracks]

    def is_classical_music(self, track: Dict[str, Any]) -> bool:
        """Detect if a single track is classical music (see classifier.py)"""
        return self.classify_tracks([track])[0][1]

    def _explain_track(self, track: Dict[str, Any]) -> Dict[str, Any]:
        """Classification of one track with the genres and reasons behind it"""
        _, is_classical, reasons = self.classify_tracks([track])[0]
        genres = self.get_artist_genres([a.get("id") for a in track.get("artists", [])])
        return {
            "track_name": track.get("name"),
            "artist_name": ", ".join(a.get("name", "") for a in track.get("artists", [])),
            "album_name": (track.get("album") or {}).get("name", ""),
            "is_classical": is_classical,
            "reasons": reasons,
            "artist_genres": {a.get("name", ""): genres.get(a.get("id"), [])
                              for a in track.get("artists", [])},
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

    def _own_playlists_by_name(self) -> Dict[str, Dict[str, Any]]:
        """Playlists you own, by name (fetched once per client)"""
        if self._own_playlists is None:
            me = self.get_current_user_profile()["id"]
            self._own_playlists = {}
            for playlist in self.get_user_playlists():
                if (playlist.get("owner") or {}).get("id") == me:
                    self._own_playlists.setdefault(playlist.get("name"), playlist)
        return self._own_playlists

    def upsert_playlist_with_tracks(self, name: str, tracks: List[Dict[str, Any]],
                                    description: str = "", public: bool = False) -> Dict[str, Any]:
        """Create the playlist, or if you already own one with this name, add
        only the tracks it doesn't have yet. Running it twice adds nothing.

        Returns {"playlist", "created", "track_count" (added), "already_present",
        "skipped" (local/no ID), "failed", "errors"}.
        """
        self._require_user_auth()
        uris, skipped = self.track_uris(tracks)
        uris = list(dict.fromkeys(uris))  # no duplicates within the playlist

        playlists = self._own_playlists_by_name()
        playlist = playlists.get(name)
        created = playlist is None
        if created:
            playlist = self.create_playlist(name, description, public)
            playlists[name] = playlist
            existing = set()
        else:
            existing = {f"spotify:track:{t['id']}"
                        for t in self.get_playlist_tracks(playlist["id"]) if t.get("id")}

        new_uris = [uri for uri in uris if uri not in existing]
        add_result = self.add_tracks_to_playlist(playlist["id"], new_uris)
        return {
            "playlist": playlist,
            "created": created,
            "track_count": add_result["succeeded"],
            "already_present": len(uris) - len(new_uris),
            "skipped": skipped,
            "failed": add_result["failed"],
            "errors": add_result["errors"],
        }

    def _report_playlist(self, label: str, result: Dict[str, Any]):
        """Print an honest one-line summary of a created/updated playlist"""
        action = "Created" if result["created"] else "Updated"
        line = f"{action} playlist '{label}': {result['track_count']} added"
        if result["already_present"]:
            line += f", {result['already_present']} already there"
        problems = []
        if result["failed"]:
            problems.append(f"{result['failed']} failed to add")
        if result["skipped"]:
            problems.append(f"{result['skipped']} local/unavailable skipped")
        if problems:
            print(f"⚠️  {line} ({', '.join(problems)})")
        else:
            print(f"✅ {line}")

    def create_decade_playlists(self, decade_start: int, decade_end: int = None) -> List[Dict[str, Any]]:
        """Create (or update) one playlist per year of a decade from saved tracks"""
        self._require_user_auth()

        if decade_end is None:
            decade_end = decade_start + 9

        print(f"🎵 Creating playlists for {decade_start}s ({decade_start}-{decade_end})...")
        tracks_by_year = self.analyze_saved_tracks_by_year()

        results = []
        for year in range(decade_start, decade_end + 1):
            tracks = tracks_by_year.get(year)
            if not tracks:
                continue

            playlist_name = f"Liked Songs {year}"
            try:
                result = self.upsert_playlist_with_tracks(
                    playlist_name, tracks, f"Your liked songs released in {year}")
            except SpotifyAPIError as e:
                print(f"❌ Failed to create playlist for {year}: {e}")
                continue

            result["year"] = year
            results.append(result)
            self._report_playlist(playlist_name, result)

        return results

    def create_year_range_playlist(self, start_year: int, end_year: int,
                                   playlist_name: str = None, exclude_classical: bool = True) -> Dict[str, Any]:
        """Create (or update) a single playlist for a range of years"""
        self._require_user_auth()

        if not playlist_name:
            years = str(start_year) if start_year == end_year else f"{start_year}-{end_year}"
            playlist_name = f"Liked Songs {years}"

        print(f"🎵 Creating playlist for {start_year}-{end_year}...")
        tracks_by_year = self.analyze_saved_tracks_by_year(exclude_classical=exclude_classical)

        all_tracks = []
        for year in range(start_year, end_year + 1):
            all_tracks.extend(tracks_by_year.get(year, []))

        if not all_tracks:
            raise ValueError(f"No saved tracks found for years {start_year}-{end_year}")

        description = f"Your liked songs released between {start_year} and {end_year}"
        if exclude_classical:
            description += " (classical music excluded)"

        result = self.upsert_playlist_with_tracks(playlist_name, all_tracks, description)
        result["year_range"] = f"{start_year}-{end_year}"
        self._report_playlist(playlist_name, result)
        return result

    def create_classical_playlist(self, playlist_name: str = None) -> Dict[str, Any]:
        """Create (or update) a playlist with all classical saved tracks"""
        self._require_user_auth()

        playlist_name = playlist_name or "My Classical Collection"
        print("🎼 Creating classical music playlist...")

        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")

        classical_tracks = [t for t, is_classical, _ in self.classify_tracks(saved_tracks) if is_classical]
        if not classical_tracks:
            raise ValueError("No classical music found in your saved tracks")

        result = self.upsert_playlist_with_tracks(
            playlist_name, classical_tracks, "Your classical music collection")
        result["type"] = "classical"
        self._report_playlist(playlist_name, result)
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
            year = self._release_year(track)
            if year is None:
                continue
            counts = decades.setdefault((year // 10) * 10, {"classical": 0, "non_classical": 0})
            if is_classical:
                counts["classical"] += 1
                classical_total += 1
            else:
                counts["non_classical"] += 1
                non_classical_total += 1

        summary = {
            "total_tracks": len(saved_tracks),
            "classical_tracks": classical_total,
            "non_classical_tracks": non_classical_total,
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
