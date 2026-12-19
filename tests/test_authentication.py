"""Offline account continuity checks using the real token, retry and CLI paths."""

import base64
import hashlib
import json
import os
import queue
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import requests
from click.testing import CliRunner

with patch("dotenv.load_dotenv"):
    import cli
    import spotify_client as sc
    from playlist_tools import write_backup


def reply(body, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = b"" if status == 204 else json.dumps(body).encode()
    return result


A = {"id": "A"}
B = {"id": "B"}
CREATED = {"id": "new", "name": "Liked Songs 1985", "owner": A, "public": False, "snapshot_id": "initial"}
TARGET = {**CREATED, "id": "P"}
ACK = {"snapshot_id": "updated"}
EMPTY = {"items": [], "next": None, "total": 0}
REJECTED = reply({}, 401)
REVOKED = reply({"error": "invalid_grant"}, 400)
LOGIN = reply({"access_token": "second", "refresh_token": "rotated", "expires_in": 3600})


def saved(*years):
    return {"items": [{"track": {"id": str(year), "album": {"release_date": str(year)}}}
                      for year in years], "next": None}


class AuthenticationTests(unittest.TestCase):
    def stub(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        self.runner = CliRunner()
        folder = self.runner.isolated_filesystem()
        folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        self.stub(patch.dict(os.environ, CLIENT_ID="fixture", CLIENT_SECRET="",
                             REDIRECT_URI=sc.DEFAULT_REDIRECT_URI))
        self.path = Path("private/tokens.json")
        self.stub(patch.object(sc, "TOKEN_PATH", self.path))
        self.stub(patch.object(sc, "GENRE_CACHE_PATH", Path("private/genres.json")))
        self.stub(patch("requests.sessions.Session.send", side_effect=AssertionError("Network disabled")))
        self.stub(patch.object(sc.time, "sleep"))
        self.browser = self.stub(patch.object(sc.webbrowser, "open"))
        self.post = self.stub(patch.object(sc, "post", side_effect=AssertionError("Unexpected token call")))
        self.client = sc.SpotifyClient(use_user_auth=True)
        self.stub(patch.object(cli, "SpotifyClient", return_value=self.client))
        self.http = self.stub(patch.object(self.client.session, "request"))
        self.server = Mock(result_queue=Mock(spec=queue.Queue))
        self.server.result_queue.get.side_effect = AssertionError("Unexpected callback wait")
        self.listen = self.stub(patch.object(self.client, "_start_callback_server", return_value=self.server))
        self.cache = dict(client_id="fixture", access_token="first", refresh_token="initial",
                          expires_at=sc.time.time() + 3600)
        self.path.parent.mkdir()
        self.path.write_text(json.dumps(self.cache))

    def responses(self, *values):
        self.http.side_effect = [reply(x) if isinstance(x, (dict, list)) else x for x in values]

    def reauthorize(self):
        self.post.side_effect = [REVOKED, LOGIN]
        self.server.result_queue.get.side_effect = [("code", "fixture-code")]

    def calls(self):
        return [(call.args[0], call.args[1][len(sc.API_BASE):], call.kwargs["headers"]["Authorization"])
                for call in self.http.call_args_list]

    def invoke(self, *args, status=1, input=None):
        result = self.runner.invoke(cli.cli, list(args), input=input, catch_exceptions=False)
        self.assertEqual(result.exit_code, status, result.output)
        return result.output

    def test_organizer_cannot_create_under_another_account(self):
        self.reauthorize()
        self.responses(A, saved(1985), EMPTY, EMPTY, REJECTED, B)
        out = self.invoke("create-year-range-playlist", "-s", "1985", "-e", "1985")
        self.assertIn("account changed", out)
        self.assertIn("fresh invocation", out)
        self.assertEqual(self.calls(), [
            ("GET", "/me", "Bearer first"),
            ("GET", "/me/tracks", "Bearer first"),
            ("GET", "/me/playlists", "Bearer first"),
            ("GET", "/me/playlists", "Bearer first"),
            ("POST", "/me/playlists", "Bearer first"),
            ("GET", "/me", "Bearer second"),
        ])
        blocked = self.client.add_tracks_to_playlist("target", ["spotify:track:1"])
        self.assertIn("fresh invocation", blocked["errors"][0])
        self.assertEqual(blocked["not_attempted"], 1)
        self.assertEqual(self.http.call_count, 6)

    def test_direct_append_stops_after_first_confirmed_batch(self):
        self.reauthorize()
        self.responses(A, TARGET, ACK, {**TARGET, **ACK}, REJECTED, B)
        out = self.invoke("add-to-playlist", "-p", "P", "-t", ",".join(["spotify:track:x"] * 201))
        self.assertIn("100 acknowledged · 100 rejected · 0 uncertain · 1 not attempted", out)
        self.assertIn("account changed", out)
        self.assertEqual([token for method, _, token in self.calls() if method == "POST"],
                         ["Bearer first", "Bearer first"])

    def test_library_change_stops_on_identity_failure(self):
        self.reauthorize()
        self.responses(A, reply(None, 204), REJECTED, reply({}, 403))
        result = self.client.save_tracks([str(n) for n in range(81)])
        self.assertIn("Could not verify", result["errors"][0])
        self.assertEqual((result["acknowledged"], result["rejected"], result["not_attempted"]), (40, 40, 1))
        self.assertEqual([m for m, _, _ in self.calls()], ["GET", "PUT", "PUT", "GET"])

    def test_expiry_and_cancel_before_second_submission(self):
        self.post.side_effect = [REVOKED]
        self.server.result_queue.get.side_effect = [("error", "access_denied")]
        contents = []

        def send(method, url, *, json, **kwargs):
            if url.endswith("/me"):
                return reply(A)
            if method == "GET":
                return reply(TARGET)
            contents.extend(json["uris"])
            self.client.token_expires_at = 0
            return reply(ACK, 201)

        self.http.side_effect = send
        uris = [f"spotify:track:{n}" for n in range(201)]
        out = self.invoke("add-to-playlist", "-p", "P", "-t", ",".join(uris))
        self.assertIn("100 acknowledged · 0 rejected · 0 uncertain · 101 not attempted", out)
        self.assertIn("access_denied", out)
        self.assertEqual(contents, uris[:100])
        self.assertEqual([m for m, _, _ in self.calls()], ["GET", "GET", "POST"])

    def test_account_switch_during_restore_never_appends(self):
        path = write_backup({**TARGET, "id": "source", "name": "Original"},
                            [{"item": {"id": "T", "type": "track"}}])
        self.reauthorize()
        self.responses(A, CREATED, REJECTED, B)
        out = self.invoke("restore-playlist", str(path))
        self.assertIn("Destination ID · new", out)
        self.assertIn("account changed", out)
        self.assertEqual([path for method, path, _ in self.calls() if method == "POST"], ["/me/playlists"])

    def test_account_switch_during_restore_verification_preserves_acknowledgement(self):
        path = write_backup({**TARGET, "name": "Original"}, [{"item": {"uri": "spotify:track:T"}}])
        self.reauthorize()
        updated = {**CREATED, **ACK}
        self.responses(A, CREATED, CREATED, EMPTY, CREATED, CREATED, ACK, updated, REJECTED, B)
        out = self.invoke("restore-playlist", str(path), "--name", CREATED["name"])
        self.assertIn("Items · 1 requested · 1 acknowledged", out)
        self.assertIn("Restoration uncertain", out)
        self.assertIn("account changed", out)
        self.assertNotIn("Restoration verified", out)
        self.assertEqual([(path, token) for method, path, token in self.calls() if method != "GET"],
                         [("/me/playlists", "Bearer first"), ("/playlists/new/items", "Bearer first")])
        self.assertEqual(self.calls()[-1], ("GET", "/me", "Bearer second"))

    def test_decade_retains_completed_year_on_cancelled_renewal(self):
        self.post.side_effect = [REVOKED]
        self.server.result_queue.get.side_effect = [("error", "access_denied")]
        inventory = {"items": [CREATED], "next": None, "total": 1}
        updated = {**inventory, "items": [{**CREATED, **ACK}]}
        self.responses(A, saved(1985, 1986), EMPTY, EMPTY, CREATED, CREATED, inventory, CREATED, ACK,
                       updated, updated, REJECTED)
        out = self.invoke("create-decade-playlists", "-d", "1980")
        self.assertIn("Stopped at 1986", out)
        self.assertIn("Completed years: 1985", out)
        self.assertIn("Items · 1 requested · 1 acknowledged", out)
        self.assertIn("access_denied", out)
        self.assertEqual(self.http.call_count, 12)
        self.assertEqual(self.calls()[-1][:2], ("POST", "/me/playlists"))

    def test_invalid_grant_same_account_retries_only_rejected_request(self):
        self.reauthorize()
        self.responses(A, TARGET, REJECTED, A, TARGET, ACK)
        self.invoke("add-to-playlist", "-p", "P", "-t", "spotify:track:T", status=0)
        self.assertEqual(self.calls(), [
            ("GET", "/me", "Bearer first"),
            ("GET", "/playlists/P", "Bearer first"),
            ("POST", "/playlists/P/items", "Bearer first"),
            ("GET", "/me", "Bearer second"),
            ("GET", "/playlists/P", "Bearer second"),
            ("POST", "/playlists/P/items", "Bearer second"),
        ])
        query = parse_qs(urlparse(self.browser.call_args.args[0]).query)
        self.assertEqual(query["state"], [self.listen.call_args.args[0]])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        verifier = self.post.call_args.kwargs["data"]["code_verifier"]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
        self.assertEqual(query["code_challenge"], [challenge.decode()])
        self.assertEqual(json.loads(self.path.read_text())["refresh_token"], "rotated")

    def test_invalid_identity_blocks_initial_mutation(self):
        self.responses({"id": "  "})
        out = self.invoke("create-playlist", "-n", "Demo")
        self.assertIn("Could not verify", out)
        self.assertEqual(self.calls(), [("GET", "/me", "Bearer first")])

    def test_expired_cached_access_renews_before_initial_identity_check(self):
        self.path.write_text(json.dumps({**self.cache, "expires_at": 0}))
        self.post.side_effect = [LOGIN]
        self.responses(A, EMPTY)
        self.invoke("find-unavailable", "--liked", status=0)
        self.assertEqual(self.calls(), [("GET", "/me", "Bearer second"),
                                        ("GET", "/me/tracks", "Bearer second")])
        self.browser.assert_not_called()

    def test_dry_run_renewal_never_mutates_or_creates_backup(self):
        self.reauthorize()
        self.responses(A, saved(1985), REJECTED, A, EMPTY, EMPTY)
        with patch.object(sc, "write_backup") as backup:
            self.invoke("create-year-range-playlist", "-s", "1985", "-e", "1985",
                        "--backup", "--dry-run", status=0)
        backup.assert_not_called()
        self.assertTrue(all(method == "GET" for method, _, _ in self.calls()))
        self.assertFalse(Path("backups").exists())

    def test_lost_append_after_same_account_login_is_never_replayed(self):
        self.reauthorize()
        self.responses(A, TARGET, REJECTED, A, TARGET, requests.ReadTimeout())
        out = self.invoke("add-to-playlist", "-p", "P", "-t", "spotify:track:T")
        self.assertIn("outcome unknown", out)
        self.assertEqual([token for method, _, token in self.calls() if method == "POST"],
                         ["Bearer first", "Bearer second"])

    def test_repeated_rejection_stops_instead_of_prompting_again(self):
        self.reauthorize()
        self.responses(A, REJECTED, A, REJECTED)
        self.assertIn("fresh invocation", self.invoke("create-playlist", "-n", "Demo"))
        self.assertEqual(self.browser.call_count, 1)
        self.assertEqual(self.http.call_count, 4)

    def test_refresh_without_rotation_rechecks_before_library_removal(self):
        self.post.side_effect = [reply({"access_token": "renewed", "expires_in": 3600})]
        self.responses(A, REJECTED, A, reply(None, 204))
        result = self.client.remove_saved_tracks(["T"])
        self.assertEqual(result["acknowledged"], 1)
        self.assertEqual([m for m, _, _ in self.calls()], ["GET", "DELETE", "GET", "DELETE"])
        self.assertEqual(json.loads(self.path.read_text())["refresh_token"], "initial")
        self.browser.assert_not_called()

    def test_other_token_errors_preserve_prior_login_and_hide_response(self):
        original = self.path.read_bytes()
        for error in (reply({"error": "invalid_request", "error_description": "sensitive"}, 400),
                      reply({"error": "invalid_client"}, 401), reply({"error": "invalid_grant"}, 503),
                      reply(["sensitive"], 400), reply({"access_token": "sensitive"}),
                      requests.Timeout("sensitive")):
            with self.subTest(error=type(error).__name__):
                client = sc.SpotifyClient(True)
                client._load_tokens()
                client.token_expires_at = 0
                self.post.side_effect = [error]
                with self.assertRaises(sc.SpotifyAuthError) as caught:
                    client.ensure_logged_in()
                self.assertNotIn("sensitive", str(caught.exception))
                self.assertEqual(client.refresh_token, "initial")
                self.assertEqual(self.path.read_bytes(), original)
                self.browser.assert_not_called()

    def test_cancelled_login_exits_personal_command(self):
        self.path.unlink()
        self.server.result_queue.get.side_effect = [("error", "access_denied")]
        self.assertIn("access_denied", self.invoke("my-profile"))
        self.server.shutdown.assert_called_once()
        self.server.server_close.assert_called_once()
        self.http.assert_not_called()
        self.post.assert_not_called()

    def test_wrong_callback_state_rejects_the_code(self):
        callback = object.__new__(sc.SpotifyCallbackHandler)
        callback.server = self.server
        callback.server.expected_state = "expected"
        callback.server.callback_path = "/callback"
        callback.path = "/callback?state=other&code=fixture-code"
        callback._respond = Mock()
        callback.do_GET()
        kind, message = self.server.result_queue.put.call_args.args[0]
        self.assertEqual(kind, "error")
        self.assertIn("State mismatch", message)

    def test_interactive_auth_failure_stops_session(self):
        self.responses(A, REJECTED, {})
        self.reauthorize()
        out = self.invoke("interactive", input="profile\ncreate Demo\ncreate Another\nquit\n")
        self.assertIn("Could not verify", out)
        self.assertEqual(self.http.call_count, 3)

    def test_atomic_replacement_failure_retains_private_file(self):
        self.client._load_tokens()
        self.client._save_tokens()
        original = self.path.read_bytes()
        self.client.token_expires_at = 0
        self.post.side_effect = [LOGIN]
        with patch.object(sc.os, "replace", side_effect=OSError("simulated failure")):
            with self.assertRaises(sc.SpotifyAuthError):
                self.client.ensure_logged_in()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.http.assert_not_called()

    def test_corrupt_or_unrelated_cache_is_ignored_as_a_unit(self):
        values = [b"\xff", b"{bad", b"[]", b"null", b"true"]
        for change in ({"client_id": "other"}, {"access_token": []}, {"refresh_token": None},
                       {"access_token": "bad\nvalue"}, {"expires_at": "bad"}, {"expires_at": True},
                       {"expires_at": float("inf")}, {"expires_at": 10**80}):
            values.append(json.dumps({**self.cache, **change}).encode())
        for value in values:
            self.path.write_bytes(value)
            client = sc.SpotifyClient(True)
            with patch.object(client, "_authenticate_user", side_effect=sc.SpotifyAuthError("cancelled")):
                with self.assertRaisesRegex(sc.SpotifyAuthError, "cancelled"):
                    client.ensure_logged_in()
            self.assertIsNone(client.access_token)
            self.assertIsNone(client.refresh_token)
            self.assertEqual(self.path.read_bytes(), value)
        self.post.assert_not_called()
