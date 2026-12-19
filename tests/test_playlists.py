"""Offline Spotify API and CLI tests. No real credentials, network or cache files."""

import json
import os
import queue
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from click.testing import CliRunner

with patch("dotenv.load_dotenv"):
    import cli
    import spotify_client as sc
    from playlist_tools import playlist_rows, read_backup, write_backup


def playlist(pid="P", **overrides):
    data = {"id": pid, "name": "Liked Songs 1985", "public": False,
            "owner": {"id": "me"}, "snapshot_id": "v1", "description": "Original"}
    return {**data, **overrides}


def track(tid, **overrides):
    return {"id": tid, "name": "Song " + tid, "uri": "spotify:track:" + tid,
            "album": {"release_date": "1985"}, "artists": [], **overrides}


def page(*items, next_url=None, total=None, offset=0):
    return {"items": list(items), "next": next_url, "offset": offset,
            "total": len(items) if total is None else total}


def response(data, status=200, **headers):
    reply = requests.Response()
    reply.status_code = status
    reply._content = data if isinstance(data, bytes) else json.dumps(data).encode()
    reply.headers.update(headers)
    return reply


ME = {"id": "me"}
OK = {"snapshot_id": "v2"}


class OfflineTest(unittest.TestCase):
    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        self.runner = CliRunner()
        folder = self.runner.isolated_filesystem()
        folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        self.start(patch.dict(os.environ, CLIENT_ID="example", CLIENT_SECRET=""))
        self.start(patch.object(sc, "TOKEN_PATH", Path("test/tokens.json")))
        self.start(patch.object(sc, "GENRE_CACHE_PATH", Path("test/genres.json")))
        self.start(patch("requests.sessions.Session.send", side_effect=AssertionError("Network disabled")))
        self.start(patch("webbrowser.open", side_effect=AssertionError("Browser disabled")))
        self.sleep = self.start(patch("spotify_client.time.sleep"))
        self.client = self.authenticated_client()
        self.personal = self.start(patch.object(cli, "get_personal_client", return_value=self.client))
        self.http = self.client.session.request = Mock(side_effect=AssertionError("Unexpected call"))

    def authenticated_client(self):
        # The playlist fixtures begin after a successful account handshake.
        client = sc.SpotifyClient(use_user_auth=True)
        client.access_token = "fixture"
        client.token_expires_at = sc.time.time() + 3600
        with patch.object(client.session, "request", return_value=response(ME)):
            client.ensure_logged_in()
        return client

    def replies(self, *values):
        self.http.side_effect = [response(v) if isinstance(v, (dict, bytes)) else v for v in values]

    def invoke(self, *args, status=0, input=None):
        result = self.runner.invoke(cli.cli, list(args), input=input, catch_exceptions=False)
        self.assertEqual(result.exit_code, status, result.output)
        return result.output

    def writes(self):
        return [c for c in self.http.call_args_list if c.args[0] != "GET"]


class PlaylistService:
    """Keep simulated content separate from metadata, including after a lost response."""

    def __init__(self, *targets):
        self.metadata = {p["id"]: p.copy() for p in targets}
        self.contents = {pid: [] for pid in self.metadata}
        self.mutations = []
        self.after_batch = {}
        self.create_override = {}
        self.readback_override = {}
        self.initial_contents = []
        self.lost_reply = None

    def __call__(self, method, url, *, json, **kwargs):
        path = url[len(sc.API_BASE):]
        if method == "GET":
            if path == "/me/tracks":
                return response(page({"track": track("A")}))
            if path == "/me/playlists":
                return response(page(*self.metadata.values()))
            pid = path.split("/")[2]
            if path == f"/playlists/{pid}":
                return response(self.metadata[pid])
            if path == f"/playlists/{pid}/items":
                return response(page(*({"item": track(uri.split(":")[-1])} if uri else None
                                       for uri in self.contents[pid])))
        if method == "POST" and path == "/me/playlists":
            self.mutations.append(("create", "new"))
            created = playlist("new", **json)
            self.metadata["new"] = {**created, **self.readback_override}
            self.contents["new"] = list(self.initial_contents)
            result = {**created, **self.create_override}
        elif method in ("POST", "DELETE") and path.endswith("/items"):
            pid = path.split("/")[2]
            self.mutations.append((method, pid))
            if method == "POST":
                self.contents[pid].extend(json["uris"])
            else:
                if json["snapshot_id"] != self.metadata[pid]["snapshot_id"]:
                    return response({}, 409)
                for item in json["items"]:
                    self.contents[pid].remove(item["uri"])
            result = {"snapshot_id": f"revision-{len(self.mutations)}"}
            self.metadata[pid].update(result)
            self.metadata[pid].update(self.after_batch)
        else:
            raise AssertionError((method, path))
        if path == self.lost_reply:
            raise requests.ReadTimeout("Accepted, response lost")
        return response(result)


