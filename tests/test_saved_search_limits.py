"""M1-K. Exercise saved-entry integrity, catalog pagination and limit validation offline."""

import csv
from pathlib import Path
from unittest.mock import patch

from test_playlists import OfflineTest, PlaylistService, cli, page, playlist, response, sc, track


YEAR = ("create-year-range-playlist", "-s", "1985", "-e", "1985")
DECADE = ("create-decade-playlists", "-d", "1980")
CLASSICAL = ("create-classical-playlist",)
SEARCH = ("search-tracks", "-q", "test", "--export")
VARIANTS = ((), ("--backup",), ("--dry-run",), ("--dry-run", "--backup"))


class SavedEntryTests(OfflineTest):
    def service(self, command, existing, *pages):
        name = "My Classical Collection" if command == CLASSICAL else "Liked Songs 1985"
        service = PlaylistService(playlist(name=name)) if existing else PlaylistService()
        replies = iter(pages)

        def request(method, url, **kwargs):
            if url.startswith(sc.API_BASE + "/me/tracks"):
                return response(next(replies))
            if "/artists/" in url:
                return response({"genres": []})
            return service(method, url, **kwargs)

        self.http.reset_mock()
        self.http.side_effect = request
        return service

    def test_conflicting_source_blocks_every_organizer_before_classification(self):
        for command in (YEAR, DECADE, CLASSICAL):
            name = "Symphony No. 5" if command == CLASSICAL else "Dance"
            item = track("X", name=name)
            for bad in ({"item": item, "track": track("A")}, {"track": item, "is_local": True}):
                for existing in (False, True):
                    for flags in VARIANTS:
                        with self.subTest(command=command, bad=bad, existing=existing, flags=flags):
                            service = self.service(command, existing, page(bad))
                            with patch.object(self.client, "classify_tracks",
                                              wraps=self.client.classify_tracks) as classify, \
                                    patch.object(sc, "write_backup") as backup:
                                output = self.invoke(*command, *flags, status=1)
                            self.assertIn("Liked Songs", output)
                            classify.assert_not_called()
                            backup.assert_not_called()
                            self.assertEqual(self.http.call_count, 1)
                            self.assertFalse(service.mutations)
                            self.assertEqual(service.contents, {"P": []} if existing else {})

    def test_final_page_conflict_blocks_earlier_year_even_outside_requested_range(self):
        link = sc.API_BASE + "/me/tracks?offset=1"
        first = page({"track": track("A", artists=[{"id": "T", "name": "Artist"}])},
                     total=2, next_url=link)
        for command in (YEAR, DECADE, CLASSICAL):
            for flags in VARIANTS:
                with self.subTest(command=command, flags=flags):
                    invalid = track("B", uri="spotify:track:C", album={"release_date": "2023"})
                    service = self.service(command, True, first, page({"track": invalid}, total=2, offset=1))
                    with patch.object(self.client, "classify_tracks", wraps=self.client.classify_tracks) as spy:
                        out = self.invoke(*command, *flags, status=1)
                    self.assertIn("#2", out)
                    spy.assert_not_called()
                    self.assertEqual([c.args[1] for c in self.http.call_args_list],
                                     [sc.API_BASE + "/me/tracks", link])
                    self.assertFalse(service.mutations)
                    self.assertFalse(Path("backups").exists())

    def test_invalid_type_flags_and_null_conflicts_also_block_saved_reads(self):
        for row in ({"track": track("A"), "item": None}, {"track": track("A", is_local="false")},
                    {"track": track("A", is_local=False), "is_local": True},
                    {"track": {"type": "episode"}}, {"item": {"uri": "spotify:episode:E"}},
                    {"track": {"type": "episode", "id": "E"}},
                    {"track": {"id": "A", "is_local": True}}, {"track": None, "is_local": "false"},
                    {"track": track("A", type="episode")}, {"track": track("A", uri="bad")}):
            for read in (self.client.get_all_user_saved_tracks, self.client.get_user_saved_tracks,
                         self.client.find_unavailable):
                with self.subTest(row=row, read=read.__name__):
                    self.replies(page(row))
                    with self.assertRaisesRegex(ValueError, "Liked Songs"):
                        read()
        self.assertFalse(self.writes())

    def test_consistent_legacy_and_current_shapes_repeat_without_mutations(self):
        for command in (YEAR, DECADE, CLASSICAL):
            title = "Symphony No. 5" if command == CLASSICAL else "Dance"
            song = track("A", name=title)
            for row in ({"track": song}, {"item": song}, {"track": song, "item": song.copy()},
                        {"track": {"id": "A"}, "item": {**song, "type": "track"}},
                        {"track": {**song, "uri": None}}, {"item": {**song, "id": None}}):
                with self.subTest(command=command, row=row):
                    values = page(row, None, {"track": None}, {"track": {"name": "Unresolved"}},
                                  {"is_local": True, "track": {"name": "Local", "type": "track",
                                                              "uri": "spotify:local:A:B:C:12"}})
                    service = self.service(command, True, values, values, values)
                    self.assertIn("1 proposed additions", self.invoke(*command, "--dry-run", "--backup"))
                    self.assertFalse(service.mutations)
                    self.invoke(*command)
                    self.assertIn("No changes", self.invoke(*command, "--backup"))
                    self.assertEqual(service.contents, {"P": ["spotify:track:A"]})
                    self.assertEqual(service.mutations, [("POST", "P")])
                    self.assertFalse(Path("backups").exists())

    def test_wrapper_local_flag_survives_extraction_and_missing_slots_stay_in_scan(self):
        local = {"is_local": True, "track": {"name": "Local", "uri": "spotify:local:A:B:C:12",
                                             "album": {"release_date": "1985"}}}
        rows = page(None, {"item": None}, local, {"track": {"name": "Unknown"}})
        self.replies(rows, rows)
        tracks = self.client.get_all_user_saved_tracks()
        self.assertIs(tracks[0].get("is_local"), True)
        count, issues = self.client.find_unavailable()
        self.assertEqual(count, 4)
        self.assertEqual([r["issue"] for r in issues], ["placeholder", "placeholder", "local", "unknown"])
        self.assertFalse(self.writes())


