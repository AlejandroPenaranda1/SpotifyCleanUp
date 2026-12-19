"""Preserve playlist positions for availability reports and personal backups."""

import json
import os
import re
import tempfile
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


BACKUP_FORMAT = "spotify-cleanup-playlist-v1"
ITEM_URI = re.compile(r"spotify:(track|episode):[A-Za-z0-9]+")
LOCAL_URI = re.compile(r"spotify:local:[^:\s]*:[^:\s]*:[^:\s]*:[0-9]+")
PLAYLIST_FIELDS = ("id", "name", "description", "public", "snapshot_id")
ROW_FIELDS = {"position", "added_at", "uri", "name", "artists", "issue", "reason"}
ISSUES = (None, "local", "placeholder", "unknown", "restricted", "unplayable", "unconfirmed")


def valid_playlist_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value) is not None


def valid_snapshot(value):
    return (isinstance(value, str) and bool(value) and value.isprintable()
            and not any(char.isspace() for char in value))


def entry_item(entry):
    """Keep null slots. Spotify uses item for playlists and track for saved songs."""
    if entry is None:
        return None
    if not isinstance(entry, dict) or not ("item" in entry or "track" in entry):
        raise ValueError("Incomplete Spotify entry. Expected an item or track field.")
    item = entry.get("item", entry.get("track"))
    if item is not None and not isinstance(item, dict):
        raise ValueError("Invalid playlist item from Spotify.")
    return item


def availability(entry, item, uri):
    """Report evidence of playback problems separately from uncertain cases."""
    if (entry or {}).get("is_local") or (item or {}).get("is_local"):
        return "local", "Local file, playback depends on device"
    if item is None:
        return "placeholder", "Spotify returned an empty slot"
    restrictions = item.get("restrictions")
    if isinstance(restrictions, dict) and restrictions:
        reason = restrictions.get("reason")
        if isinstance(reason, str) and reason.strip():
            return "restricted", reason
    if item.get("is_playable") is False:
        return "unplayable", "Spotify marked this item unplayable"
    if uri is None:
        return "unknown", "Unresolved Spotify identity"
    if "restrictions" in item and restrictions != {}:
        return "unconfirmed", "Invalid restriction metadata"
    if item.get("is_playable") is not True:
        return "unconfirmed", "Playback availability was not confirmed"
    return None, None


def valid_item_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]+", value) is not None


def item_uri(item, *, default_type=None):
    """Use a supplied catalog URI or derive it from a consistent typed ID."""
    kind = item.get("type")
    uri = item.get("uri")
    identifier = item.get("id")
    if isinstance(identifier, str) and not identifier.strip():
        identifier = None
    if uri is not None:
        if not isinstance(uri, str) or not ITEM_URI.fullmatch(uri):
            raise ValueError("Invalid Spotify item URI.")
        _, uri_kind, uri_id = uri.split(":")
        if (kind is not None and kind != uri_kind) or (identifier is not None and identifier != uri_id):
            raise ValueError("Conflicting Spotify item identity.")
        return uri
    if identifier is None:
        return None
    if kind not in (None, "track", "episode") or not valid_item_id(identifier):
        raise ValueError("Invalid Spotify item identifier.")
    kind = kind or default_type
    return f"spotify:{kind}:{identifier}" if kind else None


def playlist_item_uri(entry, *, allow_unresolved=False):
    """Keep ambiguous slots for inspection only. Conflicting evidence always fails."""
    item = entry_item(entry)
    if entry and "item" in entry and "track" in entry and entry["track"] != item:
        raise ValueError("Conflicting Spotify playlist entries.")
    flags = [data["is_local"] for data in (entry, item) if data and data.get("is_local") is not None]
    if any(type(flag) is not bool for flag in flags) or len(set(flags)) > 1:
        raise ValueError("Invalid or conflicting local file flags.")
    if item is None:
        return None
    if any(flags):
        uri = item.get("uri")
        if uri is not None and (not isinstance(uri, str) or not LOCAL_URI.fullmatch(uri)):
            raise ValueError("Conflicting local playlist item identity.")
        return None
    uri = item_uri(item)
    if uri is None and not allow_unresolved:
        raise ValueError("Cannot determine playlist item identity.")
    return uri