class DestinationTests(OfflineTest):
    append = ("add-to-playlist", "-p", "P", "-t", "spotify:track:A")
    organize = ("create-year-range-playlist", "-s", "1985", "-e", "1985")

    def service(self, *targets):
        fake = PlaylistService(*targets)
        self.http.side_effect = fake
        return fake

    def test_public_append_requires_exact_intent_even_in_preview(self):
        fake = self.service(playlist(public=True))
        for flags in [(), ("--dry-run",), ("--backup",), ("--backup", "--dry-run")]:
            self.assertIn("visibility", self.invoke(*self.append, *flags, status=1))
        self.assertIn("public", self.invoke(*self.append, "--public", "--dry-run"))
        self.assertEqual(fake.mutations, [])
        self.assertFalse(Path("backups").exists())
        self.assertIn("1 requested · 1 acknowledged", self.invoke(*self.append, "--public"))
        self.assertEqual(fake.contents["P"], ["spotify:track:A"])
        self.assertEqual(fake.mutations, [("POST", "P")])
        fake.metadata["P"]["public"] = False
        self.invoke(*self.append, "--public", status=1)
        self.assertEqual(fake.contents["P"], ["spotify:track:A"])

    def test_unverified_targets_block_preview_append_and_removal(self):
        for invalid in [{}, {"id": "Q"}, {"owner": {"id": "other"}}, {"owner": None},
                        {"public": None}, {"public": 0}, {"snapshot_id": True},
                        {"snapshot_id": " "}, {"snapshot_id": None}, {"snapshot_id": []}]:
            with self.subTest(invalid=invalid):
                fake = self.service(playlist())
                if not invalid:
                    del fake.metadata["P"]["public"]
                fake.metadata["P"].update(invalid)
                fake.contents["P"] = ["spotify:track:old"]
                self.invoke(*self.append, "--dry-run", status=1)
                self.invoke(*self.append, status=1)
                result = self.client.remove_tracks_from_playlist("P", ["spotify:track:old"])
                self.assertEqual(result["acknowledged"], 0)
                self.assertEqual(fake.contents["P"], ["spotify:track:old"])
                self.assertFalse(fake.mutations)

    def test_same_name_owned_playlists_block_organizer_and_preview(self):
        fake = self.service(playlist(), playlist("Q"))
        for flags in [(), ("--dry-run",)]:
            self.assertIn("Multiple playlists", self.invoke(*self.organize, *flags, status=1))
        self.assertEqual(fake.contents, {"P": [], "Q": []})
        self.assertFalse(fake.mutations)

    def test_failed_inventory_is_retried_from_scratch(self):
        self.replies(page({"track": track("A")}), response({}, 403))
        self.invoke(*self.organize, status=1)
        self.assertFalse(self.writes())
        fake = self.service(playlist())
        self.assertIn("Update acknowledged", self.invoke(*self.organize))
        self.assertIn("No changes", self.invoke(*self.organize))
        self.assertEqual(fake.contents, {"P": ["spotify:track:A"]})
        self.assertEqual(fake.mutations, [("POST", "P")])

    def test_inventory_must_prove_completeness_before_creation(self):
        q = playlist("Q", name="Other")
        link = sc.API_BASE + "/me/playlists?offset=1"
        first = page(q, next_url=link, total=2)
        for pages in [
                [first, page(q, offset=1, total=3)],
                [first, page(q, offset=1, total=2)],
                [first, page(playlist("R"), offset=1, total=3)],
                [first, page(playlist("R"), offset=0, total=2)],
                [first, response({}, 403)],
                [first, page(offset=1, total=2, next_url=link)],
                [page(offset=50)], [page(total=False)], [page(offset=False)],
                [page(total=1)], [{"items": [], "next": None}], [page(None)],
                [page(playlist(name=" "))], [page(playlist(owner="me"))],
                [{**first, "next": link + "&offset=2"}],
                [{**first, "next": link + "&limit=0"}],
                [{**first, "next": link + "&broken"}],
                [{**first, "next": sc.API_BASE + "/me/tracks?offset=1"}],
                [{**first, "next": link.replace("offset=1", "offset=3")}],
                [{**first, "next": link.replace("offset=1", "offset=0")}],
                [{**first, "next": link.replace("api.spotify.com", "example.invalid")}]]:
            with self.subTest(pages=pages):
                self.replies(page({"track": track("A")}), *pages)
                self.invoke(*self.organize, status=1)
                self.assertFalse(self.writes())

    def test_paged_inventory_finds_target_on_second_page(self):
        link = sc.API_BASE + "/me/playlists?limit=1&offset=1"
        inventory = (page(playlist("Q", name="Other"), next_url=link, total=2),
                     page(playlist(), offset=1, total=2))
        self.replies(page({"track": track("A")}), *inventory, playlist(), page(), playlist(), *inventory)
        self.assertIn("Would update Liked Songs 1985 (P)", self.invoke(*self.organize, "--dry-run"))
        self.assertFalse(self.writes())

    def test_playlist_entries_keep_repeats_and_nulls_across_pages(self):
        link = sc.API_BASE + "/playlists/P/items?offset=2"
        a = {"item": track("A")}
        self.replies(page(a, None, next_url=link, total=4), page(a, {"item": None}, offset=2, total=4))
        rows = list(playlist_rows(self.client.get_playlist_entries("P")))
        self.assertEqual([(r["position"], r["uri"]) for r in rows],
                         [(1, "spotify:track:A"), (2, None), (3, "spotify:track:A"), (4, None)])

    def test_own_snapshot_advances_but_external_changes_stop_remaining_batches(self):
        uris = [f"spotify:track:{i}" for i in range(201)]
        for edit in [{}, {"public": True}, {"owner": {"id": "other"}},
                     {"snapshot_id": "external"}, {"name": "Renamed"}]:
            with self.subTest(edit=edit):
                fake = self.service(playlist())
                fake.after_batch = edit
                out = self.invoke("add-to-playlist", "-p", "P", "-t", ",".join(uris),
                                  status=1 if edit else 0)
                count = 100 if edit else 201
                self.assertIn(f"201 requested · {count} acknowledged", out)
                self.assertEqual(fake.contents["P"], uris[:count])
                self.assertEqual(len(fake.mutations), 1 if edit else 3)

    def test_removal_preserves_prior_batch_on_external_change(self):
        fake = self.service(playlist())
        uris = [f"spotify:track:{i}" for i in range(101)]
        fake.contents["P"] = list(uris)
        fake.after_batch = {"snapshot_id": "external"}
        result = self.client.remove_tracks_from_playlist("P", uris)
        self.assertEqual(result["acknowledged"], 100)
        self.assertEqual(fake.mutations, [("DELETE", "P")])
        self.assertEqual(fake.contents["P"], uris[100:])

    def test_rate_limit_retry_rechecks_visibility(self):
        self.replies(playlist(), response({}, 429), playlist(public=True))
        self.assertIn("visibility", self.invoke(*self.append, status=1))
        self.assertEqual(len(self.writes()), 1)

    def test_backup_cannot_hide_a_concurrent_change_before_append(self):
        fake = self.service(playlist())
        def save_then_edit(*args):
            path = write_backup(*args)
            fake.metadata["P"]["snapshot_id"] = "external"
            return path

        with patch.object(sc, "write_backup", side_effect=save_then_edit):
            self.assertIn("changed", self.invoke(*self.append, "--backup", status=1))
        self.assertEqual(fake.contents["P"], [])
        self.assertFalse(fake.mutations)

    def test_unknown_acknowledgement_stops_before_batch_two(self):
        self.replies(playlist(), {"snapshot_id": True})
        out = self.invoke("add-to-playlist", "-p", "P", "-t", ",".join(["spotify:track:T"] * 101),
                          status=1)
        self.assertIn("Invalid snapshot", out)
        self.assertEqual(len(self.writes()), 1)

    def test_interactive_creation_reports_visibility_failure(self):
        fake = self.service()
        fake.readback_override = {"public": True}
        out = self.invoke("interactive", input="create Demo\nquit\n", status=1)
        self.assertIn("visibility", out)
        self.assertEqual(fake.contents, {"new": []})

    def test_creation_conflicts_leave_destination_empty(self):
        for created, fresh in [({"public": True}, {}), ({}, {"public": True}),
                               ({"public": None}, {}), ({}, {"snapshot_id": False}),
                               ({"owner": {"id": "other"}}, {}), ({}, {"owner": None})]:
            with self.subTest(created=created, fresh=fresh):
                fake = self.service()
                fake.create_override = created
                fake.readback_override = fresh
                self.invoke(*self.organize, status=1)
                self.assertEqual(fake.contents, {"new": []})
                self.assertEqual(fake.mutations, [("create", "new")])

    def test_restore_cannot_append_to_original_or_nonempty_copy(self):
        path = write_backup(playlist(), [{"item": track("A")}])
        for original in (True, False):
            with self.subTest(original=original):
                fake = self.service(playlist())
                fake.contents["P"] = ["spotify:track:original"]
                if original:
                    fake.create_override = {"id": "P", "name": playlist()["name"]}
                else:
                    fake.initial_contents = [None]
                out = self.invoke("restore-playlist", str(path), "--name", playlist()["name"], status=1)
                self.assertIn("original playlist" if original else "not empty", out)
                self.assertEqual(fake.mutations, [("create", "new")])
                self.assertEqual(fake.contents["P"], ["spotify:track:original"])
                self.assertEqual(fake.contents["new"], [] if original else [None])

    def test_private_restore_preserves_original_and_supported_order(self):
        path = write_backup(playlist(), [{"item": track("A")}, None, {"item": track("A")}])
        fake = self.service(playlist())
        fake.contents["P"] = ["spotify:track:original"]
        self.assertIn("2 requested · 2 acknowledged", self.invoke("restore-playlist", str(path)))
        self.assertEqual(fake.contents["P"], ["spotify:track:original"])
        self.assertEqual(fake.contents["new"], ["spotify:track:A", "spotify:track:A"])
        self.assertIs(fake.metadata["new"]["public"], False)

    def test_restore_requires_source_id_even_for_preview(self):
        path = write_backup(playlist(), [{"item": track("A")}])
        doc = json.loads(path.read_text())
        del doc["playlist"]["id"]
        path.write_text(json.dumps(doc))
        for args in [(), ("--dry-run",)]:
            self.assertIn("original playlist ID", self.invoke("restore-playlist", str(path), *args, status=1))
        self.personal.assert_not_called()
        self.http.assert_not_called()

    def test_accepted_writes_with_lost_replies_are_not_repeated(self):
        for path, args in [("/me/playlists", ("create-playlist", "-n", "Demo")),
                           ("/playlists/P/items", self.append)]:
            with self.subTest(path=path):
                fake = self.service(playlist())
                fake.lost_reply = path
                self.assertIn("outcome unknown", self.invoke(*args, status=1))
                self.assertEqual(len(fake.mutations), 1)
                if args == self.append:
                    self.assertEqual(fake.contents["P"], ["spotify:track:A"])
                else:
                    self.assertEqual(fake.contents["new"], [])


