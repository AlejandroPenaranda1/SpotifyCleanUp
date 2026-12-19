"""Offline v1 integrity, ordered restore verification and read-only availability."""

import json
import os
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from test_playlists import (OfflineTest, PlaylistService, cli, page, playlist, response,
                            sc, track, write_backup)
from playlist_tools import read_backup_plan


A, B, E = "spotify:track:A", "spotify:track:B", "spotify:episode:E"
LOCAL = {"item": {"name": "On disk", "is_local": True, "uri": "spotify:local:Artist:Album:Title:123"}}
SLOTS = [{"item": track("A")}, None, {"item": track("A")}, LOCAL, {"item": track("B")}]


def entry(uri):
    if uri is None:
        return None
    _, kind, identifier = uri.split(":")
    return {"item": track(identifier, type=kind, uri=uri)}


class RestoreService(PlaylistService):
    """Serve actual written items in pages, optionally changing state independently."""

    def __init__(self):
        super().__init__(playlist())
        self.contents["P"] = [B, A]
        self.reported_contents = None
        self.during_read = {}
        self.read_offsets = []
        self.failure = None

    def __call__(self, method, url, **kwargs):
        path = urlparse(url).path
        if method == "GET" and path.endswith("/new/items") and ("POST", "new") in self.mutations:
            start = int(parse_qs(urlparse(url).query).get("offset", ["0"])[0])
            self.read_offsets.append(start)
            if self.failure:
                raise self.failure
            self.metadata["new"].update(self.during_read)
            contents = self.contents["new"]
            end = start + 50
            link = sc.API_BASE + f"/playlists/new/items?offset={end}" if end < len(contents) else None
            return response(page(*(entry(uri) for uri in contents[start:end]), total=len(contents),
                                 offset=start, next_url=link))
        reply = super().__call__(method, url, **kwargs)
        if method == "POST" and path.endswith("/new/items") and self.reported_contents is not None:
            self.contents["new"] = list(self.reported_contents)
        return reply


class IntegrityTests(OfflineTest):
    def test_invalid_documents_never_start_login_even_for_invalid_skipped_rows(self):
        path = write_backup(playlist(), SLOTS)
        original = path.read_text()
        cases = [
            ((), "format", "spotify-cleanup-playlist-v2"), ((), "exported_at", "yesterday"),
            ((), "extra", True), ((), "items", {}), (("playlist",), "id", "../source"),
            (("playlist",), "name", " "), (("playlist",), "public", 0),
            (("playlist",), "snapshot_id", True), (("playlist",), "description", []),
            (("items", 0), "position", True), (("items", 0), "position", 1.0),
            (("items", 4), "position", 6), (("items", 4), "issue", "new-category"),
            (("items", 0), "uri", "spotify:track:bad?query"), (("items", 0), "uri", None),
            (("items", 1), "uri", A), (("items", 1), "name", "Contradiction"),
            (("items", 1), "artists", ["Artist"]), (("items", 3), "uri", A),
            (("items", 3), "uri", "spotify:local:bad"), (("items", 3), "name", False),
            (("items", 3), "artists", [7]), (("items", 3), "added_at", "2026-02-31T00:00:00Z"),
            (("items", 3), "reason", None), (("items", 4), "reason", 123),
        ]
        for keys, field, invalid in cases:
            with self.subTest(keys=keys, field=field, value=invalid):
                doc = json.loads(original)
                target = doc
                for key in keys:
                    target = target[key]
                target[field] = invalid
                path.write_text(json.dumps(doc))
                for flags in [(), ("--dry-run",)]:
                    self.invoke("restore-playlist", str(path), *flags, status=1)
        for text in (original[:-5], original.replace('"position": 1', '"position": 0, "position": 1'),
                     original.replace('"description": "Original",', "")):
            path.write_text(text)
            self.invoke("restore-playlist", str(path), status=1)
        self.personal.assert_not_called()
        self.http.assert_not_called()

    def test_legacy_v1_null_issue_and_null_description(self):
        path = write_backup(playlist(description=None), SLOTS)
        doc = json.loads(path.read_text())
        for i in (0, 2, 4):
            doc["items"][i].update(issue=None, reason=None)
        path.write_text(json.dumps(doc))
        plan = read_backup_plan(path)
        self.assertEqual(plan.uris, [A, A, B])
        self.assertEqual([row["position"] for row in plan.skipped], [2, 4])
        self.assertEqual(plan.skipped[1]["uri"], LOCAL["item"]["uri"])

    def test_interrupted_export_and_exclusive_publication(self):
        path = Path("copy.json")

        def partial(payload, stream, **kwargs):
            stream.write('{"format":')
            self.assertFalse(path.exists())
            raise KeyboardInterrupt

        with patch("playlist_tools.json.dump", side_effect=partial), self.assertRaises(KeyboardInterrupt):
            write_backup(playlist(), SLOTS, path)
        self.assertEqual(list(Path.cwd().iterdir()), [])
        with patch("playlist_tools.os.fsync", side_effect=OSError("disk full")), self.assertRaises(OSError):
            write_backup(playlist(), SLOTS, path)
        self.assertEqual(list(Path.cwd().iterdir()), [])
        write_backup(playlist(), SLOTS, path)
        before = path.read_bytes()
        with self.assertRaises(FileExistsError):
            write_backup(playlist(), [], path)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(Path(".").iterdir()), [path])
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_publication_failure_blocks_direct_and_organizer_writes(self):
        service = PlaylistService(playlist())
        self.http.side_effect = service
        with patch("playlist_tools.os.link", side_effect=OSError("publication failed")):
            for args in [("add-to-playlist", "-p", "P", "-t", A),
                         ("create-year-range-playlist", "-s", "1985", "-e", "1985")]:
                out = self.invoke(*args, "--backup", status=1)
                self.assertIn("publication failed", out)
                self.assertIn("1 not attempted", out)
        self.assertEqual(list(Path("backups").iterdir()), [])
        self.assertFalse(service.mutations)
        self.assertFalse(self.writes())

    def test_source_version_changes_during_requested_backup(self):
        self.replies(playlist(), page(*SLOTS), playlist(snapshot_id="changed"))
        self.invoke("add-to-playlist", "-p", "P", "-t", A, "--backup", status=1)
        self.assertFalse(self.writes())
        self.assertFalse(Path("backups").exists())


