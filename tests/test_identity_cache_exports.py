"""M1-I. Synthetic playlist identity, multi-process cache and export regressions."""

import csv
import json
import multiprocessing
import os
import threading
from pathlib import Path
from unittest.mock import Mock, patch

from test_playlists import OfflineTest, page, playlist, response, sc, track
from test_recovery import RestoreService
from test_genres_exports import quota
from data_exporter import DataExporter
from playlist_tools import compare_restoration, playlist_rows, read_backup_plan, write_backup


NOW = 1700000000
ROUNDS = 6


class BackupIdentityTests(OfflineTest):
    def test_untyped_identifier_is_never_an_append_target(self):
        for key in ("item", "track"):
            with self.subTest(key=key):
                row = {key: {"id": "T", "is_playable": True, "name": "Uncertain"}}
                path = write_backup(playlist(), [row])
                plan = read_backup_plan(path)
                self.assertEqual(plan.uris, [])
                self.assertIsNone(plan.skipped[0]["uri"])
                self.assertEqual(plan.skipped[0]["issue"], "unknown")
                self.assertIn("type", plan.skipped[0]["reason"].lower())
                for flags, status in [(("--dry-run",), 0), ((), 1)]:
                    out = self.invoke("restore-playlist", str(path), *flags, status=status)
                    self.assertIn("Skip #1", out)
                    self.assertIn("Uncertain", out)
                    self.assertNotIn("spotify:track:T", out)
                self.personal.assert_not_called()
                self.http.assert_not_called()

    def test_mixed_backup_scan_and_verified_restore(self):
        timestamp = "2024-01-01T00:00:00Z"
        rows = [{"item": {"id": "T", "type": "track"}},
                {"item": {"id": "X", "name": "Untyped", "artists": [{"name": "Singer"}]},
                 "added_at": timestamp},
                {"item": {"id": "T", "type": "episode"}}, None,
                {"item": {"uri": "spotify:track:T", "is_playable": True}},
                {"item": {"uri": "spotify:episode:T"}}]
        self.replies(page(*rows), playlist(), page(*rows), playlist())
        scan = self.invoke("find-unavailable", "-p", "P")
        self.assertIn("#2  unknown", scan)
        self.assertNotIn("#5  unknown", scan)
        self.assertIn("#6  unconfirmed", scan)
        self.invoke("backup-playlist", "-p", "P", "-o", "mixed.json")
        plan = read_backup_plan(Path("mixed.json"))
        expected = ["spotify:track:T", "spotify:episode:T"] * 2
        self.assertEqual(plan.uris, expected)
        self.assertEqual([row["position"] for row in plan.skipped], [2, 4])
        unresolved = plan.skipped[0]
        self.assertEqual((unresolved["name"], unresolved["added_at"], unresolved["artists"]),
                         ("Untyped", timestamp, ["Singer"]))
        service = RestoreService()
        self.http.side_effect = service
        original = list(service.contents["P"])
        for flags in (("--dry-run",), ()):
            out = self.invoke("restore-playlist", "mixed.json", *flags)
            self.assertIn("Skip #2 · Untyped", out)
            self.assertIn("type", out.lower())
            self.assertIn("Skip #4", out)
            if flags:
                self.assertFalse(service.mutations)
            else:
                self.assertIn("Restoration verified", out)
        self.assertEqual(service.contents, {"P": original, "new": expected})
        self.assertEqual(service.mutations, [("create", "new"), ("POST", "new")])

    def test_conflicts_fail_in_scans_backups_and_verification(self):
        for row in ({"item": {"id": "B", "uri": "spotify:track:A"}},
                    {"item": {"type": "episode", "uri": "spotify:track:A"}},
                    {"item": track("A"), "track": track("B")},
                    {"item": track("A"), "is_local": True},
                    {"item": track("A", is_local="false")}):
            with self.subTest(row=row):
                with self.assertRaises(ValueError):
                    list(playlist_rows([row]))
                with self.assertRaises(ValueError):
                    write_backup(playlist(), [row])
                with self.assertRaisesRegex(ValueError, "Unverifiable"):
                    compare_restoration(["spotify:track:A"], [1], [row])
        self.assertFalse(Path("backups").exists())

    def test_missing_type_does_not_hide_restrictions_or_establish_identity(self):
        rows = [{"item": {"id": "X", "restrictions": {"reason": "market"}}},
                {"item": {"id": "Y", "is_playable": False}}]
        plan = read_backup_plan(write_backup(playlist(), rows))
        self.assertEqual([row["issue"] for row in plan.skipped], ["restricted", "unplayable"])
        self.assertTrue(all("type" in row["reason"].lower() for row in plan.skipped))
        self.assertIn("market", plan.skipped[0]["reason"])