class AvailabilityTests(OfflineTest):
    def test_positions_across_pages_nulls_locals_legacy_and_restrictions(self):
        second = sc.API_BASE + "/playlists/P/items?offset=3"
        self.replies(
            page({"item": track("a", available_markets=[])}, {"item": None},
                 {"track": track("b", is_playable=False)}, next_url=second, total=8),
            page({"is_local": True, "item": None},
                 {"item": track("c", restrictions={"reason": "new-rule"})},
                 {"track": {"name": "Unknown"}}, None, {"item": track("d", is_playable=True)},
                 total=8, offset=3))
        output = self.invoke("find-unavailable", "-p", "P")
        self.assertIn("Scanned 8 entries", output)
        for label in ("#2  placeholder", "#3  unplayable", "#4  local", "#5  restricted",
                      "new-rule", "#6  unknown", "#7  placeholder"):
            self.assertIn(label, output)
        self.assertIn("#1  unconfirmed · Song a", output)
        self.assertNotIn("Song d", output)
        self.assertEqual(self.http.call_args.args[1], second)
        self.assertFalse(self.writes())

    def test_saved_songs_preserve_slots(self):
        self.replies(page({"track": None}, {"track": track("T", restrictions={"reason": "market"})}))
        text = self.invoke("find-unavailable", "--liked")
        self.assertIn("#2  restricted", text)
        self.assertIn("market", text)
        self.assertTrue(self.http.call_args.args[1].endswith("/me/tracks"))
        self.assertFalse(self.writes())

    def test_scan_all_owned_includes_duplicate_names_and_skips_followed(self):
        self.replies(page(playlist(), playlist("Q"), playlist("F", owner={"id": "friend"})),
                     page({"item": None}), page({"track": None}))
        text = self.invoke("find-unavailable", "--all-owned")
        self.assertIn("2 placeholders", text)
        self.assertIn("(Q)", text)
        self.assertNotIn("(F)", text)
        self.assertFalse(self.writes())

    def test_explicit_target_required(self):
        self.invoke("find-unavailable", status=2)
        self.invoke("find-unavailable", "--liked", "--all-owned", status=2)
        self.personal.assert_not_called()

    def test_bad_entry_is_not_a_placeholder(self):
        with self.assertRaises(ValueError):
            list(playlist_rows([{"unexpected": True}]))