class VerificationTests(OfflineTest):
    def restore(self, service, *, slots=SLOTS, status=1):
        path = write_backup(playlist(), slots)
        self.http.side_effect = service
        with patch.object(cli, "report_write", wraps=cli.report_write) as report:
            out = self.invoke("restore-playlist", str(path), status=status)
        self.assertEqual(service.contents["P"], [B, A])
        self.assertTrue(all(call.args[0] == "POST" and call.args[1] in
                            (sc.API_BASE + "/me/playlists", sc.API_BASE + "/playlists/new/items")
                            for call in self.writes()))
        return report.call_args.args[0], out

    def test_preview_and_verified_restore_keep_original_positions(self):
        path = write_backup(playlist(), SLOTS, "source.json")
        before = path.read_bytes()
        preview = self.invoke("restore-playlist", str(path), "--dry-run")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(Path(".").iterdir()), [path])
        self.http.assert_not_called()
        self.personal.assert_not_called()
        self.assertIn("+ #1 · " + A, preview)
        self.assertIn("+ #3 · " + A, preview)
        self.assertIn("+ #5 · " + B, preview)

        service = RestoreService()
        result, out = self.restore(service, status=0)
        for output in (preview, out):
            for label in ("Skip #2", "empty slot", "Skip #4", "Local file", "original addition dates",
                          "collaborators", "followers", "unavailable recordings"):
                self.assertIn(label, output)
        self.assertIn("Restoration verified", out)
        self.assertNotIn("has not been independently verified", out)
        self.assertEqual((result["acknowledged"], result["skipped"], result["verification"]), (3, 2, "verified"))
        self.assertEqual(service.contents["new"], [A, A, B])
        self.assertEqual(service.read_offsets, [0])
        self.assertEqual(service.mutations, [("create", "new"), ("POST", "new")])

    def test_multiple_batches_and_all_readback_pages(self):
        expected = [A, E, B, A] * 26
        service = RestoreService()
        result, out = self.restore(service, slots=[entry(uri) for uri in expected], status=0)
        self.assertEqual(service.contents["new"], expected)
        self.assertEqual(service.read_offsets, [0, 50, 100])
        self.assertEqual(result["verification"], "verified")
        self.assertIn("104 items in order", out)
        self.assertEqual(service.mutations, [("create", "new"), ("POST", "new"), ("POST", "new")])

    def test_incorrect_contents_never_count_as_verified(self):
        for contents, issue in [([], "Missing backup #1"), ([A, B], "Missing backup #3"),
                                ([B, A, A], "Reordered backup #5"), ([A, A, A, B], "Extra destination #3"),
                                ([A, A, B, E], "Extra destination #4"), ([A, E, B], "Missing backup #3")]:
            with self.subTest(contents=contents):
                service = RestoreService()
                service.reported_contents = contents
                result, out = self.restore(service)
                self.assertEqual(result["verification"], "incomplete")
                self.assertEqual(result["acknowledged"], 3)
                self.assertIn(issue, out)
                self.assertIn("Restoration incomplete", out)
                self.assertNotIn("Restoration verified", out)
                self.assertEqual(service.contents["new"], contents)
                self.assertEqual(service.mutations, [("create", "new"), ("POST", "new")])

    def test_inconsistent_second_page_and_ambiguous_identity_stop_verification(self):
        class BadPage(RestoreService):
            def __call__(self, method, url, **kwargs):
                reply = super().__call__(method, url, **kwargs)
                if self.read_offsets == [0, 50] and url.endswith("offset=50"):
                    return response(page({"item": self.last_item}, offset=50, total=self.total))
                return reply

        for last_item, total in [({"id": "A"}, 51), (track("A", uri=B), 51), (track("A"), 52)]:
            with self.subTest(last_item=last_item, total=total):
                service = BadPage()
                service.last_item, service.total = last_item, total
                result, out = self.restore(service, slots=[entry(A)] * 51)
                self.assertEqual(result["verification"], "uncertain")
                self.assertEqual(result["acknowledged"], 51)
                self.assertIn("Restoration uncertain", out)
                self.assertEqual(service.read_offsets, [0, 50])
                self.assertEqual(service.mutations, [("create", "new"), ("POST", "new")])

    def test_verification_interruption_or_metadata_change_is_uncertain(self):
        for fault in ("interrupted", "missing", "before", "account", {"public": True},
                      {"owner": {"id": "other"}}, {"snapshot_id": "unexpected"}, {"id": "P"}):
            with self.subTest(fault=fault):
                service = RestoreService()
                if fault == "interrupted":
                    service.failure = KeyboardInterrupt()
                elif fault == "account":
                    service.failure = sc.SpotifyAuthError("Spotify account changed.")
                elif fault == "missing":
                    service.reported_contents = [A, None, B]
                elif fault == "before":
                    service.after_batch = {"snapshot_id": "external"}
                else:
                    service.during_read = fault
                result, out = self.restore(service)
                self.assertIn("Restoration uncertain", out)
                self.assertEqual(result["verification"], "uncertain")
                self.assertEqual(result["acknowledged"], 3)
                self.assertEqual(result["uncertain"], 0)
                self.assertEqual(service.mutations, [("create", "new"), ("POST", "new")])
                self.assertEqual(service.read_offsets, [] if fault == "before" else [0])

    def test_wrong_owner_and_public_destination_never_populated(self):
        for override in [{"owner": {"id": "other"}}, {"public": True}]:
            service = RestoreService()
            service.readback_override = override
            result, _ = self.restore(service)
            self.assertEqual(result["verification"], "not_attempted")
            self.assertEqual(result["not_attempted"], 3)
            self.assertEqual(service.contents["new"], [])
            self.assertEqual(service.mutations, [("create", "new")])

    def test_all_skipped_inspection_without_login(self):
        source = write_backup(playlist(), [None, LOCAL])
        for flags, status in [(("--dry-run",), 0), ((), 1)]:
            out = self.invoke("restore-playlist", str(source), *flags, status=status)
            self.assertIn("Skip #1", out)
            self.assertIn("Skip #2", out)
            self.assertIn("No restorable", out)
        self.personal.assert_not_called()
        self.http.assert_not_called()