def link(offset, **options):
    return sc.API_BASE + "/search?offset=" + str(offset) + "".join(
        f"&{key}={value}" for key, value in options.items())


class SearchPageTests(OfflineTest):
    def setUp(self):
        super().setUp()
        self.start(patch.object(cli, "SpotifyClient", return_value=self.client))

    def test_null_slot_in_first_page_does_not_truncate_export(self):
        tracks = [track(str(i)) for i in range(14)]
        tracks[6] = None
        self.replies({"tracks": page(*tracks[:10], total=14, next_url=link(10, limit=10))},
                     {"tracks": page(*tracks[10:], total=14, offset=10)})
        self.invoke(*SEARCH, "--limit", "12")
        with next(Path().glob("*.csv")).open(newline="") as stream:
            ids = [row["track_id"] for row in csv.DictReader(stream)]
        self.assertEqual(ids, [str(i) for i in range(13) if i != 6])
        self.assertEqual([call.kwargs["params"]["offset"] for call in self.http.call_args_list], [0, 10])

    def test_all_null_page_overlap_and_exhaustion_preserve_unique_order(self):
        self.replies({"tracks": page(None, None, total=7, next_url=link(2))},
                     {"tracks": page(track("X"), track("Y"), None, total=7, offset=2, next_url=link(5))},
                     {"tracks": page(track("Y"), track("Z"), total=7, offset=5)})
        out = self.invoke(*SEARCH, "--limit", "8")
        self.assertIn("Found 3 tracks", out)
        with next(Path().glob("*.csv")).open(newline="") as stream:
            self.assertEqual([row["track_id"] for row in csv.DictReader(stream)], ["X", "Y", "Z"])
        self.assertEqual([c.kwargs["params"]["offset"] for c in self.http.call_args_list], [0, 2, 5])

    def test_artist_search_uses_the_same_continuation_rules(self):
        self.replies({"artists": page(None, total=2, next_url=link(1, type="artist", q="test"))},
                     {"artists": page({"id": "A"}, offset=1, total=2)})
        self.assertEqual(self.client.search_artist("test"), {"id": "A"})
        self.assertEqual(self.http.call_count, 2)

    def test_bad_pages_never_publish_partial_exports(self):
        first = {"tracks": page(track("A"), total=3, next_url=link(1))}
        for second in (page(track("B"), offset=1, total=3, next_url=link(1)),
                       page(track("B"), offset=1, total=3, next_url=link(3)),
                       page(track("B"), offset=1, total=3, next_url=link(2, limit=0)),
                       page(track("B"), offset=1, total=3, next_url=link(2, type="artist")),
                       page(track("B"), offset=1, total=3, next_url=link(2, q="other")),
                       page(track("B"), offset=1, total=3, next_url="https://example.test/?offset=2"),
                       page(track("B"), offset=1, total=3, next_url=link(2) + "&offset=2"),
                       page(track("B"), offset=1, total=3),
                       page(track("B"), offset=1, total=2),
                       page(track("B"), track("C"), offset=True, total=3),
                       page(track("B"), track("C"), offset=0, total=3),
                       page({"id": True}, None, offset=1, total=3),
                       page(total=3, offset=1, next_url=link(1)), {"items": []}, None):
            with self.subTest(second=second):
                self.http.reset_mock()
                self.replies(first, {"tracks": second})
                self.invoke(*SEARCH, status=1)
                self.assertEqual(self.http.call_count, 2)
                self.assertFalse(list(Path().glob("*.csv")))

    def test_failed_continuation_and_offset_ceiling_are_incomplete(self):
        first = {"tracks": page(track("A"), total=2, next_url=link(1))}
        self.replies(first, response({}, 403))
        self.invoke(*SEARCH, status=1)
        self.assertEqual(self.http.call_count, 2)
        self.replies(first)
        with patch.object(sc, "SEARCH_MAX_OFFSET", 0):
            self.invoke(*SEARCH, status=1)
        self.assertFalse(list(Path().glob("*.csv")))

    def test_stop_after_requested_usable_count(self):
        self.replies({"tracks": page(track("A"), total=2, next_url=link(1))})
        self.assertEqual(self.client.search_tracks("test", 1), [track("A")])
        self.assertEqual(self.http.call_count, 1)

    def test_inconsistent_metadata_even_on_a_full_first_page(self):
        complete = page(track("A"))
        for values in ({"offset": False}, {"total": True}, {"limit": 0}, {"limit": 11},
                       {"total": 0}, {"total": 2}, {"next": link(1)}, {"items": [{"id": []}]},
                       {"items": [track("A", type="episode")]}):
            with self.subTest(values=values):
                self.replies({"tracks": {**complete, **values}})
                self.invoke(*SEARCH, "--limit", "1", status=1)
                self.assertFalse(list(Path().glob("*.csv")))