class BackupTests(OfflineTest):
    def test_backup_restore_order_and_visibility(self):
        song = {"item": track("A"), "added_at": "2023-01-01T00:00:00Z"}
        episode = {"item": {"id": "E", "type": "episode", "uri": "spotify:episode:E"}}
        self.replies(playlist(), page(song, {"item": None}, song, {"is_local": True, "item": None},
                                        episode), playlist())
        self.invoke("backup-playlist", "-p", "P", "-o", "backup.json")
        self.assertFalse(self.writes())
        path = Path("backup.json")
        self.assertEqual(json.loads(path.read_text())["items"][2]["added_at"], song["added_at"])
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        expected = ["spotify:track:A", "spotify:track:A", "spotify:episode:E"]
        self.assertEqual(read_backup(path)[1:], (expected, 2))
        self.personal.reset_mock()
        self.assertIn("2 local or missing", self.invoke("restore-playlist", str(path), "--dry-run"))
        self.personal.assert_not_called()
        target = playlist("new", name="Liked Songs 1985 (restored)")
        updated = {**target, **OK}
        self.replies(target, target, page(), target, target, OK,
                     updated, page(song, song, episode), updated)
        self.invoke("restore-playlist", str(path))
        create, append = self.writes()
        self.assertFalse(create.kwargs["json"]["public"])
        self.assertTrue(append.args[1].endswith("/playlists/new/items"))
        self.assertEqual(append.kwargs["json"]["uris"], expected)

    def test_unowned_or_changing_playlist_is_not_exported(self):
        self.replies(playlist(owner={"id": "friend"}))
        self.invoke("backup-playlist", "-p", "P", status=1)
        self.replies(playlist(), page(), playlist(snapshot_id="changed"))
        self.invoke("backup-playlist", "-p", "P", status=1)
        self.assertFalse(Path("backups").exists())
        self.assertFalse(self.writes())

    def test_no_overwrite_and_invalid_backup_stops_before_login(self):
        path = Path("backup.json")
        path.write_text("{}")
        self.replies(playlist(), page(), playlist())
        self.invoke("backup-playlist", "-p", "P", "-o", str(path), status=1)
        self.assertEqual(path.read_text(), "{}")
        self.personal.reset_mock()
        self.invoke("restore-playlist", str(path), status=1)
        self.personal.assert_not_called()

    def test_append_aborts_if_backup_fails(self):
        self.replies(playlist(), page(), playlist())
        with patch("spotify_client.write_backup", side_effect=OSError("disk full")):
            result = self.invoke("add-to-playlist", "-p", "P", "-t", "spotify:track:T",
                                 "--backup", status=1)
        self.assertIn("disk full", result)
        self.assertFalse(self.writes())