def evidence(label, timestamp=NOW):
    return {"g": [label], "t": timestamp}


def concurrent_writer(path, side, barrier):
    """Spawn with an independent Python runtime. Both clients read before either writes."""
    with patch.object(sc, "GENRE_CACHE_PATH", path), patch.object(sc.time, "time", return_value=NOW), \
            patch.dict(os.environ, CLIENT_ID="offline", CLIENT_SECRET=""), \
            patch("requests.sessions.Session.send", side_effect=AssertionError("Network disabled")):
        for index in range(ROUNDS):
            client = sc.SpotifyClient(use_user_auth=True)
            rows = client._genre_cache()
            rows[f"{side}{index}"] = evidence(side)
            rows[f"shared{index}"] = evidence(side, NOW if side == "new" else NOW - 1)
            client._genre_blocked_until = NOW + (120 if side == "new" else 10)
            client._genre_block_reason = "quota"
            barrier.wait(timeout=10)
            client._save_genre_cache()
            barrier.wait(timeout=10)


class CacheCoordinationTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.clock = self.start(patch.object(sc.time, "time", return_value=NOW))
        self.client.token_expires_at = NOW + 1000
        self.path = sc.GENRE_CACHE_PATH

    def state(self):
        return json.loads(self.path.read_text())

    def test_stale_save_preserves_longer_block_across_restart_and_expiry(self):
        stale = self.client
        stale._genre_cache()["A"] = evidence("pop")
        other = self.authenticated_client()
        other.session.request = Mock(return_value=quota(120))
        other.get_artist_genres(["B"])
        stale._save_genre_cache()
        self.assertEqual(self.state()["blocked_until"], NOW + 120)
        fresh = self.authenticated_client()
        fresh.session.request = self.http
        self.replies({"genres": ["opera"]})
        self.assertEqual(fresh.get_artist_genres(["A", "B"]), {"A": ["pop"]})
        self.http.assert_not_called()
        self.clock.return_value += 120
        self.assertEqual(fresh.get_artist_genres(["A", "B"]), {"A": ["pop"], "B": ["opera"]})
        self.assertEqual(self.http.call_count, 1)
        self.assertTrue(self.http.call_args.args[1].endswith("/artists/B"))
        self.assertEqual(self.state()["blocked_until"], 0)

    def test_stale_clients_reload_before_work_and_merge_newest_valid_evidence(self):
        stale = self.client
        stale._genre_cache().update(A=evidence("rock", NOW - 2), B=evidence("pop"),
                                    expired=evidence("old", NOW - sc.GENRE_CACHE_MAX_AGE_SECONDS))
        other = self.authenticated_client()
        other._genre_cache().update(A=evidence("opera"), C=evidence("jazz"))
        other._genre_blocked_until = NOW + 90
        other._genre_block_reason = "quota"
        other._save_genre_cache()
        self.replies({"genres": []})
        self.assertEqual(stale.get_artist_genres(["A", "B", "C", "D"]),
                         {"A": ["opera"], "B": ["pop"], "C": ["jazz"]})
        self.http.assert_not_called()
        stale._genre_blocked_until = NOW + 10
        stale._genre_block_reason = "rate limit"
        stale._save_genre_cache()
        data = self.state()
        self.assertEqual(data["artists"], {"A": evidence("opera"), "B": evidence("pop"),
                                           "C": evidence("jazz")})
        self.assertEqual((data["blocked_until"], data["reason"]), (NOW + 90, "quota"))

    def test_concurrent_processes_merge_each_round(self):
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(2)
        workers = [ctx.Process(target=concurrent_writer, args=(self.path.resolve(), side, barrier))
                   for side in ("old", "new")]
        try:
            for proc in workers:
                proc.start()
            for proc in workers:
                proc.join(16)
                self.assertEqual(proc.exitcode, 0)
        finally:
            for proc in workers:
                if proc.is_alive():
                    proc.terminate()
                    proc.join(3)
        data = self.state()
        self.assertEqual(data["blocked_until"], NOW + 120)
        self.assertEqual(len(data["artists"]), 3 * ROUNDS)
        for index in range(ROUNDS):
            for side in ("old", "new"):
                self.assertEqual(data["artists"][f"{side}{index}"], evidence(side))
            self.assertEqual(data["artists"][f"shared{index}"], evidence("new"))
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_peer_quota_during_request_preserves_success_and_stops_queue(self):
        peer = self.authenticated_client()
        peer.session.request = Mock(return_value=quota(80))

        def first(*args, **kwargs):
            if self.http.call_count == 1:
                peer.get_artist_genres(["limit"])
            return response({"genres": ["opera"]})

        self.http.side_effect = first
        with patch.object(sc, "GENRE_FETCH_WORKERS", 1):
            labels = self.client.get_artist_genres(["A", "B", "C"])
        self.assertEqual(labels, {"A": ["opera"]})
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.client.genre_coverage["stop"], "quota")
        self.assertEqual(self.state()["artists"], {"A": evidence("opera")})
        self.assertEqual(self.state()["blocked_until"], NOW + 80)

    def test_peer_block_before_short_retry_prevents_resubmission(self):
        peer = self.authenticated_client()
        peer.session.request = Mock(return_value=quota(60))
        self.sleep.side_effect = lambda _: peer.get_artist_genres(["limit"])
        self.replies(response({}, 429, **{"Retry-After": "1"}), {"genres": ["opera"]})
        self.assertEqual(self.client.get_artist_genres(["A"]), {})
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.state()["blocked_until"], NOW + 60)

    def test_peer_block_during_authentication_prevents_transport(self):
        peer = self.authenticated_client()
        peer.session.request = Mock(return_value=quota(60))
        original = self.client._get_auth_header
        calls = 0

        def authenticate():
            nonlocal calls
            calls += 1
            if calls == 2:
                peer.get_artist_genres(["limit"])
            return original()

        self.replies({"genres": ["opera"]})
        with patch.object(self.client, "_get_auth_header", side_effect=authenticate):
            self.assertEqual(self.client.get_artist_genres(["A"]), {})
        self.http.assert_not_called()
        self.assertEqual(self.client.genre_coverage["stop"], "quota")

    def test_publish_block_while_another_request_is_still_in_flight(self):
        entered = threading.Barrier(2)
        published = threading.Event()
        replace = os.replace

        def publish(source, destination):
            replace(source, destination)
            published.set()

        def request(method, url, **kwargs):
            entered.wait(timeout=3)
            if url.endswith("/limit"):
                return quota(40)
            self.assertTrue(published.wait(3))
            self.assertEqual(self.state()["blocked_until"], NOW + 40)
            return response({"genres": ["jazz"]})

        self.http.side_effect = request
        with patch.object(sc.os, "replace", side_effect=publish):
            self.assertEqual(self.client.get_artist_genres(["limit", "active"]), {"active": ["jazz"]})
        self.assertEqual(self.state()["artists"], {"active": evidence("jazz")})
        self.assertEqual(self.state()["blocked_until"], NOW + 40)

    def test_interrupted_writer_leaves_previous_cache_and_releases_lock(self):
        self.client._genre_cache()["A"] = evidence("rock")
        self.client._save_genre_cache()
        before = self.path.read_bytes()
        self.client._genre_cache()["B"] = evidence("jazz")
        with patch.object(sc.os, "replace", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.client._save_genre_cache()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(list(self.path.parent.glob(".genres-*")))
        other = self.authenticated_client()
        other._genre_cache()["C"] = evidence("pop")
        other._save_genre_cache()
        self.assertEqual(set(self.state()["artists"]), {"A", "C"})

    def test_busy_writer_times_out_safely_then_recovers(self):
        import fcntl
        self.client._genre_cache()["A"] = evidence("rock")
        self.client._save_genre_cache()
        before = self.path.read_bytes()
        self.client._genre_cache()["B"] = evidence("jazz")
        with Path(str(self.path) + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(sc.time, "monotonic", side_effect=[10, 100]), self.assertRaises(TimeoutError):
                self.client._save_genre_cache()
            self.assertEqual(self.path.read_bytes(), before)
        self.client._save_genre_cache()
        self.assertEqual(set(self.state()["artists"]), {"A", "B"})

    def test_invalid_or_expired_rows_cannot_displace_valid_evidence_on_publish(self):
        stale = self.client
        stale._genre_cache().update(A=evidence("stale", NOW - 10), B=evidence("jazz", NOW - 2),
                                    expired=evidence("old", NOW - sc.GENRE_CACHE_MAX_AGE_SECONDS))
        peer = self.authenticated_client()
        peer._genre_cache().update(A=evidence("new"), B=evidence("future", NOW + 100))
        peer._save_genre_cache()
        stale._save_genre_cache()
        self.assertEqual(self.state()["artists"], {"A": evidence("new"), "B": evidence("jazz", NOW - 2)})


class ExportAccuracyTests(OfflineTest):
    def test_music_fields_preserve_names_in_nested_json_and_csv(self):
        titles = ["Basic Instinct", "Bearer of Light"]
        artists = ["Basic Channel", "Bearer Collective"]
        albums = ["Bearer Album", "Basic Tracks"]
        songs = [track(str(i), name=titles[i], artists=[{"name": artists[i]}],
                       album={"name": albums[i]}) for i in range(2)]
        data = json.loads(Path(DataExporter.export_to_json({"tracks": songs})).read_text())
        self.assertEqual(data["tracks"], songs)
        for export, rows, expected in (
                (DataExporter.export_tracks_to_csv, songs, list(zip(titles, artists, albums))),
                (DataExporter.export_artists_to_csv, [{"name": name} for name in artists],
                 [(name, "", "") for name in artists])):
            with Path(export(rows)).open(newline="") as stream:
                actual = [(r["name"], r.get("artist", ""), r.get("album", "")) for r in csv.DictReader(stream)]
            self.assertEqual(actual, expected)
        playlists = [playlist(str(i), name=name, unrelated="private") for i, name in enumerate(titles)]
        summaries = json.loads(Path(DataExporter.export_playlists(playlists)).read_text())
        self.assertEqual([p["name"] for p in summaries], titles)
        self.assertNotIn("unrelated", summaries[0])

    def test_sensitive_context_still_removes_nested_credentials_and_url_data(self):
        sensitive = "synthetic-private"
        data = {"name": "Bearer of Light", "artist": "Basic Channel",
                "headers": {"name": "Bearer " + sensitive}, "Authorization": "Basic " + sensitive,
                "nested": [{"clientSecret": sensitive, "access_token": sensitive,
                            "refreshToken": sensitive, "raw": "Bearer " + sensitive,
                            "link": "https://example.test/a?token=" + sensitive + "#fragment",
                            "url": "https://user:" + sensitive + "@example.test/path"}]}
        result = Path(DataExporter.export_to_json(data)).read_text()
        self.assertNotIn(sensitive, result)
        self.assertEqual(json.loads(result)["name"], "Bearer of Light")
        self.assertEqual(json.loads(result)["nested"][0]["link"], "https://example.test/a")
        song = track("T", name="Basic Instinct", artists=[{"name": "Basic Channel"}],
                     external_urls={"spotify": "https://example.test/a?token=" + sensitive})
        result = Path(DataExporter.export_tracks_to_csv([song])).read_text()
        self.assertNotIn(sensitive, result)
        self.assertIn("Basic Channel", result)
