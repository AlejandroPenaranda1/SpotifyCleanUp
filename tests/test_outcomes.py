"""M1-D. Keep service state, HTTP submissions and user-visible outcomes independent."""

from pathlib import Path
from unittest.mock import patch

import requests

from test_playlists import (OfflineTest, PlaylistService, cli, page, playlist, response,
                            sc, track, write_backup)


class OutcomeTests(OfflineTest):
    def assert_counts(self, result, acknowledged, rejected, uncertain, not_attempted):
        counts = (acknowledged, rejected, uncertain, not_attempted)
        self.assertEqual(tuple(result[k] for k in ("acknowledged", "rejected", "uncertain", "not_attempted")),
                         counts)
        self.assertEqual(result["total"], sum(counts))

    def append(self, service, count, status):
        self.http.reset_mock()
        self.http.side_effect = service
        uris = [f"spotify:track:{n}" for n in range(count)]
        with patch.object(cli, "report_write", wraps=cli.report_write) as report:
            out = self.invoke("add-to-playlist", "-p", "P", "-t", ",".join(uris), status=status)
        report.assert_called_once()
        return uris, report.call_args.args[0], out

    def test_interrupted_second_batch(self):
        for fault, counts, length, submissions in [
            ("lost", (100, 0, 100, 1), 200, 2),
            ("rejected", (100, 100, 0, 1), 100, 2),
            ("quota", (100, 100, 0, 1), 100, 2),
            ("cancel", (100, 0, 0, 101), 100, 1),
            ("interrupt before", (100, 0, 0, 101), 100, 1),
            ("interrupt during", (100, 0, 100, 1), 200, 2),
            ("external", (100, 0, 0, 101), 100, 1),
        ]:
            with self.subTest(fault=fault):
                fake = PlaylistService(playlist())
                if fault == "external":
                    fake.after_batch = {"snapshot_id": "external"}

                def send(method, url, **kwargs):
                    if len(fake.mutations) == 1:
                        if method == "GET":
                            if fault == "cancel":
                                raise sc.SpotifyAuthError("Login cancelled.")
                            if fault == "interrupt before":
                                raise KeyboardInterrupt
                        elif fault == "rejected":
                            return response({"error": {"message": "sensitive"}}, 403)
                        elif fault == "quota":
                            return response({"error": {"reason": "QUOTA_EXCEEDED"}}, 429)
                        elif fault == "lost":
                            fake.lost_reply = "/playlists/P/items"
                        elif fault == "interrupt during":
                            fake(method, url, **kwargs)
                            raise KeyboardInterrupt
                    return fake(method, url, **kwargs)

                uris, result, out = self.append(send, 201, 1)
                self.assert_counts(result, *counts)
                self.assertEqual(len(self.writes()), submissions)
                self.assertEqual(fake.contents["P"], uris[:length])
                self.assertIn(f"100 acknowledged · {counts[1]} rejected · {counts[2]} uncertain · "
                              f"{counts[3]} not attempted", out)
                if fault == "lost":
                    self.assertIn("1–100 acknowledged · 101–200 uncertain · 201 not attempted", out)
                self.assertNotIn("sensitive", out)
                self.assertTrue(result["errors"])

    def test_malformed_success_or_ambiguous_status_after_mutation(self):
        for reply in [response(b"{"), response(b""), response(True), response([]), response(None),
                      response({}), response({"snapshot_id": True}), response({"snapshot_id": " "}),
                      response({"snapshot_id": 1}), response({}, 408), response({}, 502),
                      response({"snapshot_id": "looks-valid"}, 202), response({}, 307)]:
            with self.subTest(status=reply.status_code, content=reply.content):
                fake = PlaylistService(playlist())

                def send(method, url, **kwargs):
                    result = fake(method, url, **kwargs)
                    return result if method == "GET" else reply

                uris, result, out = self.append(send, 101, 1)
                self.assert_counts(result, 0, 0, 100, 1)
                self.assertEqual(fake.contents["P"], uris[:100])
                self.assertEqual(len(self.writes()), 1)
                self.assertFalse(self.writes()[0].kwargs["allow_redirects"])
                self.assertIn("100 uncertain", out)

    def test_valid_ack_is_not_membership_verification(self):
        fake = PlaylistService(playlist())

        def unchanged(method, url, **kwargs):
            if method == "POST":
                return response({"snapshot_id": "v2"}, 201)
            return fake(method, url, **kwargs)

        _, result, out = self.append(unchanged, 1, 0)
        self.assert_counts(result, 1, 0, 0, 0)
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(fake.contents["P"], [])
        self.assertIn("Membership has not been independently verified", out)
        self.assertNotIn("Added", out)

    def test_removal_reply_lost_after_change(self):
        fake = PlaylistService(playlist())
        self.http.side_effect = fake
        uris = [f"spotify:track:{i}" for i in range(101)]
        fake.contents["P"] = uris.copy()
        fake.lost_reply = "/playlists/P/items"
        result = self.client.remove_tracks_from_playlist("P", uris)
        self.assert_counts(result, 0, 0, 100, 1)
        self.assertEqual(fake.contents["P"], uris[100:])
        self.assertEqual(len(self.writes()), 1)

    def test_library_interruptions_preserve_first_batch_and_stop(self):
        ids = [str(n) for n in range(81)]
        uris = [f"spotify:track:{i}" for i in ids]
        for method in ("PUT", "DELETE"):
            for failure in ("timeout", "server", "invalid", "rejection"):
                with self.subTest(method=method, failure=failure):
                    self.http.reset_mock()
                    library = set() if method == "PUT" else set(uris)

                    def send(verb, url, *, params, **kwargs):
                        self.assertEqual(verb, method)
                        self.assertTrue(url.endswith("/me/library"))
                        second = len(self.writes()) == 2
                        if second and failure == "rejection":
                            return response({}, 403)
                        batch = params["uris"].split(",")
                        if verb == "PUT":
                            library.update(batch)
                        else:
                            library.difference_update(batch)
                        if not second:
                            return response(b"", 204)
                        if failure == "timeout":
                            raise requests.Timeout("sensitive")
                        if failure == "server":
                            return response({}, 503)
                        return response({"snapshot_id": "unrelated"})

                    self.http.side_effect = send
                    change = self.client.save_tracks if method == "PUT" else self.client.remove_saved_tracks
                    result = change(ids)
                    rejected = failure == "rejection"
                    self.assert_counts(result, 40, 40 if rejected else 0, 0 if rejected else 40, 1)
                    self.assertEqual(len(self.writes()), 2)
                    end = 40 if rejected else 80
                    self.assertEqual(library, set(uris[:end] if method == "PUT" else uris[end:]))
                    self.assertNotIn("sensitive", str(result))

    def test_safe_read_and_explicit_rejection_retries(self):
        self.replies(requests.Timeout(), response({}, 502), playlist(),
                     response({}, 429), playlist(), {"snapshot_id": "v2"})
        result = self.client.add_tracks_to_playlist("P", ["spotify:track:T"])
        self.assert_counts(result, 1, 0, 0, 0)
        self.assertEqual([c.args[0] for c in self.http.call_args_list],
                         ["GET", "GET", "GET", "POST", "GET", "POST"])

    def test_creation_and_population_are_separate_for_organize_and_restore(self):
        backup = write_backup(playlist(), [{"item": track("A")}, None])
        for command in [("restore-playlist", str(backup)),
                        ("create-year-range-playlist", "-s", "1985", "-e", "1985")]:
            with self.subTest(command=command):
                fake = PlaylistService(playlist(name="Original"))
                fake.lost_reply = "/playlists/new/items"
                self.http.side_effect = fake
                with patch.object(cli, "report_write", wraps=cli.report_write) as report:
                    out = self.invoke(*command, status=1)
                result = report.call_args.args[0]
                self.assert_counts(result["creation"], 1, 0, 0, 0)
                self.assert_counts(result, 0, 0, 1, 0)
                self.assertEqual(result["skipped"], int(command[0] == "restore-playlist"))
                self.assertIn("Destination ID · new", out)
                self.assertIn("may already exist", out)
                self.assertIn("population incomplete", out)
                self.assertIn("1 uncertain", out)
                self.assertEqual(fake.mutations, [("create", "new"), ("POST", "new")])
                self.assertEqual(fake.contents, {"P": [], "new": ["spotify:track:A"]})

    def test_malformed_create_stops_population(self):
        for invalid in [{"snapshot_id": True}, {"id": None}, {"owner": []}, {"public": 0}]:
            with self.subTest(invalid=invalid):
                fake = PlaylistService()
                fake.create_override = invalid
                self.http.side_effect = fake
                result = self.client.create_playlist_with_tracks("Demo", [track("A"), None])
                self.assert_counts(result["creation"], 0, 0, 1, 0)
                self.assert_counts(result, 0, 0, 0, 1)
                self.assertEqual(result["skipped"], 1)
                self.assertEqual(fake.contents["new"], [])
                self.assertEqual(fake.mutations, [("create", "new")])

    def test_decade_lists_completed_interrupted_and_unstarted_years(self):
        fake = PlaylistService(*(playlist(str(y), name=f"Liked Songs {y}") for y in range(1984, 1987)))
        fake.lost_reply = "/playlists/1985/items"

        def send(method, url, **kwargs):
            if url.endswith("/me/tracks"):
                return response(page(*({"track": track(str(y), album={"release_date": str(y)})}
                                       for y in range(1984, 1987))))
            return fake(method, url, **kwargs)

        self.http.side_effect = send
        out = self.invoke("create-decade-playlists", "-d", "1980", status=1)
        self.assertIn("Completed years: 1984. Stopped at 1985. Years not started: 1986", out)
        self.assertIn("1 acknowledged", out)
        self.assertIn("1 uncertain", out)
        self.assertEqual(fake.mutations, [("POST", "1984"), ("POST", "1985")])
        self.assertEqual(fake.contents, {"1984": ["spotify:track:1984"], "1985": ["spotify:track:1985"],
                                         "1986": []})

    def test_unchanged_organizer_and_empty_selection_are_successful(self):
        fake = PlaylistService(playlist())
        fake.contents["P"] = ["spotify:track:A"]
        self.http.side_effect = fake
        result = self.client.upsert_playlist_with_tracks(playlist()["name"], [track("A"), track("A"), None])
        self.assert_counts(result, 0, 0, 0, 0)
        self.assertEqual((result["already_present"], result["duplicates"], result["skipped"]), (1, 1, 1))
        for year in ("1985", "1990"):
            out = self.invoke("create-year-range-playlist", "-s", year, "-e", year, "--backup")
            self.assertIn("No changes", out)
        self.assertEqual(fake.mutations, [])
        self.assertFalse(Path("backups").exists())

    def test_interruption_between_years_preserves_earlier_report(self):
        songs = {y: [track(str(y))] for y in range(1984, 1987)}
        fake = PlaylistService(playlist(name="Liked Songs 1984"))
        self.http.side_effect = fake
        organize = self.client.upsert_playlist_with_tracks

        def stop(name, *args, **kwargs):
            if name == "Liked Songs 1985":
                raise KeyboardInterrupt
            return organize(name, *args, **kwargs)

        with patch.object(self.client, "_tracks_for_years", return_value=songs), \
                patch.object(self.client, "upsert_playlist_with_tracks", side_effect=stop):
            out = self.invoke("create-decade-playlists", "-d", "1980", status=1)
        self.assertIn("1984 (1 acknowledged). Stopped at 1985", out)
        self.assertIn("Years not started: 1986", out)
        self.assertEqual(fake.contents, {"P": ["spotify:track:1984"]})
        self.assertEqual(fake.mutations, [("POST", "P")])

    def test_legacy_read_and_export_failures_are_nonzero_and_redacted(self):
        commands = ["my-playlists", "my-saved-tracks", "my-top-tracks", "analyze-saved-tracks",
                    "debug-classical -t T", "debug-classical-playlist", "debug-saved-track -t T",
                    "decade-breakdown", "search-artist -n A", "search-tracks -q T"]
        with patch.object(cli, "SpotifyClient", return_value=self.client):
            for command in commands:
                with self.subTest(command=command):
                    self.replies(response({"error": {"message": "sensitive"}}, 403))
                    out = self.invoke(*command.split(), status=1)
                    self.assertIn("403", out)
                    self.assertNotIn("sensitive", out)
            self.replies({})
            self.assertIn("Incomplete search", self.invoke("search-tracks", "-q", "T", status=1))
        with patch.object(self.client, "get_current_user_profile", side_effect=RuntimeError("sensitive")):
            self.assertNotIn("sensitive", self.invoke("my-profile", status=1))
        with patch.object(cli.DataExporter, "export_to_json", side_effect=OSError("disk full")):
            self.assertIn("disk full", self.invoke("my-profile", "--export", status=1))
        with patch.object(cli.DataExporter, "export_tracks_to_csv", side_effect=OSError("disk full")):
            self.replies(page(track("A")))
            self.assertIn("disk full", self.invoke("my-top-tracks", "--export", status=1))
        self.assertFalse(self.writes())