class OrganizerTests(OfflineTest):
    def test_existing_preview_and_backup_perform_same_diff(self):
        items = page({"item": track("A")}, {"item": None})
        songs = [track("A"), track("B"), track("B"), track("local", is_local=True)]
        self.replies(page(playlist()), playlist(), items, playlist(), page(playlist()))
        preview = self.client.upsert_playlist_with_tracks("Liked Songs 1985", songs, dry_run=True, backup=True)
        self.assertEqual(preview["planned_uris"], ["spotify:track:B"])
        self.assertEqual(preview["preview_tracks"], [track("B")])
        self.assertEqual(preview["already_present"], 1)
        self.assertEqual(preview["skipped"], 1)
        self.assertEqual(preview["acknowledged"], 0)
        self.assertFalse(Path("backups").exists())
        self.assertFalse(self.writes())
        self.replies(page(playlist()), playlist(), items, playlist(), page(playlist()), playlist(), OK)
        actual = self.client.upsert_playlist_with_tracks("Liked Songs 1985", songs, backup=True)
        self.assertEqual(self.writes()[0].kwargs["json"]["uris"], preview["planned_uris"])
        self.assertEqual(read_backup(Path(actual["backup_path"]))[1], ["spotify:track:A"])

    def test_repeat_does_not_duplicate_or_create_backup(self):
        service = PlaylistService()
        self.http.side_effect = service
        first = self.client.upsert_playlist_with_tracks("Liked Songs 1985", [track("A")])
        second = self.client.upsert_playlist_with_tracks("Liked Songs 1985", [track("A")], backup=True)
        self.assertEqual(first["creation"]["acknowledged"], 1)
        self.assertEqual(second["already_present"], 1)
        self.assertEqual(second["errors"], [])
        self.assertEqual(service.contents, {"new": ["spotify:track:A"]})
        self.assertEqual(len(self.writes()), 2)
        self.assertFalse(Path("backups").exists())

    def test_organizer_previews_use_reads_only(self):
        self.replies(page({"track": track("A")}), page(), page(),
                     page({"track": track("B")}), page(), page(),
                     page({"track": track("C", name="Symphony No. 5")}), page(), page())
        cases = [
            ("create-year-range-playlist", "-s", "1980", "-e", "1989"),
            ("create-decade-playlists", "-d", "1980"),
            ("create-classical-playlist",),
        ]
        for command in cases:
            out = self.invoke(*command, "--dry-run", "--backup")
            self.assertIn("Would create", out)
            self.assertIn("spotify:track:", out)
            self.assertTrue("Song " in out or "Symphony No. 5" in out)
        self.assertFalse(self.writes())
        self.assertFalse(Path("backups").exists())

    def test_direct_and_interactive_previews(self):
        self.assertIn("Would create", self.invoke("create-playlist", "-n", "Demo", "--dry-run"))
        self.assertIn("Would create", self.invoke("interactive", "--dry-run", input="create Demo\nquit\n"))
        self.personal.assert_not_called()
        self.replies(playlist(), page(), playlist())
        self.assertIn("Would append", self.invoke("add-to-playlist", "-p", "P", "-t",
                                                "spotify:track:T", "--backup", "--dry-run"))
        self.assertFalse(self.writes())
        self.assertFalse(Path("backups").exists())

    def test_public_or_ambiguous_targets_are_blocked(self):
        for inventory in [page(playlist(public=True)), page(playlist(public=None)),
                          page(playlist(), playlist("Q"))]:
            self.replies(inventory)
            result = self.client.upsert_playlist_with_tracks("Liked Songs 1985", [track("A")])
            self.assertTrue(result["errors"])
            self.assertEqual(result["not_attempted"], 1)
        self.assertFalse(self.writes())

    def test_new_playlist_public_on_readback_remains_empty(self):
        self.replies(page(), page(), playlist(), playlist(public=True))
        result = self.client.upsert_playlist_with_tracks("Liked Songs 1985", [track("A")])
        self.assertIn("privacy", result["errors"][0])
        self.assertEqual(result["creation"]["acknowledged"], 1)
        self.assertEqual(result["not_attempted"], 1)
        self.assertEqual(len(self.writes()), 1)
        self.assertIs(self.writes()[0].kwargs["json"]["public"], False)

    def test_incomplete_listing_aborts_decade(self):
        for listing in (response({}, 403), b'{"broken":', {}, {"items": [], "total": 2, "next": None}):
            self.replies(page({"track": track("A")}, {"track": track("B", album={"release_date": "1986"})}),
                         listing)
            self.invoke("create-decade-playlists", "-d", "1980", status=1)
        self.assertFalse(self.writes())

    def test_filter_year_before_genre_requests(self):
        self.replies(page({"track": track("A")}, {"track": track("B", album={"release_date": "2009"})}),
                     page(), page())
        with patch.object(self.client, "classify_tracks", wraps=self.client.classify_tracks) as classify:
            result = self.client.create_year_range_playlist(1985, 1985, dry_run=True)
        self.assertEqual(result["errors"], [])
        classify.assert_called_once_with([track("A")])

    def test_existing_target_version_change_prevents_writes(self):
        self.replies(page(playlist()), playlist(), page(), playlist(snapshot_id="changed"))
        result = self.client.upsert_playlist_with_tracks("Liked Songs 1985", [track("T")], backup=True)
        self.assertIn("changed", result["errors"][0])
        self.assertEqual(result["not_attempted"], 1)
        self.assertFalse(self.writes())
        self.assertFalse(Path("backups").exists())

    def test_undated_songs_still_count_in_genre_totals(self):
        self.replies(page({"track": track("A")}, {"track": track("B", album={})}))
        stats = self.client.get_comprehensive_decade_breakdown()
        self.assertEqual(stats["total_tracks"], stats["non_classical_tracks"])
        self.assertEqual(stats["undated_tracks"], 1)
        self.assertEqual(stats["decades"][1980]["total"], 1)


