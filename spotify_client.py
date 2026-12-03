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
from pathlib import Path
from typing import Optional, Dict, List, Any, Tuple
from requests import post, get, RequestException
from dotenv import load_dotenv
from urllib.parse import urlencode, parse_qs, urlparse
from http.server import HTTPServer, BaseHTTPRequestHandler

load_dotenv()

TOKEN_URL = "https://accounts.spotify.com/api/token"
AUTHORIZE_URL = "https://accounts.spotify.com/authorize"

# Spotify only accepts loopback IP literals for plain-http redirect URIs
# ("localhost" is rejected since 2025). This must match the dashboard exactly.
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8888/callback"

TOKEN_PATH = Path.home() / ".config" / "spotify-cleanup" / "tokens.json"

LOGIN_TIMEOUT_SECONDS = 300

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

    def _make_request(self, url: str, params: Optional[Dict] = None, method: str = "GET", data: Optional[Dict] = None) -> Dict[str, Any]:
        """Make authenticated request to Spotify API"""
        headers = self._get_auth_header()
        
        try:
            if method.upper() == "GET":
                result = get(url, headers=headers, params=params)
            elif method.upper() == "POST":
                result = post(url, headers=headers, params=params, json=data)
            elif method.upper() == "PUT":
                from requests import put
                result = put(url, headers=headers, params=params, json=data)
            elif method.upper() == "DELETE":
                from requests import delete
                result = delete(url, headers=headers, params=params)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            result.raise_for_status()
            return json.loads(result.content)
        except RequestException as e:
            raise Exception(f"API request failed: {e}")
    
    # Public data methods (work with both auth modes)
    def search_artist(self, artist_name: str, limit: int = 1) -> Optional[Dict[str, Any]]:
        """Search for an artist by name"""
        url = "https://api.spotify.com/v1/search"
        params = {
            "q": artist_name,
            "type": "artist",
            "limit": limit
        }
        
        result = self._make_request(url, params)
        artists = result["artists"]["items"]
        
        if not artists:
            return None
        
        return artists[0]
    
    def get_artist_top_tracks(self, artist_id: str, country: str = "US") -> List[Dict[str, Any]]:
        """Get top tracks for an artist"""
        url = f"https://api.spotify.com/v1/artists/{artist_id}/top-tracks"
        params = {"country": country}
        
        result = self._make_request(url, params)
        return result["tracks"]
    
    def get_artist_albums(self, artist_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Get albums for an artist"""
        url = f"https://api.spotify.com/v1/artists/{artist_id}/albums"
        params = {
            "limit": limit,
            "include_groups": "album,single"
        }
        
        result = self._make_request(url, params)
        return result["items"]
    
    def get_playlist(self, playlist_id: str) -> Dict[str, Any]:
        """Get playlist details and tracks"""
        url = f"https://api.spotify.com/v1/playlists/{playlist_id}"
        return self._make_request(url)
    
    def search_tracks(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Search for tracks"""
        url = "https://api.spotify.com/v1/search"
        params = {
            "q": query,
            "type": "track",
            "limit": limit
        }
        
        result = self._make_request(url, params)
        return result["tracks"]["items"]
    
    def get_track_audio_features(self, track_id: str) -> Dict[str, Any]:
        """Get audio features for a track"""
        url = f"https://api.spotify.com/v1/audio-features/{track_id}"
        return self._make_request(url)
    
    def get_recommendations(self, seed_artists: List[str] = None, 
                          seed_tracks: List[str] = None,
                          seed_genres: List[str] = None,
                          limit: int = 20) -> List[Dict[str, Any]]:
        """Get track recommendations based on seeds"""
        url = "https://api.spotify.com/v1/recommendations"
        params = {"limit": limit}
        
        if seed_artists:
            params["seed_artists"] = ",".join(seed_artists[:5])
        if seed_tracks:
            params["seed_tracks"] = ",".join(seed_tracks[:5])
        if seed_genres:
            params["seed_genres"] = ",".join(seed_genres[:5])
        
        result = self._make_request(url, params)
        return result["tracks"]
    
    # Personal data methods (require user authentication)
    def get_current_user_profile(self) -> Dict[str, Any]:
        """Get current user's profile"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me"
        return self._make_request(url)
    
    def get_user_playlists(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get current user's playlists"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me/playlists"
        params = {"limit": limit}
        
        result = self._make_request(url, params)
        return result["items"]
    
    def get_user_saved_tracks(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get current user's saved tracks"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me/tracks"
        params = {"limit": limit}
        
        result = self._make_request(url, params)
        return [item["track"] for item in result["items"]]
    
    def get_user_top_tracks(self, limit: int = 20, time_range: str = "medium_term") -> List[Dict[str, Any]]:
        """Get current user's top tracks"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me/top/tracks"
        params = {
            "limit": limit,
            "time_range": time_range  # short_term, medium_term, long_term
        }
        
        result = self._make_request(url, params)
        return result["items"]
    
    def get_user_recently_played(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get current user's recently played tracks"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me/player/recently-played"
        params = {"limit": limit}
        
        result = self._make_request(url, params)
        return [item["track"] for item in result["items"]]
    
    def create_playlist(self, name: str, description: str = "", public: bool = True) -> Dict[str, Any]:
        """Create a new playlist for the current user"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        # First get user ID
        user_profile = self.get_current_user_profile()
        user_id = user_profile["id"]
        
        url = f"https://api.spotify.com/v1/users/{user_id}/playlists"
        data = {
            "name": name,
            "description": description,
            "public": public
        }
        
        return self._make_request(url, method="POST", data=data)
    
    def add_tracks_to_playlist(self, playlist_id: str, track_uris: List[str]) -> Dict[str, Any]:
        """Add tracks to a playlist with automatic batching"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        if not track_uris:
            return {"message": "No tracks to add"}
        
        # Spotify API limit: 100 tracks per request
        batch_size = 100
        total_tracks = len(track_uris)
        successful_adds = 0
        
        print(f"📝 Adding {total_tracks} tracks to playlist in batches of {batch_size}...")
        
        for i in range(0, total_tracks, batch_size):
            batch = track_uris[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (total_tracks + batch_size - 1) // batch_size
            
            print(f"   📦 Batch {batch_num}/{total_batches}: Adding {len(batch)} tracks...")
            
            try:
                url = f"https://api.spotify.com/v1/playlists/{playlist_id}/tracks"
                data = {"uris": batch}
                
                result = self._make_request(url, method="POST", data=data)
                successful_adds += len(batch)
                
                # Add a small delay between batches to avoid rate limiting
                if i + batch_size < total_tracks:
                    import time
                    time.sleep(0.5)
                    
            except Exception as e:
                print(f"   ❌ Error adding batch {batch_num}: {e}")
                # Continue with next batch instead of failing completely
                continue
        
        print(f"✅ Successfully added {successful_adds}/{total_tracks} tracks to playlist")
        
        return {
            "message": f"Added {successful_adds}/{total_tracks} tracks",
            "successful_adds": successful_adds,
            "total_tracks": total_tracks
        }
    
    def add_tracks_to_existing_playlist(self, playlist_id: str, track_uris: List[str]) -> Dict[str, Any]:
        """Add tracks to an existing playlist with automatic batching"""
        return self.add_tracks_to_playlist(playlist_id, track_uris)
    
    def remove_tracks_from_playlist(self, playlist_id: str, track_uris: List[str]) -> Dict[str, Any]:
        """Remove tracks from a playlist with automatic batching"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        if not track_uris:
            return {"message": "No tracks to remove"}
        
        # Spotify API limit: 100 tracks per request
        batch_size = 100
        total_tracks = len(track_uris)
        successful_removals = 0
        
        print(f"🗑️ Removing {total_tracks} tracks from playlist in batches of {batch_size}...")
        
        for i in range(0, total_tracks, batch_size):
            batch = track_uris[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (total_tracks + batch_size - 1) // batch_size
            
            print(f"   📦 Batch {batch_num}/{total_batches}: Removing {len(batch)} tracks...")
            
            try:
                url = f"https://api.spotify.com/v1/playlists/{playlist_id}/tracks"
                data = {"tracks": [{"uri": uri} for uri in batch]}
                
                result = self._make_request(url, method="DELETE", data=data)
                successful_removals += len(batch)
                
                # Add a small delay between batches to avoid rate limiting
                if i + batch_size < total_tracks:
                    import time
                    time.sleep(0.5)
                    
            except Exception as e:
                print(f"   ❌ Error removing batch {batch_num}: {e}")
                # Continue with next batch instead of failing completely
                continue
        
        print(f"✅ Successfully removed {successful_removals}/{total_tracks} tracks from playlist")
        
        return {
            "message": f"Removed {successful_removals}/{total_tracks} tracks",
            "successful_removals": successful_removals,
            "total_tracks": total_tracks
        }
    
    def save_track(self, track_id: str) -> Dict[str, Any]:
        """Save a track to user's library"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me/tracks"
        data = {"ids": [track_id]}
        
        return self._make_request(url, method="PUT", data=data)
    
    def remove_saved_track(self, track_id: str) -> Dict[str, Any]:
        """Remove a track from user's library"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        url = "https://api.spotify.com/v1/me/tracks"
        data = {"ids": [track_id]}
        
        return self._make_request(url, method="DELETE", data=data) 
    
    def get_track_details(self, track_id: str) -> Dict[str, Any]:
        """Get detailed track information including release date"""
        url = f"https://api.spotify.com/v1/tracks/{track_id}"
        return self._make_request(url)
    
    def get_multiple_tracks_details(self, track_ids: List[str]) -> List[Dict[str, Any]]:
        """Get detailed information for multiple tracks"""
        url = "https://api.spotify.com/v1/tracks"
        params = {"ids": ",".join(track_ids)}
        result = self._make_request(url, params)
        return result["tracks"]
    
    def get_all_user_saved_tracks(self) -> List[Dict[str, Any]]:
        """Get all user's saved tracks (handles pagination)"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        all_tracks = []
        limit = 50
        offset = 0
        
        while True:
            url = "https://api.spotify.com/v1/me/tracks"
            params = {"limit": limit, "offset": offset}
            
            result = self._make_request(url, params)
            tracks = [item["track"] for item in result["items"]]
            
            if not tracks:
                break
                
            all_tracks.extend(tracks)
            offset += limit
            
            # If we got fewer tracks than requested, we've reached the end
            if len(result["items"]) < limit:
                break
        
        return all_tracks
    
    def create_playlist_by_year_range(self, name: str, track_uris: List[str], 
                                     description: str = "", public: bool = False) -> Dict[str, Any]:
        """Create a playlist with tracks filtered by year range"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        # First get user ID
        user_profile = self.get_current_user_profile()
        user_id = user_profile["id"]
        
        url = f"https://api.spotify.com/v1/users/{user_id}/playlists"
        data = {
            "name": name,
            "description": description,
            "public": public
        }
        
        playlist = self._make_request(url, method="POST", data=data)
        
        # Add tracks to the playlist
        if track_uris:
            add_result = self.add_tracks_to_playlist(playlist["id"], track_uris)
            # Update playlist info with track count
            playlist["tracks_added"] = add_result
        
        return playlist
    
    def is_classical_music(self, track: Dict[str, Any]) -> bool:
        """Detect if a track is classical music based on various indicators"""
        # Check album genres first (most reliable)
        album = track.get("album", {})
        if album:
            # Get album details to check genres
            try:
                album_id = album.get("id")
                if album_id:
                    album_details = self._make_request(f"https://api.spotify.com/v1/albums/{album_id}")
                    genres = album_details.get("genres", [])
                    
                    # Check for classical music genres
                    classical_indicators = [
                        "classical", "orchestral", "symphony", "concerto", "sonata",
                        "opera", "chamber music", "baroque", "romantic", "medieval",
                        "renaissance", "contemporary classical", "neoclassical"
                    ]
                    
                    for genre in genres:
                        if any(indicator in genre.lower() for indicator in classical_indicators):
                            return True
            except Exception as e:
                # If genre check fails, continue with other checks
                pass
        
        # Check track name for classical indicators (more specific)
        track_name_lower = track.get("name", "").lower()
        
        # More specific classical title indicators that are less likely to appear in other genres
        classical_title_indicators = [
            "symphony no.", "concerto no.", "sonata no.", "opus no.", "movement",
            "adagio", "allegro", "andante", "presto", "largo", "vivace",
            "etude", "prelude", "fugue", "suite", "variation", "rondo",
            "minuet", "scherzo", "intermezzo", "capriccio", "impromptu",
            "nocturne", "ballade", "polonaise", "mazurka", "waltz"
        ]
        
        # Check for classical patterns in track name
        for indicator in classical_title_indicators:
            if indicator in track_name_lower:
                # Additional check for "rondo" - only if it's clearly classical context
                if indicator == "rondo":
                    # Check if it's likely classical rondo (e.g., "Rondo alla Turca", "Rondo in C")
                    classical_rondo_patterns = [
                        "rondo alla", "rondo in ", "rondo no.", "rondo op.", "rondo bwv"
                    ]
                    if not any(pattern in track_name_lower for pattern in classical_rondo_patterns):
                        continue  # Skip non-classical rondo
                return True
        
        # Check for "No." followed by a number (classical format like "No. 24")
        import re
        no_pattern = r'no\.\s*\d+'
        if re.search(no_pattern, track_name_lower):
            return True
        
        # Check for "opus" but only if it's followed by a number (classical format)
        if "opus" in track_name_lower or "op." in track_name_lower:
            # Look for "opus" or "op." followed by a number (e.g., "Opus 27", "Op. 21")
            opus_pattern = r'(?:opus|op\.)\s+(?:no\.?\s*)?\d+'
            if re.search(opus_pattern, track_name_lower):
                return True
            # If just "opus" without number, it's likely not classical
            return False
        
        # Check for "MS." or "BWV" (Bach catalog numbers)
        if "ms." in track_name_lower or "bwv" in track_name_lower:
            return True
        
        # Check for specific classical terms
        classical_terms = [
            "caprice", "caprices", "concertino", "serenade", "aria", "overture",
            "intermezzo", "impromptu", "etude", "prelude", "fugue", "suite"
        ]
        
        for term in classical_terms:
            if term in track_name_lower:
                # Additional check for "aria" - only if it's clearly classical context
                if term == "aria":
                    # Check if it's likely classical aria (e.g., "Aria from La Traviata")
                    classical_aria_patterns = [
                        "aria from", "aria in", "aria no.", "aria op.", "aria bwv"
                    ]
                    if not any(pattern in track_name_lower for pattern in classical_aria_patterns):
                        continue  # Skip non-classical aria (like "Ariana")
                return True
        
        # Check artist name for classical indicators (very specific)
        artists = track.get("artists", [])
        for artist in artists:
            artist_name = artist.get("name", "").lower()
            
            # Very specific classical artist indicators
            classical_artist_indicators = [
                "symphony orchestra", "philharmonic orchestra", "chamber orchestra",
                "string quartet", "piano trio", "wind quintet", "brass ensemble",
                "classical academy", "conservatory", "opera house"
            ]
            
            # Check for specific classical ensemble names
            if any(indicator in artist_name for indicator in classical_artist_indicators):
                return True
            
            # Handle "orchestra" more carefully - exclude rock bands
            if "orchestra" in artist_name:
                # Exclude known rock bands and non-classical orchestras
                non_classical_orchestras = [
                    "electric light orchestra", "electric orchestra", "rock orchestra",
                    "jazz orchestra", "big band", "swing orchestra"
                ]
                if not any(non_classical in artist_name for non_classical in non_classical_orchestras):
                    # Check if it's a classical orchestra by looking for classical indicators
                    classical_orchestra_indicators = [
                        "symphony", "philharmonic", "chamber", "classical", "opera"
                    ]
                    if any(indicator in artist_name for indicator in classical_orchestra_indicators):
                        return True
            
            # Handle "choir" more carefully - exclude gospel, pop choirs
            if "choir" in artist_name:
                # Exclude non-classical choirs
                non_classical_choirs = [
                    "gospel choir", "house gospel choir", "pop choir", "rock choir",
                    "jazz choir", "soul choir", "r&b choir", "hip hop choir"
                ]
                if not any(non_classical in artist_name for non_classical in non_classical_choirs):
                    # Check if it's a classical choir
                    classical_choir_indicators = [
                        "symphony choir", "philharmonic choir", "orchestra choir",
                        "classical choir", "opera choir", "chamber choir"
                    ]
                    if any(indicator in artist_name for indicator in classical_choir_indicators):
                        return True
        
        # Check album name for classical indicators (more specific)
        album_name = album.get("name", "").lower()
        
        # Check for classical patterns in album name
        for indicator in classical_title_indicators:
            if indicator in album_name:
                # Additional check for "rondo" in album name
                if indicator == "rondo":
                    classical_rondo_patterns = [
                        "rondo alla", "rondo in ", "rondo no.", "rondo op.", "rondo bwv"
                    ]
                    if not any(pattern in album_name for pattern in classical_rondo_patterns):
                        continue
                return True
        
        # Check for "opus" in album name but only with numbers
        if "opus" in album_name or "op." in album_name:
            import re
            opus_pattern = r'(?:opus|op\.)\s+(?:no\.?\s*)?\d+'
            if re.search(opus_pattern, album_name):
                return True
            return False
        
        return False
    
    def analyze_saved_tracks_by_year(self, exclude_classical: bool = True) -> Dict[int, List[Dict[str, Any]]]:
        """Analyze saved tracks and group them by release year"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        print("📊 Analyzing your saved tracks by release year...")
        if exclude_classical:
            print("🎼 Excluding classical music from year-based analysis...")
        
        # Get all saved tracks
        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")
        
        # Group tracks by release year
        tracks_by_year = {}
        classical_tracks = []
        
        for track in saved_tracks:
            # Extract release date from album
            album = track.get("album", {})
            release_date = album.get("release_date", "")
            
            if release_date:
                # Parse the release date (format: YYYY-MM-DD or YYYY)
                try:
                    year = int(release_date.split("-")[0])
                    
                    # Check if it's classical music
                    if exclude_classical and self.is_classical_music(track):
                        classical_tracks.append(track)
                        continue
                    
                    if year not in tracks_by_year:
                        tracks_by_year[year] = []
                    tracks_by_year[year].append(track)
                except (ValueError, IndexError):
                    # Skip tracks with invalid release dates
                    continue
        
        if exclude_classical and classical_tracks:
            print(f"🎼 Excluded {len(classical_tracks)} classical tracks from year-based analysis")
        
        return tracks_by_year
    
    def create_decade_playlists(self, decade_start: int, decade_end: int = None) -> List[Dict[str, Any]]:
        """Create playlists for a specific decade from saved tracks"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        if decade_end is None:
            decade_end = decade_start + 9
        
        print(f"🎵 Creating playlists for {decade_start}s ({decade_start}-{decade_end})...")
        
        # Analyze saved tracks by year
        tracks_by_year = self.analyze_saved_tracks_by_year()
        
        created_playlists = []
        
        # Create playlists for each year in the decade
        for year in range(decade_start, decade_end + 1):
            if year in tracks_by_year:
                tracks = tracks_by_year[year]
                track_uris = [f"spotify:track:{track['id']}" for track in tracks]
                
                if track_uris:
                    playlist_name = f"Liked Songs {year}"
                    description = f"Your liked songs released in {year} ({len(tracks)} tracks)"
                    
                    try:
                        playlist = self.create_playlist_by_year_range(
                            name=playlist_name,
                            track_uris=track_uris,
                            description=description,
                            public=False
                        )
                        
                        created_playlists.append({
                            "year": year,
                            "playlist": playlist,
                            "track_count": len(tracks)
                        })
                        
                        print(f"✅ Created playlist '{playlist_name}' with {len(tracks)} tracks")
                        
                    except Exception as e:
                        print(f"❌ Failed to create playlist for {year}: {e}")
        
        return created_playlists
    
    def create_year_range_playlist(self, start_year: int, end_year: int, 
                                  playlist_name: str = None, exclude_classical: bool = True) -> Dict[str, Any]:
        """Create a single playlist for a range of years"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        if playlist_name is None:
            playlist_name = f"Liked Songs {start_year}-{end_year}"
        
        print(f"🎵 Creating playlist for {start_year}-{end_year}...")
        if exclude_classical:
            print("🎼 Excluding classical music from playlist...")
        
        # Analyze saved tracks by year
        tracks_by_year = self.analyze_saved_tracks_by_year(exclude_classical=exclude_classical)
        
        # Collect tracks from the year range
        all_tracks = []
        for year in range(start_year, end_year + 1):
            if year in tracks_by_year:
                all_tracks.extend(tracks_by_year[year])
        
        if not all_tracks:
            raise ValueError(f"No saved tracks found for years {start_year}-{end_year}")
        
        track_uris = [f"spotify:track:{track['id']}" for track in all_tracks]
        description = f"Your liked songs released between {start_year} and {end_year} ({len(all_tracks)} tracks)"
        if exclude_classical:
            description += " (classical music excluded)"
        
        playlist = self.create_playlist_by_year_range(
            name=playlist_name,
            track_uris=track_uris,
            description=description,
            public=False
        )
        
        print(f"✅ Created playlist '{playlist_name}' with {len(all_tracks)} tracks")
        
        return {
            "playlist": playlist,
            "track_count": len(all_tracks),
            "year_range": f"{start_year}-{end_year}"
        } 
    
    def create_classical_playlist(self, playlist_name: str = "My Classical Collection") -> Dict[str, Any]:
        """Create a separate playlist for classical music"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        print("🎼 Creating classical music playlist...")
        
        # Get all saved tracks
        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")
        
        # Filter for classical music
        classical_tracks = []
        for track in saved_tracks:
            if self.is_classical_music(track):
                classical_tracks.append(track)
        
        if not classical_tracks:
            raise ValueError("No classical music found in your saved tracks")
        
        track_uris = [f"spotify:track:{track['id']}" for track in classical_tracks]
        description = f"Your classical music collection ({len(classical_tracks)} tracks)"
        
        playlist = self.create_playlist_by_year_range(
            name=playlist_name,
            track_uris=track_uris,
            description=description,
            public=False
        )
        
        print(f"✅ Created classical playlist '{playlist_name}' with {len(classical_tracks)} tracks")
        
        return {
            "playlist": playlist,
            "track_count": len(classical_tracks),
            "type": "classical"
        } 
    
    def debug_classical_detection(self, track_name: str, artist_name: str = None) -> Dict[str, Any]:
        """Debug why a track is being classified as classical music"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        # Search for the track
        search_query = track_name
        if artist_name:
            search_query += f" {artist_name}"
        
        tracks = self.search_tracks(search_query, limit=5)
        
        if not tracks:
            return {"error": "Track not found"}
        
        # Use the first result
        track = tracks[0]
        
        debug_info = {
            "track_name": track.get("name"),
            "artist_name": ", ".join([a.get("name", "") for a in track.get("artists", [])]),
            "album_name": track.get("album", {}).get("name", ""),
            "is_classical": self.is_classical_music(track),
            "reasons": [],
            "genre_check": "Not checked"
        }
        
        # Check each indicator
        track_name_lower = track.get("name", "").lower()
        album_name_lower = track.get("album", {}).get("name", "").lower()
        artists = track.get("artists", [])
        
        # Check track name indicators
        classical_title_indicators = [
            "symphony", "concerto", "sonata", "opus", "no.", "movement",
            "adagio", "allegro", "andante", "presto", "largo", "vivace",
            "etude", "prelude", "fugue", "suite", "variation", "rondo",
            "minuet", "scherzo", "intermezzo", "capriccio", "impromptu",
            "nocturne", "ballade", "polonaise", "mazurka", "waltz"
        ]
        
        for indicator in classical_title_indicators:
            if indicator in track_name_lower:
                debug_info["reasons"].append(f"Track name contains '{indicator}'")
        
        # Check album name indicators
        for indicator in classical_title_indicators:
            if indicator in album_name_lower:
                debug_info["reasons"].append(f"Album name contains '{indicator}'")
        
        # Check artist name indicators
        classical_artist_indicators = [
            "orchestra", "symphony", "philharmonic", "ensemble", "quartet",
            "trio", "duo", "academy", "conservatory"
        ]
        
        for artist in artists:
            artist_name_lower = artist.get("name", "").lower()
            for indicator in classical_artist_indicators:
                if indicator in artist_name_lower:
                    debug_info["reasons"].append(f"Artist name contains '{indicator}'")
        
        # Check album genres
        try:
            album_id = track.get("album", {}).get("id")
            if album_id:
                album_details = self._make_request(f"https://api.spotify.com/v1/albums/{album_id}")
                genres = album_details.get("genres", [])
                debug_info["album_genres"] = genres
                debug_info["genre_check"] = "Checked"
                
                # Check for classical music genres
                classical_indicators = [
                    "classical", "orchestral", "symphony", "concerto", "sonata",
                    "opera", "chamber music", "baroque", "romantic", "medieval",
                    "renaissance", "contemporary classical", "neoclassical"
                ]
                
                for genre in genres:
                    for indicator in classical_indicators:
                        if indicator in genre.lower():
                            debug_info["reasons"].append(f"Album genre contains '{indicator}': {genre}")
        except Exception as e:
            debug_info["genre_error"] = str(e)
        
        return debug_info

    def debug_saved_track(self, track_name: str) -> Dict[str, Any]:
        """Debug a specific track from saved songs by name"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        # Get all saved tracks
        saved_tracks = self.get_all_user_saved_tracks()
        
        # Find the track by name
        target_track = None
        for track in saved_tracks:
            if track_name.lower() in track.get("name", "").lower():
                target_track = track
                break
        
        if not target_track:
            return {"error": f"Track '{track_name}' not found in saved tracks"}
        
        # Debug the actual track
        debug_info = {
            "track_name": target_track.get("name"),
            "artist_name": ", ".join([a.get("name", "") for a in target_track.get("artists", [])]),
            "album_name": target_track.get("album", {}).get("name", ""),
            "is_classical": self.is_classical_music(target_track),
            "reasons": []
        }
        
        # Get detailed reasons
        track_name_lower = target_track.get("name", "").lower()
        album_name_lower = target_track.get("album", {}).get("name", "").lower()
        
        # Check for classical indicators
        classical_indicators = [
            "symphony", "concerto", "sonata", "opus", "no.", "movement",
            "adagio", "allegro", "andante", "presto", "largo", "vivace",
            "etude", "prelude", "fugue", "suite", "variation", "rondo",
            "minuet", "scherzo", "intermezzo", "capriccio", "impromptu",
            "nocturne", "ballade", "polonaise", "mazurka", "waltz"
        ]
        
        for indicator in classical_indicators:
            if indicator in track_name_lower:
                debug_info["reasons"].append(f"Track name contains '{indicator}'")
            if indicator in album_name_lower:
                debug_info["reasons"].append(f"Album name contains '{indicator}'")
        
        return debug_info

    def analyze_classical_playlist_debug(self) -> List[Dict[str, Any]]:
        """Analyze the classical playlist and debug each track"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        print("🎼 Analyzing classical playlist for debugging...")
        
        # Get all saved tracks
        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")
        
        # Analyze each track
        classical_tracks = []
        non_classical_tracks = []
        
        for track in saved_tracks:
            track_info = {
                "name": track.get("name", ""),
                "artist": ", ".join([a.get("name", "") for a in track.get("artists", [])]),
                "album": track.get("album", {}).get("name", ""),
                "is_classical": self.is_classical_music(track),
                "reasons": []
            }
            
            # Get reasons for classification
            track_name_lower = track.get("name", "").lower()
            album_name_lower = track.get("album", {}).get("name", "").lower()
            artists = track.get("artists", [])
            
            # Check track name indicators
            classical_title_indicators = [
                "symphony no.", "concerto no.", "sonata no.", "opus no.", "movement",
                "adagio", "allegro", "andante", "presto", "largo", "vivace",
                "etude", "prelude", "fugue", "suite", "variation", "rondo",
                "minuet", "scherzo", "intermezzo", "capriccio", "impromptu",
                "nocturne", "ballade", "polonaise", "mazurka", "waltz"
            ]
            
            for indicator in classical_title_indicators:
                if indicator in track_name_lower:
                    track_info["reasons"].append(f"Track name contains '{indicator}'")
            
            # Check for "opus" with number
            if "opus" in track_name_lower:
                import re
                opus_pattern = r'opus\s+(?:no\.?\s*)?\d+'
                if re.search(opus_pattern, track_name_lower):
                    track_info["reasons"].append("Track name contains 'opus' with number")
                else:
                    track_info["reasons"].append("Track name contains 'opus' but no number")
            
            # Check artist name indicators
            for artist in artists:
                artist_name_lower = artist.get("name", "").lower()
                
                classical_artist_indicators = [
                    "symphony orchestra", "philharmonic orchestra", "chamber orchestra",
                    "string quartet", "piano trio", "wind quintet", "brass ensemble",
                    "classical academy", "conservatory", "opera house"
                ]
                
                if any(indicator in artist_name_lower for indicator in classical_artist_indicators):
                    track_info["reasons"].append(f"Artist name contains classical indicator")
                
                # Handle orchestra
                if "orchestra" in artist_name_lower:
                    non_classical_orchestras = [
                        "electric light orchestra", "electric orchestra", "rock orchestra",
                        "jazz orchestra", "big band", "swing orchestra"
                    ]
                    if not any(non_classical in artist_name_lower for non_classical in non_classical_orchestras):
                        classical_orchestra_indicators = [
                            "symphony", "philharmonic", "chamber", "classical", "opera"
                        ]
                        if any(indicator in artist_name_lower for indicator in classical_orchestra_indicators):
                            track_info["reasons"].append("Artist name contains classical orchestra")
                
                # Handle choir
                if "choir" in artist_name_lower:
                    non_classical_choirs = [
                        "gospel choir", "house gospel choir", "pop choir", "rock choir",
                        "jazz choir", "soul choir", "r&b choir", "hip hop choir"
                    ]
                    if not any(non_classical in artist_name_lower for non_classical in non_classical_choirs):
                        classical_choir_indicators = [
                            "symphony choir", "philharmonic choir", "orchestra choir",
                            "classical choir", "opera choir", "chamber choir"
                        ]
                        if any(indicator in artist_name_lower for indicator in classical_choir_indicators):
                            track_info["reasons"].append("Artist name contains classical choir")
            
            if track_info["is_classical"]:
                classical_tracks.append(track_info)
            else:
                non_classical_tracks.append(track_info)
        
        return {
            "classical": classical_tracks,
            "non_classical": non_classical_tracks,
            "total_classical": len(classical_tracks),
            "total_non_classical": len(non_classical_tracks)
        }

    def get_comprehensive_decade_breakdown(self) -> Dict[str, Any]:
        """Get a comprehensive breakdown of saved tracks by decade with classical music separated"""
        if not self.use_user_auth:
            raise ValueError("User authentication required for personal data")
        
        print("📊 Creating comprehensive decade breakdown...")
        
        # Get all saved tracks
        saved_tracks = self.get_all_user_saved_tracks()
        print(f"Found {len(saved_tracks)} saved tracks")
        
        # Group tracks by decade and separate classical
        decades = {}
        classical_tracks = []
        non_classical_tracks = []
        
        for track in saved_tracks:
            # Extract release date from album
            album = track.get("album", {})
            release_date = album.get("release_date", "")
            
            if release_date:
                try:
                    year = int(release_date.split("-")[0])
                    decade = (year // 10) * 10
                    
                    # Check if it's classical music
                    if self.is_classical_music(track):
                        classical_tracks.append(track)
                        if decade not in decades:
                            decades[decade] = {"classical": [], "non_classical": []}
                        decades[decade]["classical"].append(track)
                    else:
                        non_classical_tracks.append(track)
                        if decade not in decades:
                            decades[decade] = {"classical": [], "non_classical": []}
                        decades[decade]["non_classical"].append(track)
                        
                except (ValueError, IndexError):
                    # Skip tracks with invalid release dates
                    continue
        
        # Create summary
        summary = {
            "total_tracks": len(saved_tracks),
            "classical_tracks": len(classical_tracks),
            "non_classical_tracks": len(non_classical_tracks),
            "decades": {},
            "decade_summary": {}
        }
        
        # Process each decade
        for decade in sorted(decades.keys()):
            decade_data = decades[decade]
            classical_count = len(decade_data["classical"])
            non_classical_count = len(decade_data["non_classical"])
            total_count = classical_count + non_classical_count
            
            summary["decades"][decade] = {
                "classical": classical_count,
                "non_classical": non_classical_count,
                "total": total_count
            }
            
            summary["decade_summary"][f"{decade}s"] = {
                "total": total_count,
                "classical": classical_count,
                "non_classical": non_classical_count
            }
        
        return summary 