class PlaybackTests(OfflineTest):
    def test_null_slot_at_page_boundary_and_six_reasons(self):
        link = sc.API_BASE + "/playlists/P/items?offset=50"
        first = [{"item": track("A", is_playable=True)}] * 49 + [None]
        second = [{"item": track("B")}, LOCAL, {"item": {"name": "No ID"}},
                  {"item": track("C", restrictions={"reason": "market"})},
                  {"item": track("D", is_playable=False)}]
        self.replies(page(*first, total=55, next_url=link), page(*second, total=55, offset=50))
        out = self.invoke("find-unavailable", "-p", "P")
        for position, label in enumerate(["placeholder", "unconfirmed", "local", "unknown",
                                          "restricted", "unplayable"], 50):
            self.assertIn(f"#{position}  {label}", out)
        self.assertIn("Scanned 55 entries", out)
        self.assertFalse(self.writes())

    def test_malformed_restrictions_and_missing_playback_are_unconfirmed(self):
        invalid = [[], "market", 1, None, {"reason": 2}, {"reason": []}, {"reason": ""}]
        rows = [{"item": track("A", restrictions=r, is_playable=True)} for r in invalid]
        rows.extend([{"item": track("B", available_markets=[])}, {"item": track("C", is_playable=1)}])
        self.replies(page(*rows))
        out = self.invoke("find-unavailable", "--liked")
        self.assertIn(f"{len(rows)} unconfirmed", out)
        self.assertEqual(out.count("Invalid restriction metadata"), len(invalid))
        self.assertIn("0 unplayable", out)
        self.assertFalse(self.writes())