def _saved_entry(entry):
    """Reconcile complementary saved-track fields only for the same proven track."""
    item = entry_item(entry)
    if item is None:
        playlist_item_uri(entry, allow_unresolved=True)
        return entry
    if "item" in entry and "track" in entry and entry["track"] != item:
        legacy = entry["track"]
        if not isinstance(legacy, dict):
            raise ValueError("Conflicting saved track representations.")
        identity = item_uri(item, default_type="track")
        if (not identity or identity != item_uri(legacy, default_type="track")
                or any(item[k] != legacy[k] for k in item.keys() & legacy.keys())):
            raise ValueError("Conflicting saved track representations.")
        item = {**legacy, **item}
        entry = {**entry, "item": item, "track": item}

    uri = playlist_item_uri(entry, allow_unresolved=True)
    if item.get("type") not in (None, "track") or (uri and not uri.startswith("spotify:track:")):
        raise ValueError("Expected a Spotify track.")
    if entry.get("is_local") or item.get("is_local"):
        if item.get("id") not in (None, ""):
            raise ValueError("Local file has a conflicting catalog ID.")
        # Propagate the outer flag so that extraction cannot turn a local file into a candidate.
        item = {**item, "is_local": True}
        entry = entry.copy()
        for key in ("track", "item"):
            if key in entry:
                entry[key] = item
    return entry


def validated_saved_entries(entries):
    """Validate whole Liked Songs rows before any consumer drops the wrapper."""
    validated = []
    for position, entry in enumerate(entries, 1):
        try:
            validated.append(_saved_entry(entry))
        except ValueError as exc:
            raise ValueError(f"Invalid Liked Songs entry #{position}. {exc}") from None
    return validated


def playlist_rows(entries):
    """Minimal ordered metadata, including duplicate URIs and missing entries."""
    for position, entry in enumerate(entries, 1):
        item = entry_item(entry)
        uri = playlist_item_uri(entry, allow_unresolved=True)
        issue, reason = availability(entry, item, uri)
        item = item or {}
        if issue == "local":
            uri = item.get("uri")
        elif uri is None and issue != "placeholder":
            detail = (f"Unknown item type for Spotify ID {item['id']}"
                      if valid_item_id(item.get("id")) else "Missing Spotify ID and URI")
            reason = detail if issue == "unknown" else f"{reason} · {detail}"
        yield {
            "position": position,
            "added_at": (entry or {}).get("added_at"),
            "uri": uri,
            "name": item.get("name"),
            "artists": [a["name"] for a in item.get("artists") or [] if a.get("name")],
            "issue": issue,
            "reason": reason,
        }


def _timestamp(value):
    if not isinstance(value, str) or "T" not in value:
        return False
    try:
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        return datetime.fromisoformat(normalized).tzinfo is not None
    except ValueError:
        return False


def validate_source(playlist):
    if not isinstance(playlist, dict) or not valid_playlist_id(playlist.get("id")):
        raise ValueError("Cannot verify the original playlist ID in this backup.")
    if (set(playlist) != set(PLAYLIST_FIELDS)
            or not isinstance(playlist["name"], str) or not playlist["name"].strip()
            or not isinstance(playlist["description"], (str, type(None)))
            or type(playlist["public"]) is not bool or not valid_snapshot(playlist["snapshot_id"])):
        raise ValueError("Invalid source playlist metadata in backup.")


