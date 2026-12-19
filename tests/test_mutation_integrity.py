"""M1-H. Exercise real request sequencing against changing, offline Spotify state."""

from pathlib import Path
from unittest.mock import patch

from test_playlists import OfflineTest, PlaylistService, cli, page, playlist, read_backup, response, sc, track


YEAR = ("create-year-range-playlist", "-s", "1985", "-e", "1985")
NAME = "Liked Songs 1985"
A = "spotify:track:A"


class SelectionTests(OfflineTest):
    def test_inventory_shift_hides_matching_playlist_or_second_match(self):
        for other_name in ("Other", NAME):
            with self.subTest(other_name=other_name):
                service = PlaylistService(playlist("Q", name=other_name), playlist("X", name="Old"),
                                          playlist("R", name="Third"), playlist("P"))
                reads = []

                def request(method, url, **kwargs):
                    if method == "GET" and url.startswith(sc.API_BASE + "/me/playlists"):
                        offset = 2 if "offset=2" in url else 0
                        if not reads:
                            order = "QXRP"
                        else:
                            order = "PQYR"
                            service.metadata.pop("X", None)
                            service.metadata["Y"] = playlist("Y", name="New")
                        ids = order[offset:offset + 2]
                        reads.append(ids)
                        link = None if offset else sc.API_BASE + "/me/playlists?offset=2"
                        return response(page(*(service.metadata[k] for k in ids), total=4,
                                             offset=offset, next_url=link))
                    return service(method, url, **kwargs)

                self.http.side_effect = request
                output = self.invoke(*YEAR, status=1)
                self.assertIn("Incomplete", output)
                self.assertEqual(reads, ["QX", "YR", "PQ", "YR"])
                self.assertFalse(service.mutations)
                self.assertEqual(service.contents["Q"], [])
                self.assertEqual(service.contents["P"], [])

    def test_stable_absence_must_be_confirmed_even_in_preview(self):
        for flags in ((), ("--dry-run",)):
            with self.subTest(flags=flags):
                self.replies(page({"track": track("A")}), page(), page(playlist()))
                self.invoke(*YEAR, *flags, status=1)
                self.assertFalse(self.writes())

    def test_followed_playlists_reordered_without_changing_absence(self):
        x, y = [playlist(pid, name="Other", owner={"id": "friend"}) for pid in "XY"]
        self.replies(page({"track": track("A")}), page(x, y), page(y, x))
        self.assertIn("inventory changed", self.invoke(*YEAR, status=1))
        self.assertFalse(self.writes())

    def test_second_match_after_creation_blocks_population(self):
        service = PlaylistService()

        def request(method, url, **kwargs):
            reply = service(method, url, **kwargs)
            if method == "POST" and url.endswith("/me/playlists"):
                service.metadata["P"] = playlist()
                service.contents["P"] = []
            return reply

        self.http.side_effect = request
        with patch.object(cli, "report_write", wraps=cli.report_write) as report:
            output = self.invoke(*YEAR, status=1)
        result = report.call_args.args[0]
        self.assertIn("population incomplete", output)
        self.assertEqual(result["creation"]["acknowledged"], 1)
        self.assertEqual(result["not_attempted"], 1)
        self.assertEqual(service.mutations, [("create", "new")])
        self.assertEqual(service.contents, {"new": [], "P": []})

    def test_decade_refreshes_selection_and_preserves_completed_year(self):
        for ambiguous in (False, True):
            with self.subTest(ambiguous=ambiguous):
                service = PlaylistService(playlist("T", name="Liked Songs 1980"))

                def request(method, url, **kwargs):
                    if url.endswith("/me/tracks"):
                        return response(page(*({"track": track(k, album={"release_date": year})}
                                               for k, year in (("A", "1980"), ("B", "1981")))))
                    reply = service(method, url, **kwargs)
                    if method == "POST" and url.endswith("/T/items"):
                        for pid in ("PQ" if ambiguous else "P"):
                            service.metadata[pid] = playlist(pid, name="Liked Songs 1981")
                            service.contents[pid] = []
                    return reply

                self.http.side_effect = request
                output = self.invoke("create-decade-playlists", "-d", "1980", status=int(ambiguous))
                self.assertEqual(service.contents["T"], [A])
                self.assertNotIn("new", service.metadata)
                if ambiguous:
                    self.assertIn("Completed years: 1980. Stopped at 1981", output)
                    self.assertEqual(service.mutations, [("POST", "T")])
                else:
                    self.assertEqual(service.contents["P"], ["spotify:track:B"])
                    self.assertEqual(service.mutations, [("POST", "T"), ("POST", "P")])

    def test_duplicate_name_appears_after_backup_or_first_batch(self):
        for moment in ("backup", "batch"):
            with self.subTest(moment=moment):
                service = PlaylistService(playlist())

                def collide():
                    service.metadata["Q"] = playlist("Q")
                    service.contents["Q"] = []

                def request(method, url, **kwargs):
                    reply = service(method, url, **kwargs)
                    if method == "POST" and moment == "batch":
                        collide()
                    return reply

                publish = sc.write_backup

                def backup(*args):
                    path = publish(*args)
                    if moment == "backup":
                        collide()
                    return path

                self.http.side_effect = request
                with patch.object(sc, "write_backup", side_effect=backup):
                    result = self.client.upsert_playlist_with_tracks(
                        NAME, [track(str(i)) for i in range(101)], backup=moment == "backup")
                count = 0 if moment == "backup" else 100
                self.assertTrue(result["errors"])
                self.assertEqual((result["acknowledged"], result["not_attempted"]), (count, 101 - count))
                self.assertEqual(len(service.contents["P"]), count)
                self.assertEqual(service.contents["Q"], [])

    def test_rejected_create_rechecks_absence_before_retry(self):
        service = PlaylistService()

        def request(method, url, **kwargs):
            if method == "POST" and not service.metadata:
                service.metadata["P"] = playlist()
                service.contents["P"] = []
                return response({}, 429, **{"Retry-After": "1"})
            return service(method, url, **kwargs)

        self.http.side_effect = request
        self.invoke(*YEAR, status=1)
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(service.contents, {"P": []})