class ResultLimitTests(OfflineTest):
    def test_invalid_cli_limits_stop_before_login_or_export(self):
        commands = [("search-tracks", "-q", "test"), ("my-playlists",), ("my-saved-tracks",),
                    ("my-top-tracks",)]
        with patch.object(cli, "SpotifyClient", return_value=self.client) as catalog:
            for command in commands:
                for limit in ("0", "-1", "true", "1.5", "none"):
                    with self.subTest(command=command, limit=limit):
                        self.invoke(*command, "--limit", limit, "--export", status=2)
                        catalog.assert_not_called()
                        self.personal.assert_not_called()
                        self.http.assert_not_called()
                        self.assertFalse(list(Path().iterdir()))

    def test_invalid_client_limits_never_request_credentials(self):
        methods = [(self.client.search_tracks, ("test",)), (self.client.get_artist_albums, ("A",)),
                   (self.client.get_user_playlists, ()), (self.client.get_user_saved_tracks, ()),
                   (self.client.get_user_top_tracks, ()), (self.client.get_user_recently_played, ())]
        with patch.object(self.client, "_get_auth_header", wraps=self.client._get_auth_header) as auth:
            for method, args in methods:
                invalid = (0, -1, True, False, "1", 1.0, [], {})
                if method != self.client.get_user_playlists:
                    invalid += (None,)
                for limit in invalid:
                    with self.subTest(method=method.__name__, limit=limit):
                        with self.assertRaises(ValueError):
                            method(*args, limit=limit)
                        auth.assert_not_called()
                        self.http.assert_not_called()

    def test_unlimited_inventory_and_positive_limits(self):
        more = sc.API_BASE + "/me/playlists?offset=1"
        self.replies(page(playlist(), total=2, next_url=more),
                     page(playlist("Q"), offset=1, total=2), page(playlist(), total=2, next_url=more))
        self.assertEqual(len(self.client.get_user_playlists(None)), 2)
        self.assertEqual(len(self.client.get_user_playlists(1)), 1)
        self.assertEqual(self.http.call_count, 3)