def _validate_row(row, position):
    if (not isinstance(row, dict) or set(row) != ROW_FIELDS
            or type(row["position"]) is not int or row["position"] != position):
        raise ValueError(f"Invalid fields or order at backup position {position}.")
    issue, reason, uri = row["issue"], row["reason"], row["uri"]
    if (issue not in ISSUES or (issue is None and reason is not None)
            or (issue is not None and (not isinstance(reason, str) or not reason.strip()))
            or (row["added_at"] is not None and not _timestamp(row["added_at"]))
            or not isinstance(row["name"], (str, type(None)))
            or not isinstance(row["artists"], list)
            or any(not isinstance(a, str) or not a.strip() for a in row["artists"])):
        raise ValueError(f"Invalid metadata at backup position {position}.")
    if issue == "placeholder":
        valid = uri is None and row["name"] is None and not row["artists"]
    elif issue == "local":
        valid = uri is None or (isinstance(uri, str) and LOCAL_URI.fullmatch(uri))
    elif uri is None:
        valid = issue in ("unknown", "restricted", "unplayable")
    else:
        valid = isinstance(uri, str) and ITEM_URI.fullmatch(uri)
    if not valid:
        raise ValueError(f"Contradictory entry or invalid URI at backup position {position}.")


def _validate_backup(data):
    if (not isinstance(data, dict) or data.get("format") != BACKUP_FORMAT
            or set(data) != {"format", "exported_at", "playlist", "items"}
            or not _timestamp(data["exported_at"]) or not isinstance(data["items"], list)):
        raise ValueError("Invalid or unsupported playlist backup.")
    validate_source(data["playlist"])
    for position, row in enumerate(data["items"], 1):
        _validate_row(row, position)


def write_backup(playlist, entries, output: Optional[Path] = None) -> Path:
    """Publish a complete owner-only file without replacing an existing path."""
    now = datetime.now(timezone.utc)
    payload = {
        "format": BACKUP_FORMAT,
        "exported_at": now.isoformat(),
        "playlist": {k: playlist.get(k) for k in PLAYLIST_FIELDS},
        "items": list(playlist_rows(entries)),
    }
    _validate_backup(payload)
    if output is None:
        output = Path("backups") / f"{playlist['id']}-{now:%Y%m%dT%H%M%S%fZ}.json"
    path = Path(output)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Write on the same filesystem. A hard link publishes atomically and fails
    # if another process claimed the output path while we were writing.
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                       prefix=".backup-", delete=False)
    try:
        with temp:
            json.dump(payload, temp, indent=2, ensure_ascii=False, allow_nan=False)
            temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
        os.link(temp.name, path)
    finally:
        os.unlink(temp.name)
    return path


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field in backup.")
        result[key] = value
    return result


@dataclass
class BackupPlan:
    playlist: dict
    entries: list
    skipped: list

    @property
    def uris(self):
        return [row["uri"] for row in self.entries]


def read_backup_plan(path: Path) -> BackupPlan:
    """Validate all rows, including skipped ones, before extracting write requests."""
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    _validate_backup(data)
    entries, skipped = [], []
    for row in data["items"]:
        if row["issue"] == "local" or row["uri"] is None:
            skipped.append(row)
        else:
            entries.append(row)
    return BackupPlan(data["playlist"], entries, skipped)


def read_backup(path: Path):
    """Keep the original tuple interface for callers that only need counts."""
    plan = read_backup_plan(path)
    return plan.playlist, plan.uris, len(plan.skipped)


def compare_restoration(expected, positions, entries):
    """Match occurrences in order, even when the same URI appears many times."""
    actual = []
    for index, entry in enumerate(entries, 1):
        try:
            uri = playlist_item_uri(entry)
            if not uri:
                raise ValueError
        except ValueError:
            raise ValueError(f"Unverifiable item at destination #{index}.") from None
        actual.append(uri)
    if expected == actual:
        return []

    # Pair each expected occurrence with the next occurrence of that URI.
    # A missing entry alone should not label the entire following list reordered.
    remaining = defaultdict(deque)
    for index, uri in enumerate(actual, 1):
        remaining[uri].append(index)
    differences = []
    matched = []
    for position, uri in zip(positions, expected):
        if remaining[uri]:
            matched.append((position, uri, remaining[uri].popleft()))
        else:
            differences.append(f"Missing backup #{position} ({uri}).")
    for uri, indices in remaining.items():
        for index in indices:
            differences.append(f"Extra destination #{index} ({uri}).")
    for (position, uri, index), ordered in zip(matched, sorted(m[2] for m in matched)):
        if index != ordered:
            differences.append(f"Reordered backup #{position} ({uri}) at destination #{index}.")
    return differences
