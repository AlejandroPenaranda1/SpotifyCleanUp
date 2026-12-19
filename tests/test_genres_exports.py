"""Offline evidence, quota and export checks with controlled time and synthetic data."""

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from test_playlists import OfflineTest, PlaylistService, page, playlist, response, sc, track
import data_exporter
from data_exporter import DataExporter
import setup


def song(title, *ids):
    return track("T", name=title, artists=[{"id": artist, "name": artist} for artist in ids])


def quota(seconds=60):
    return response({"error": {"reason": "QUOTA_EXCEEDED"}}, 429, **{"Retry-After": str(seconds)})


class GenreTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.now = 1700000000
        self.clock = self.start(patch.object(sc.time, "time", return_value=self.now))
        self.client.token_expires_at = self.now + 3600

    def cache(self, rows, blocked=0, version=2):
        sc.GENRE_CACHE_PATH.parent.mkdir(exist_ok=True)
        sc.GENRE_CACHE_PATH.write_text(json.dumps({
            "version": version, "artists": rows, "blocked_until": blocked, "reason": "quota",
        }))

    def test_expiry_boundary_refreshes_once_and_reuses_fresh_labels(self):
        boundary = self.now - sc.GENRE_CACHE_MAX_AGE_SECONDS
        self.cache({"A": {"g": ["pop"], "t": boundary + 1},
                    "B": {"g": ["opera"], "t": boundary}})
        self.replies({"genres": ["rock"]})
        expected = {"A": ["pop"], "B": ["rock"]}
        self.assertEqual(self.client.get_artist_genres(["A", "B", "B"]), expected)
        self.assertEqual(self.client.genre_coverage["expired"], 1)
        self.assertEqual(self.http.call_count, 1)
        self.assertTrue(self.http.call_args.args[1].endswith("/artists/B"))
        again = self.authenticated_client()
        again.session.request = self.http
        self.assertEqual(again.get_artist_genres(["B", "A"]), expected)
        self.assertEqual(self.http.call_count, 1)

    def test_expired_opera_is_ignored_even_during_quota_block(self):
        self.cache({"A": {"g": ["opera"], "t": self.now - sc.GENRE_CACHE_MAX_AGE_SECONDS - 1}},
                   blocked=self.now + 60)
        result = self.client._explain_track(song("Mambo No. 5", "A"))
        self.assertFalse(result["is_classical"])
        self.assertEqual(result["artist_genres"], {"A": []})
        self.assertTrue(result["artist_evidence"][0]["expired"])
        self.assertEqual(result["artist_evidence"][0]["state"], "blocked")
        self.assertIn("No conservative text rule matched", " ".join(result["reasons"]))
        self.assertNotIn("opera", sc.GENRE_CACHE_PATH.read_text())
        self.http.assert_not_called()

    def test_expiry_during_lookup_cannot_change_a_fallback_decision(self):
        self.cache({"A": {"g": ["opera"], "t": self.now - sc.GENRE_CACHE_MAX_AGE_SECONDS + 1}})

        def finish_after_expiry(*args, **kwargs):
            self.clock.return_value += 2
            return response({"genres": []})

        self.http.side_effect = finish_after_expiry
        result = self.client._explain_track(song("Mambo No. 5", "A", "B"))
        self.assertFalse(result["is_classical"])
        self.assertEqual(result["artist_evidence"][0]["state"], "expired")
        with self.assertRaisesRegex(ValueError, "expired"):
            self.client.require_complete_classification()
        self.assertEqual(self.http.call_count, 1)

    def test_ordinary_failure_is_not_a_quota_or_permission_to_write(self):
        self.replies(page({"track": song("Cello Suite No. 1, BWV 1007", "A")}), response({}, 403))
        out = self.invoke("create-classical-playlist", status=1)
        self.assertIn("1 failed", out)
        self.assertNotIn("QUOTA_EXCEEDED", out)
        self.assertIsNone(self.client.genre_coverage["stop"])
        self.assertEqual(self.http.call_count, 2)
        self.assertFalse(self.writes())

    def test_typed_absences_invalid_replies_and_failed_request(self):
        cases = {
            "empty": (response({"genres": []}), "empty"),
            "missing": (response({"id": "missing"}), "missing"),
            "unavailable": (response({}, 404), "unavailable"),
            "bad": (response({"genres": "opera"}), "failed"),
            "null": (response({"genres": None}), "failed"),
            "invalid": (response({"genres": ["opera", 3]}), "failed"),
            "wrong": (response({"id": "other", "genres": ["opera"]}), "failed"),
            "json": (response(b"{"), "failed"),
            "error": (response({}, 403), "failed"),
        }
        self.http.side_effect = lambda method, url, **kw: cases[url.split("/")[-1]][0]
        self.assertEqual(self.client.get_artist_genres(list(cases)), {"empty": []})
        for artist, (_, expected) in cases.items():
            self.assertEqual(self.client.genre_evidence[artist].state, expected)
        self.assertEqual(self.http.call_count, len(cases))
        self.assertEqual(self.client.genre_coverage["stop"], None)
        self.assertEqual(set(json.loads(sc.GENRE_CACHE_PATH.read_text())["artists"]), {"empty"})
        self.client.get_artist_genres(["empty", "missing", "unavailable", "error"])
        self.assertEqual(self.http.call_count, len(cases) + 1)
        self.assertTrue(self.http.call_args.args[1].endswith("/error"))

    def test_v1_empty_is_ambiguous_and_corrupt_rows_are_not_evidence(self):
        self.cache({"A": {"g": [], "t": self.now}, "B": {"g": ["rock"], "t": self.now},
                    "C": {"g": "opera", "t": self.now}, "D": {"g": ["opera"], "t": True},
                    "E": None}, version=1)
        self.http.side_effect = lambda *a, **k: response({"genres": []})
        expected = {"A": [], "B": ["rock"], "C": [], "D": [], "E": []}
        self.assertEqual(self.client.get_artist_genres(list(expected)), expected)
        self.assertEqual(self.http.call_count, 4)
        again = self.authenticated_client()
        again.session.request = self.http
        self.assertEqual(again.get_artist_genres(list(expected)), expected)
        self.assertEqual(self.http.call_count, 4)

    def test_credited_genres_and_explanations_use_one_lookup_per_artist(self):
        labels = {"pop": {"genres": ["pop"]}, "featured": {"genres": ["opera"]}, "none": {}}
        self.http.side_effect = lambda method, url, **k: response(labels[url.split("/")[-1]])
        title = "Cello Suite No. 1, BWV 1007"
        pop = self.client._explain_track(song(title, "pop", "none"))
        self.assertFalse(pop["is_classical"])
        self.assertIn("no classical match", " ".join(pop["reasons"]))
        self.assertIn("1 of 2 credits", " ".join(pop["reasons"]))
        self.assertNotIn("catalog number", " ".join(pop["reasons"]))
        duet = self.client._explain_track(song("Duet", "pop", "featured", "none"))
        self.assertTrue(duet["is_classical"])
        self.assertIn("opera", " ".join(duet["reasons"]))
        fallback = self.client._explain_track(song(title, "none"))
        self.assertTrue(fallback["is_classical"])
        self.assertIn("catalog number", " ".join(fallback["reasons"]))
        self.assertEqual(self.http.call_count, 3)

    def test_interruption_saves_completed_results_and_retries_only_unresolved(self):
        self.replies({"genres": ["opera"]}, KeyboardInterrupt())
        with patch.object(sc, "GENRE_FETCH_WORKERS", 1), self.assertRaises(KeyboardInterrupt):
            self.client.get_artist_genres(["A", "B", "C"])
        self.assertEqual(set(json.loads(sc.GENRE_CACHE_PATH.read_text())["artists"]), {"A"})
        again = self.authenticated_client()
        again.session.request = self.http
        self.replies({"genres": ["pop"]}, {"genres": ["pop"]})
        self.assertEqual(again.get_artist_genres(["A", "B", "C"]),
                         {"A": ["opera"], "B": ["pop"], "C": ["pop"]})
        self.assertCountEqual([c.args[1].split("/")[-1] for c in self.http.call_args_list], ["A", "B", "B", "C"])

    def test_rate_limit_recovery_and_retry_ceiling(self):
        self.replies(response({}, 429, **{"Retry-After": "4"}), {"genres": ["pop"]})
        self.assertEqual(self.client.get_artist_genres(["A"]), {"A": ["pop"]})
        self.assertGreaterEqual(self.sleep.call_args.args[0], 4)
        self.assertEqual(self.client.genre_coverage["requests"], 2)
        self.assertIsNone(self.client.genre_coverage["stop"])
        self.sleep.reset_mock()
        self.http.side_effect = lambda *a, **k: response({}, 429, **{"Retry-After": "2"})
        self.assertEqual(self.client.get_artist_genres(["B"]), {})
        self.assertEqual(self.client.genre_coverage["requests"], sc.MAX_RETRIES + 1)
        self.assertEqual(self.sleep.call_count, sc.MAX_RETRIES)
        self.assertEqual(self.client.genre_coverage["stop"], "rate limit")

    def test_concurrent_stop_drains_inflight_and_honors_block_after_restart(self):
        entered = threading.Event()
        ids = ["quota", "active"] + [f"wait{i}" for i in range(30)]

        def send(method, url, **kwargs):
            artist = url.split("/")[-1]
            if artist == "quota":
                self.assertTrue(entered.wait(2))
                return quota(120)
            self.assertEqual(artist, "active")
            entered.set()
            self.assertTrue(self.client._genre_run.stopped.wait(2))
            return response({"genres": ["opera"]})

        self.http.side_effect = send
        self.assertEqual(self.client.get_artist_genres(ids), {"active": ["opera"]})
        self.assertEqual(self.http.call_count, 2)
        self.assertEqual(self.client.genre_coverage["in_flight_at_stop"], 1)
        self.assertEqual(self.client.genre_coverage["states"], {"blocked": 31, "fresh": 1})
        self.assertEqual(self.client.genre_coverage["stop"], "quota")
        self.sleep.assert_not_called()
        cache = json.loads(sc.GENRE_CACHE_PATH.read_text())
        self.assertEqual(cache["blocked_until"], self.now + 120)
        self.assertEqual(cache["artists"], {"active": {"t": self.now, "g": ["opera"]}})
        again = self.authenticated_client()
        again.session.request = self.http
        self.assertEqual(again.get_artist_genres(ids), {"active": ["opera"]})
        self.assertEqual(self.http.call_count, 2)
        self.clock.return_value += 120
        self.http.side_effect = lambda *a, **k: response({"genres": []})
        again.get_artist_genres(ids)
        self.assertEqual(self.http.call_count, 33)
        self.assertEqual(again.genre_coverage["states"], {"empty": 31, "fresh": 1})

    def test_quota_blocks_every_dependent_organizer_and_preview(self):
        commands = ["create-year-range-playlist -s 1985 -e 1985", "create-decade-playlists -d 1980",
                    "create-classical-playlist"]
        for command in commands:
            for flags in [(), ("--dry-run",)]:
                with self.subTest(command=command, flags=flags):
                    self.clock.return_value += 61
                    self.http.reset_mock()
                    self.replies(page({"track": song("Cello Suite No. 1, BWV 1007", "A")}), quota())
                    out = self.invoke(*command.split(), "--backup", *flags, status=1)
                    self.assertIn("QUOTA_EXCEEDED", out)
                    self.assertEqual([c.args[1][len(sc.API_BASE):] for c in self.http.call_args_list],
                                     ["/me/tracks", "/artists/A"])
                    self.assertFalse(self.writes())
                    self.assertFalse(Path("backups").exists())

    def test_read_only_quota_summary_reports_fallback_before_nonzero_exit(self):
        self.replies(page({"track": song("Cello Suite No. 1, BWV 1007", "A")}), quota())
        out = self.invoke("debug-classical-playlist", status=1)
        self.assertIn("Incomplete classification", out)
        self.assertIn("Classical Tracks: 1", out)
        self.assertIn("catalog", out)
        self.assertIn("BWV 1007", out)
        self.assertIn("Incomplete genre", out)
        self.assertEqual(self.http.call_count, 2)

    def test_missing_optional_genre_allows_fallback_and_excludes_other_years_before_lookup(self):
        service = PlaylistService(playlist())
        saved = page({"track": {**song("Symphony No. 5", "A"), "id": "classical",
                                 "uri": "spotify:track:classical"}}, {"track": song("Pop", "A")},
                     {"track": {**song("Other", "excluded"), "album": {"release_date": "2022"}}})

        def send(method, url, **kw):
            if url.endswith("/me/tracks"):
                return response(saved)
            if "/artists/" in url:
                return response({"id": "A"})
            return service(method, url, **kw)

        self.http.side_effect = send
        out = self.invoke("create-year-range-playlist", "-s", "1985", "-e", "1985")
        self.assertIn("1 missing", out)
        self.assertEqual([c.args[1] for c in self.http.call_args_list if "/artists/" in c.args[1]],
                         [sc.API_BASE + "/artists/A"])
        self.assertEqual(service.contents["P"], ["spotify:track:T"])
        self.assertEqual(service.mutations, [("POST", "P")])


