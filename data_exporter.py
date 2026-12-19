"""Private, exclusive exports of Spotify data."""

import json
import re
from datetime import datetime
from typing import Any, Dict, List
from urllib.parse import urlsplit

import pandas as pd

from private_files import publish_private


# Also protect callers of the generic exporter. Normalize case and punctuation
# so nested accessToken, refresh_token and CLIENT-SECRET receive the same treatment.
_CREDENTIAL = re.compile(
    r"token|secret|credential|password|passwd|authorization|apikey|privatekey|"
    r"clientid|cookie|session|codeverifier|authcode|authorizationcode|^auth$|^headers$"
)
_DISPLAY_FIELDS = {"name", "displayname", "title", "artist", "artists", "album", "playlist",
                   "artistname", "albumname", "trackname", "playlistname"}


def _clean(value, field=""):
    """Keep music labels verbatim while filtering credential fields at every depth."""
    if isinstance(value, dict):
        cleaned = {}
        for key, child in value.items():
            normalized = re.sub("[^a-z0-9]", "", str(key).lower())
            if not _CREDENTIAL.search(normalized):
                cleaned[key] = _clean(child, normalized)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [_clean(child, field) for child in value]
    if isinstance(value, str):
        if field not in _DISPLAY_FIELDS and re.match(r"^\s*(bearer|basic)\s+", value, re.I):
            return ""
        if value.lstrip().lower().startswith(("https://", "http://")):
            url = urlsplit(value.lstrip())
            if url.username is not None:
                return ""
            return url._replace(query="", fragment="").geturl()
    return value


def _export(filename, prefix, extension, write):
    generated = filename is None
    if generated:
        filename = f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}.{extension}"
    return publish_private(filename, write, numbered=generated)


def _csv(rows, filename, prefix):
    # Reject nested objects in scalar columns instead of stringifying raw metadata.
    if any(isinstance(v, (dict, list, tuple)) for row in rows for v in row.values()):
        raise ValueError("Invalid metadata in CSV column.")
    frame = pd.DataFrame(_clean(rows))
    return _export(filename, prefix, "csv", lambda stream: frame.to_csv(stream, index=False))


class DataExporter:
    """Export only the selected account or catalog fields."""

    @staticmethod
    def export_to_json(data: Any, filename: str = None) -> str:
        return _export(filename, "spotify_data", "json",
                       lambda stream: json.dump(_clean(data), stream, indent=2, ensure_ascii=False))

    @staticmethod
    def export_profile(profile):
        return DataExporter.export_to_json({k: profile[k] for k in ("id", "display_name", "uri")
                                            if isinstance(profile.get(k), str)})

    @staticmethod
    def export_playlists(playlists):
        summaries = []
        for playlist in playlists:
            summary = {k: playlist[k] for k in ("id", "name", "uri", "public", "collaborative")
                       if isinstance(playlist.get(k), (str, bool))}
            owner = playlist.get("owner") or {}
            summary["owner"] = {k: owner[k] for k in ("id", "display_name") if isinstance(owner.get(k), str)}
            total = (playlist.get("items") or playlist.get("tracks") or {}).get("total")
            if type(total) is int:
                summary["items"] = {"total": total}
            summaries.append(summary)
        return DataExporter.export_to_json(summaries)

    @staticmethod
    def export_tracks_to_csv(tracks: List[Dict[str, Any]], filename: str = None) -> str:
        rows = []
        for track in tracks:
            album = track.get("album") or {}
            rows.append({
                "name": track.get("name", ""),
                "artist": ", ".join(_clean(artist["name"], "name") for artist in track.get("artists") or []),
                "album": album.get("name", ""),
                "duration_ms": track.get("duration_ms", 0),
                "duration_min": round(track.get("duration_ms", 0) / 60000, 2),
                "track_id": track.get("id", ""),
                "external_url": (track.get("external_urls") or {}).get("spotify", ""),
                "release_date": album.get("release_date", ""),
                "album_type": album.get("album_type", ""),
                "explicit": track.get("explicit", False),
            })
        return _csv(rows, filename, "tracks")

    @staticmethod
    def export_artists_to_csv(artists: List[Dict[str, Any]], filename: str = None) -> str:
        rows = [{
            "name": artist.get("name", ""),
            "artist_id": artist.get("id", ""),
            "genres": ", ".join(artist.get("genres") or []),
            "external_url": (artist.get("external_urls") or {}).get("spotify", ""),
            "type": artist.get("type", ""),
        } for artist in artists]
        return _csv(rows, filename, "artists")

    @staticmethod
    def create_summary_report(data: Dict[str, Any], filename: str = None) -> str:
        def write(stream):
            stream.write("SPOTIFY DATA SUMMARY REPORT\n" + "=" * 50 + "\n\n")
            stream.write(f"Generated on: {datetime.now():%Y-%m-%d %H:%M:%S}\n\n")
            for key, value in _clean(data).items():
                stream.write(f"{key.upper()}:\n")
                if isinstance(value, list):
                    stream.write(f"  Total items: {len(value)}\n")
                    if value and isinstance(value[0], dict):
                        for i, item in enumerate(value[:3]):
                            stream.write(f"  {i+1}. {item.get('name', 'N/A')}\n")
                        if len(value) > 3:
                            stream.write(f"  ... and {len(value) - 3} more items\n")
                else:
                    stream.write(f"  {value}\n")
                stream.write("\n")

        return _export(filename, "summary_report", "txt", write)