class SnapshotTests(OfflineTest):
    def test_original_expectation_survives_requested_backup(self):
        for backup in (False, True):
            with self.subTest(backup=backup):
                service = PlaylistService(playlist(snapshot_id="changed"))
                self.http.side_effect = service
                result = self.client.add_tracks_to_playlist("P", [A], expected=playlist(), backup=backup)
                self.assertTrue(result["errors"])
                self.assertEqual(result["not_attempted"], 1)
                self.assertFalse(service.mutations)
                self.assertFalse(Path("backups").exists())

    def test_change_during_backup_read_stops_before_publication(self):
        service = PlaylistService(playlist())

        def request(method, url, **kwargs):
            reply = service(method, url, **kwargs)
            if url.endswith("/P/items") and method == "GET":
                service.metadata["P"]["snapshot_id"] = "changed"
            return reply

        self.http.side_effect = request
        result = self.client.add_tracks_to_playlist("P", [A], expected=playlist(), backup=True)
        self.assertEqual(result["not_attempted"], 1)
        self.assertTrue(result["errors"])
        self.assertFalse(service.mutations)
        self.assertFalse(Path("backups").exists())

    def test_acknowledged_snapshots_advance_through_three_batches(self):
        service = PlaylistService(playlist())
        self.http.side_effect = service
        tracks = [track(str(i)) for i in range(201)]
        result = self.client.upsert_playlist_with_tracks(NAME, tracks, backup=True)
        self.assertEqual(result["errors"], [])
        self.assertEqual((result["acknowledged"], result["not_attempted"]), (201, 0))
        self.assertEqual(result["snapshot_id"], "revision-3")
        self.assertEqual([len(c.kwargs["json"]["uris"]) for c in self.writes()], [100, 100, 1])
        self.assertEqual(service.contents["P"], [t["uri"] for t in tracks])