class ExportTests(OfflineTest):
    def setUp(self):
        super().setUp()
        old_mask = os.umask(0o022)
        self.addCleanup(os.umask, old_mask)
        self.start(patch.object(data_exporter, "datetime")).now.return_value = datetime(2026, 12, 18, 12)

    def test_same_second_exports_preserve_both_private_files(self):
        for export in (DataExporter.export_to_json, DataExporter.export_tracks_to_csv,
                       DataExporter.export_artists_to_csv):
            with self.subTest(export=export.__name__):
                first = Path(export([track("First")]))
                second = Path(export([track("Second")]))
                self.assertNotEqual(first, second)
                self.assertIn("First", first.read_text())
                self.assertIn("Second", second.read_text())
                if os.name == "posix":
                    self.assertEqual(first.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(second.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(list(Path(".").iterdir())), 6)

    def test_interruption_after_partial_write_and_exclusive_publication(self):
        existing = Path("original.json")
        existing.write_bytes(b"existing")
        for export in (DataExporter.export_to_json, DataExporter.export_tracks_to_csv,
                       DataExporter.export_artists_to_csv):
            with self.assertRaises(FileExistsError):
                export([track("A")], existing)
            with patch("private_files.os.fsync", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                export([track("A")])
            self.assertEqual(existing.read_bytes(), b"existing")
            self.assertEqual(list(Path(".").iterdir()), [existing])

    def test_publication_race_never_replaces_winner(self):
        real_link = os.link

        def publish_other_first(source, dest):
            Path(dest).write_bytes(b"other")
            real_link(source, dest)

        with patch("private_files.os.link", side_effect=publish_other_first), self.assertRaises(FileExistsError):
            DataExporter.export_to_json({"id": "A"}, "race.json")
        self.assertEqual(Path("race.json").read_bytes(), b"other")
        self.assertEqual(list(Path(".").iterdir()), [Path("race.json")])

    def test_personal_exports_select_fields_without_credentials(self):
        sensitive = {"access_token": "private-value", "nested": {"clientSecret": "private-value"},
                     "credentials": {"password": "private-value"}, "refreshToken": "private-value"}
        self.client._profile.update(sensitive, display_name="Visible", unrelated="private-value")
        self.invoke("my-profile", "--export")
        self.replies(page(playlist(**sensitive, owner={"id": "me", **sensitive})),
                     page({"track": track("A", **sensitive, external_urls={
                         "spotify": "https://open.spotify.com/track/A?access_token=private-value"})}))
        self.invoke("my-playlists", "--export")
        self.invoke("my-saved-tracks", "--export")
        DataExporter.export_to_json({"artists": [sensitive], "Authorization": "Bearer private-value"})
        paths = list(Path(".").iterdir())
        self.assertEqual(len(paths), 4)
        for path in paths:
            self.assertNotIn("private-value", path.read_text())
        self.assertTrue(any("Visible" in path.read_text() for path in paths))
        self.assertFalse(self.writes())

    def test_export_and_setup_failures_are_nonzero(self):
        with patch("private_files.os.link", side_effect=OSError("disk full")), \
                patch.object(setup, "check_dependencies"):
            self.assertIn("disk full", self.invoke("my-profile", "--export", status=1))
            self.assertEqual(setup.main(), 1)
        self.assertEqual(list(Path(".").iterdir()), [])

    def test_setup_template_is_private_optional_secret_and_never_replaced(self):
        path = Path(".env")
        with patch.object(setup, "check_dependencies"):
            self.assertEqual(setup.main(), 0)
            self.assertIn("CLIENT_SECRET=\n", path.read_text())
            self.assertIn("REDIRECT_URI=" + sc.DEFAULT_REDIRECT_URI, path.read_text())
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.write_bytes(b"existing synthetic configuration")
            self.assertEqual(setup.main(), 0)
            self.assertEqual(path.read_bytes(), b"existing synthetic configuration")