class TransportTests(OfflineTest):
    def test_uncertain_appends_are_never_replayed(self):
        for error in (requests.ReadTimeout(), response({}, 502), response(b""), response({})):
            self.http.reset_mock()
            self.replies(playlist(), error, OK)
            out = self.invoke("add-to-playlist", "-p", "P", "-t", "spotify:track:A", status=1)
            self.assertIn("1 uncertain", out)
            self.assertEqual(len(self.writes()), 1)

    def test_lost_create_reply_is_not_replayed(self):
        self.replies(requests.ReadTimeout(), playlist())
        self.invoke("create-playlist", "-n", "Demo", status=1)
        self.assertEqual(len(self.writes()), 1)

    def test_quota_stops_later_batches_and_returns_failure(self):
        quota = response({"error": {"reason": "QUOTA_EXCEEDED"}}, 429, **{"Retry-After": "30"})
        self.replies(playlist(), OK, playlist(snapshot_id="v2"), quota, OK)
        uris = ",".join(f"spotify:track:T{i}" for i in range(201))
        out = self.invoke("add-to-playlist", "-p", "P", "-t", uris, status=1)
        self.assertIn("100 acknowledged · 100 rejected · 0 uncertain · 1 not attempted", out)
        self.assertEqual(len(self.writes()), 2)
        self.sleep.assert_not_called()

    def test_short_rate_limit_retries(self):
        self.replies(response({}, 429, **{"Retry-After": "5"}), playlist())
        self.assertEqual(self.client.get_playlist_info("P"), playlist())
        self.assertGreaterEqual(self.sleep.call_args.args[0], 5)

    def test_library_and_playlist_removal_shapes(self):
        self.replies(playlist(), OK, playlist(snapshot_id="v2"), {"snapshot_id": "v3"},
                     response(b"", 204), response(b"", 204), response(b"", 204))
        ids = [str(n) for n in range(101)]
        self.client.remove_tracks_from_playlist("P", ["spotify:track:" + t for t in ids])
        self.client.save_tracks(ids[:41])
        self.client.remove_saved_tracks(["T"])
        calls = self.writes()
        self.assertEqual([len(c.kwargs["json"]["items"]) for c in calls[:2]], [100, 1])
        self.assertEqual([c.kwargs["json"]["snapshot_id"] for c in calls[:2]], ["v1", "v2"])
        self.assertEqual([len(c.kwargs["params"]["uris"].split(",")) for c in calls[2:]], [40, 1, 1])
        self.assertEqual([c.args[0] for c in calls], ["DELETE", "DELETE", "PUT", "PUT", "DELETE"])

    def test_cancelled_callback_signals_login_immediately(self):
        handler = object.__new__(sc.SpotifyCallbackHandler)
        handler.server = SimpleNamespace(callback_path="/callback", expected_state="abc", result_queue=queue.Queue())
        handler.path = "/callback?state=abc&error=access_denied"
        handler._respond = Mock()
        handler.do_GET()
        self.assertEqual(handler.server.result_queue.get_nowait(), ("error", "access_denied"))

    def test_pkce_login_and_cached_refresh_do_not_need_a_secret(self):
        self.client.redirect_uri = sc.DEFAULT_REDIRECT_URI
        self.assertEqual(self.client._parse_redirect_uri(), ("127.0.0.1", 8888, "/callback"))
        with patch.object(sc, "post", side_effect=[
                response({"access_token": "demo", "refresh_token": "first", "expires_in": 1}),
                response({"access_token": "renewed", "refresh_token": "next", "expires_in": 3600}),
        ]) as post:
            self.client._exchange_code_for_token("fixture", "example-verifier")
            fresh = sc.SpotifyClient(use_user_auth=True)
            self.assertEqual(fresh._get_token(), "renewed")
            self.assertEqual(fresh.refresh_token, "next")
            self.assertEqual(sc.SpotifyClient(use_user_auth=True)._get_token(), "renewed")
        login, refresh = post.call_args_list
        self.assertEqual(login.kwargs["data"]["code_verifier"], "example-verifier")
        self.assertEqual(refresh.kwargs["data"]["grant_type"], "refresh_token")
        self.assertNotIn("client_secret", login.kwargs["data"])
        if os.name == "posix":
            self.assertEqual(sc.TOKEN_PATH.stat().st_mode & 0o777, 0o600)

    def test_quota_fallback_survives_restart_and_retries_missing_only(self):
        self.replies({"genres": ["opera"]},
                     response({"error": {"reason": "QUOTA_EXCEEDED"}}, 429, **{"Retry-After": "86400"}))
        self.assertEqual(self.client.get_artist_genres(["A", "A"]), {"A": ["opera"]})
        self.assertEqual(self.client.get_artist_genres(["A", "B"]), {"A": ["opera"]})
        next_client = self.authenticated_client()
        next_client.session.request = self.http
        self.assertEqual(next_client.get_artist_genres(["A", "B"]), {"A": ["opera"]})
        self.assertEqual(self.http.call_count, 2)
        self.replies({"genres": ["pop"]})
        expiry = next_client._genre_blocked_until
        next_client.token_expires_at = expiry + 3600
        with patch.object(sc.time, "time", return_value=expiry):
            self.assertEqual(next_client.get_artist_genres(["A", "B"]), {"A": ["opera"], "B": ["pop"]})
        self.assertTrue(self.http.call_args.args[1].endswith("/artists/B"))
        self.assertEqual(self.http.call_count, 3)

    def test_blocked_artist_uses_fallback_without_calls(self):
        self.client._artist_genre_cache = {}
        self.client._genre_blocked_until = sc.time.time() + 3600
        self.assertTrue(self.client.is_classical_music(track("T", name="Symphony No. 5",
                                                           artists=[{"id": "A", "name": "Artist"}])))
        self.http.assert_not_called()