class IdentityTests(OfflineTest):
    def entries(self, *rows):
        service = PlaylistService(playlist())

        def request(method, url, **kwargs):
            if method == "GET" and url.endswith("/P/items"):
                return response(page(*rows))
            return service(method, url, **kwargs)

        self.http.side_effect = request
        return service

    def test_uri_only_occurrences_survive_three_unchanged_runs(self):
        service = self.entries({"item": {"uri": A}}, None, {"item": {"uri": A, "id": None}},
                               {"item": {"is_local": True}}, {"item": {"uri": "spotify:episode:A"}})
        original = [A, None, A, "local", "spotify:episode:A"]
        service.contents["P"] = list(original)
        for flags in ((), ("--backup",), ()):
            self.assertIn("1 already present", self.invoke(*YEAR, *flags))
        self.assertEqual(service.contents["P"], original)
        self.assertFalse(self.writes())
        self.assertFalse(Path("backups").exists())

    def test_episode_is_not_a_track_even_with_the_same_id(self):
        service = self.entries({"item": {"uri": "spotify:episode:A", "id": "A"}})
        self.assertIn("1 proposed additions", self.invoke(*YEAR, "--dry-run"))
        self.invoke(*YEAR)
        self.assertEqual(service.contents["P"], [A])

    def test_track_reader_uses_mixed_playlist_identity(self):
        rows = [{"item": {"uri": A}}, {"item": {"uri": "spotify:episode:A"}},
                None, {"item": {"type": "track", "id": "A"}}]
        self.entries(*rows)
        self.assertEqual(self.client.get_playlist_tracks("P"), [rows[0]["item"], rows[3]["item"]])
        self.entries({"item": {"id": "B", "uri": A}})
        with self.assertRaises(ValueError):
            self.client.get_playlist_tracks("P")

    def test_mixed_slots_with_new_addition_preserve_backup_order(self):
        episode = "spotify:episode:A"
        rows = [{"item": {"uri": A}}, None, {"item": {"uri": A}},
                {"item": {"is_local": True}}, {"item": {"uri": episode}}]
        service = self.entries(*rows)
        original = [A, None, A, "local", episode]
        service.contents["P"] = list(original)
        result = self.client.upsert_playlist_with_tracks(NAME, [track("A"), track("B")], backup=True)
        self.assertFalse(result["errors"])
        self.assertEqual((result["already_present"], result["acknowledged"]), (1, 1))
        self.assertEqual(service.contents["P"], original + ["spotify:track:B"])
        self.assertEqual(read_backup(Path(result["backup_path"]))[1:], ([A, A, episode], 2))

    def test_direct_requested_backup_checks_identity_in_preview_and_execution(self):
        service = self.entries({"item": {"id": "B", "uri": A}})
        for flags in (("--dry-run",), ()):
            self.assertIn("Conflicting", self.invoke("add-to-playlist", "-p", "P", "-t", A,
                                                     "--backup", *flags, status=1))
        self.assertFalse(service.mutations)
        self.assertFalse(Path("backups").exists())

    def test_ambiguous_or_conflicting_membership_never_allows_organizer_writes(self):
        for item in ({"id": "B", "uri": A}, {"type": "episode", "uri": A},
                     {"id": "B"}, {"name": "No identity"}, {"uri": "spotify:track:"},
                     {"id": "A", "type": "track", "is_local": "false"}):
            for flags in ((), ("--backup",), ("--dry-run",), ("--dry-run", "--backup")):
                with self.subTest(item=item, flags=flags):
                    service = self.entries({"item": item})
                    self.invoke(*YEAR, *flags, status=1)
                    self.assertFalse(service.mutations)
                    self.assertFalse(Path("backups").exists())

    def test_source_uri_only_and_contradictory_input(self):
        service = self.entries()
        source = track("A")
        del source["id"]
        result = self.client.upsert_playlist_with_tracks(NAME, [source], dry_run=True)
        self.assertEqual(result["planned_uris"], [A])
        self.assertEqual(result["preview_tracks"], [source])
        result = self.client.upsert_playlist_with_tracks(NAME, [track("B", uri=A)])
        self.assertTrue(result["errors"])
        self.assertFalse(service.mutations)


class LibraryTests(OfflineTest):
    def test_batch_does_not_split_a_string_into_individual_ids(self):
        for method in (self.client.save_tracks, self.client.remove_saved_tracks):
            with self.assertRaises(ValueError):
                method("ABC")
        self.http.assert_not_called()

    def test_invalid_targets_rejected_before_authentication_or_any_batch(self):
        with patch.object(self.client, "_get_auth_header", wraps=self.client._get_auth_header) as auth:
            for bad in ("A,spotify:track:B", "A%2Cspotify%3Atrack%3AB", "spotify:track:A",
                        " A", "A ", "A\n", "A/B", "", True, 123, None, ["A"]):
                for method in (self.client.save_track, self.client.remove_saved_track,
                               self.client.save_tracks, self.client.remove_saved_tracks):
                    batch = method.__name__.endswith("tracks")
                    with self.subTest(method=method.__name__, bad=bad):
                        result = method([str(i) for i in range(40)] + [bad] if batch else bad)
                        self.assertTrue(result["errors"])
                        self.assertEqual(result["total"], 41 if batch else 1)
                        self.assertEqual(result["not_attempted"], result["total"])
                        auth.assert_not_called()
                        self.http.assert_not_called()

    def test_valid_targets_have_exact_counts_and_serialization(self):
        targets = [str(i) for i in range(41)]
        library = set()

        def request(method, url, *, params, **kwargs):
            self.assertTrue(url.endswith("/me/library"))
            values = params["uris"].split(",")
            (library.update if method == "PUT" else library.difference_update)(values)
            return response(b"", 200)

        self.http.side_effect = request
        for method in (self.client.save_tracks, self.client.remove_saved_tracks):
            self.http.reset_mock()
            result = method(targets)
            self.assertEqual(result["errors"], [])
            self.assertEqual((result["total"], result["acknowledged"]), (41, 41))
            submitted = [c.kwargs["params"]["uris"].split(",") for c in self.writes()]
            self.assertEqual([len(b) for b in submitted], [40, 1])
            self.assertEqual(submitted[0] + submitted[1], ["spotify:track:" + t for t in targets])
            self.assertEqual(len(library), 41 if method == self.client.save_tracks else 0)
