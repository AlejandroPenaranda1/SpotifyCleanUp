# SpotifyCleanUp

**[Project plan and feature specifications](docs/README.md)** · [Roadmap](docs/roadmap.md) · [Pending Changes](docs/features/change-management.md)

**M1 complete · M1.5 next.** The [CLI adoption review](docs/reviews/m1-cli-adoption.md) records the offline checks for previews, guarded playlist updates, availability scans, backups and private-copy restoration. Live account checks still require separate authorization. The local website and Pending Changes workflow remain planned.

A Python CLI for organizing Liked Songs into playlists by release year, decade or classical music. It can also find unplayable entries, back up a playlist you own and restore a separate copy. Run an organizer with `--dry-run` to see the target and proposed additions before making changes.

## Set up

1. Create an app in the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard). On the [Personal tier](https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers), the owner needs Premium and can add up to five other Spotify users in User Management.
2. Register `http://127.0.0.1:8888/callback` as a redirect URI. Use the IP address exactly as shown. Spotify rejects `localhost`. See [Redirect URIs](https://developer.spotify.com/personal/documentation/web-api/concepts/redirect_uri).
3. From the project root, install the dependencies in a Python 3.9+ virtual environment. Use a currently supported Python with OpenSSL if your system Python reports a LibreSSL warning.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python setup.py
```

Setup creates an owner-only `.env` template on macOS and Linux. It leaves existing files and their permissions unchanged. Keep this file out of Git. For personal use, set your client ID and keep the registered redirect URI. Leave the secret blank.

```dotenv
CLIENT_ID=your_spotify_client_id
CLIENT_SECRET=
REDIRECT_URI=http://127.0.0.1:8888/callback
```

Set `CLIENT_SECRET` only for public catalog searches using Client Credentials, including the interactive search commands. Personal commands use [Authorization Code with PKCE](https://developer.spotify.com/personal/documentation/web-api/concepts/authorization-code-pkce-flow). They open Spotify in your browser when needed. A denial returned to the callback ends login immediately. Closing the browser without a callback leaves the CLI waiting for up to five minutes.

The local client caches one login in `~/.config/spotify-cleanup/tokens.json` with owner-only permissions on macOS and Linux. It refreshes automatically and can prompt again if Spotify rejects the refresh. The current CLI requests both read and write scopes on login, even for previews. Check the active account before making changes.

```sh
python cli.py my-profile
python cli.py my-playlists
python cli.py --help
```

## Preview changes

Start with a single year range. The decade command produces **one playlist per year** that has matching tracks. Year ranges use the album release date, so a reissue may be assigned to its reissue year. Classical music is excluded by default. Use `--include-classical` with the year-range command to include it.

All three organizers validate every returned Liked Songs page before date filtering, classification, destination selection or backup creation. This includes previews. A conflict on the last page stops the entire command, even for an earlier year. The error identifies the one-based source position. Check that entry in Spotify before retrying.

Liked Songs contains only tracks, so a bare ID is sufficient there. Legacy `track` and current `item` wrappers are supported. If both appear, their identities and shared metadata must agree. Conflicting IDs, URIs, local-file flags or item types stop the command. Valid local files, missing slots and entries without a usable identity remain excluded from additions.

```sh
python cli.py create-year-range-playlist --start-year 1980 --end-year 1989 --dry-run
python cli.py create-decade-playlists --decade 1990 --dry-run
python cli.py create-classical-playlist --dry-run
python cli.py create-playlist --name "Road trip" --dry-run
python cli.py add-to-playlist --playlist-id PLAYLIST_ID --track-uris "spotify:track:TRACKID" --dry-run
python cli.py interactive --dry-run
```

Replace `PLAYLIST_ID` and `TRACKID` with Spotify IDs. The playlist table shows IDs. In a Spotify link the ID is the part after `/playlist/` or `/track/` and before any `?`.

- **Dry run** shows proposed additions with track names and artists for organizer commands. It allows Spotify reads, login, token refresh and genre caching. It makes no playlist or library changes and writes no backup, even with `--backup`. A later live run reads Spotify again.
- **Year, decade and classical commands** look for one owned private playlist with the exact name. A single same-name private playlist can still be one you created by hand. Check the target ID. Multiple owned matches, unknown visibility or a public match stop the operation.
- **Organizer membership** uses the exact catalog URI. A valid track or episode URI works even when the separate ID is missing. In mixed playlists, an ID alone needs a type. An episode and a track with the same ID are distinct. Conflicting fields or an unresolved catalog entry stop review and execution, with or without a backup. Local files, missing slots and existing repeats stay in place. Liked Songs with no usable identifier are skipped. Different releases with different track IDs stay distinct.
- **Direct commands** use private playlists by default. `create-playlist` creates a new playlist. `add-to-playlist` appends comma-separated track or episode URIs in order, including duplicates, to a playlist you own. For an owned public playlist, pass `--public` on both preview and execution. This flag requires a public destination and never changes visibility. Organizers and restores use private destinations.
- **Applying changes** requires running the command without `--dry-run`. Use `--backup` on an organizer or direct append to save the contents of an existing owned target before a write. A failed backup stops that write. New playlists and unchanged playlists need no backup.

### Privacy and interrupted operations

New playlists request `public=false` unless `create-playlist --public` is used. A previous account run showed public playlists despite the private request. Spotify [documents the visibility field](https://developer.spotify.com/personal/documentation/web-api/concepts/playlists). The client now reads the playlist back and stops before adding songs if it cannot confirm the requested visibility. An empty playlist may already exist. Check **Make private** in Spotify, especially if the app and API disagree. [Playlist privacy and profile visibility](https://support.spotify.com/us/article/playlist-privacy-and-access/) have separate controls.

**Name selection.** Each organizer target, including each year of a decade, starts with a fresh, complete playlist listing. The CLI compares ordered IDs, owners and names across pages, including followed playlists. It takes one more complete listing for a preview or unchanged result, or one before each creation or append attempt, including retries after explicit rejection. Creation requires two consistent listings showing no owned match. Before population, the only allowed inventory change is the newly created playlist. If the listings disagree, the CLI stops without looping until they agree. Earlier acknowledged work remains in place.

**Snapshot protection.** Playlist writes run in batches of up to 100. The CLI checks ID, owner, name, visibility and snapshot around a requested backup read and again before each batch. A backup never replaces the selected version. Only an acknowledged batch advances the expected snapshot. A mismatch or failed batch stops further writes.

These reads consume quota and cannot lock Spotify. Two listings can return the same stale view, and another edit can land between the last check and a write. Delayed visibility of a newly created playlist or updated snapshot can also stop population. Inspect the destination before trying again.

**Liked Songs writes.** The Python save and remove methods accept individual track IDs containing only ASCII letters and digits. They check the entire input before authentication or submission. A URI, separator, whitespace or invalid value anywhere in the list leaves all items unattempted, even beyond the first batch of 40.

### Reading a write report

The client counts each requested item once. Creation has its own one-operation report. An organizer reports already-present tracks, duplicate inputs and skipped tracks separately. Restore also reports skipped slots. When a membership check fails, the organizer cannot determine how many candidates were already present.

| Outcome | Meaning |
| --- | --- |
| Acknowledged | Spotify returned a valid success response. Restore reports its independent membership and order check separately. |
| Rejected | Spotify explicitly refused the request. This includes a rate limit or expired login when a safe retry cannot proceed. |
| Uncertain | The request may have taken effect. Examples include a lost reply, server error or invalid snapshot in a success response. |
| Not attempted | The client stopped before submitting these items, for example after a failed backup or a change of destination. |

For example, if the second reply is lost during a 201-item append, the report shows 100 acknowledged, 100 uncertain and 1 not attempted. Positions 101–200 may already be in the playlist. Positions refer to the ordered write requests after selection and skips. The decade command also lists completed years, the interrupted year and years still to start.

**Inspect Spotify before retrying.** A new playlist can already exist even if population failed. Check the reported destination ID, visibility and contents before running a command again. Direct appends can duplicate items and each restore creates a new copy. The client never automatically replays ambiguous creates, additions, removals or library changes. It limits retries to safe reads and explicit rejections such as a short rate limit or a 401 followed by successful authentication with the same account. An account change requires a fresh invocation.

Commands exit with `0` for success, a valid preview or a legitimate no-change result. Failures, cancellations, incomplete operations and uncertain writes exit nonzero, including read and export failures. Earlier acknowledged writes can remain in place.

### Migrating Python callers

- Playlist and library write reports replace `succeeded` and `failed` with `acknowledged`, `rejected`, `uncertain` and `not_attempted`. These sum to `total`. Check `errors` even when every item was acknowledged. Validation and authentication can also raise before a report is available.
- `create_playlist` returns a one-operation report. Read `playlist_id` for the returned ID and `playlist` for validated metadata. Creation can be acknowledged even if validation fails. When creating and populating a playlist, check the nested `creation` report separately from the addition counts.
- For organizers, replace `track_count` with `acknowledged` for additions and check for a `creation` report instead of a `created` flag. Keep `skipped`, `duplicates` and `already_present` separate. A successful preview has zero requested writes and lists proposed additions in `planned_uris`.
- Only restoration independently compares ordered contents. Check `verification` for `verified`, `incomplete`, `uncertain` or `not_attempted`. Acknowledgement alone cannot establish membership.

## Find missing or unplayable songs

Choose one source. These commands only read Spotify data.

```sh
python cli.py find-unavailable --playlist-id PLAYLIST_ID
python cli.py find-unavailable --all-owned
python cli.py find-unavailable --liked
```

The report shows one-based positions in Spotify's returned order. It retains empty slots so later positions remain accurate. A catalog URI identifies a recording even if its separate ID is absent. Identity alone gives no playback guarantee. Local files, unresolved identities and empty slots are counted separately from explicit playback failures.

| Report label | Meaning |
| --- | --- |
| `unplayable` | Spotify explicitly returned `is_playable=false`. |
| `restricted` | Spotify returned a restriction such as market, subscription or explicit-content settings. |
| `placeholder` | Spotify returned a null item. Its old title or artist may no longer be available. |
| `local` | A local file may play on a device with the file. |
| `unknown` | The entry lacks a usable URI and typed ID. A bare ID in a mixed playlist cannot distinguish a track from an episode. |
| `unconfirmed` | Spotify omitted clear playback evidence or returned malformed restrictions. An available-markets list alone cannot establish playback. |

Playback can depend on the signed-in account. [Get Playlist Items](https://developer.spotify.com/personal/documentation/web-api/reference/get-playlists-items) does not always return `is_playable`. Missing flags do not prove availability or removal. The scanner can only report entries Spotify returns. It never removes or replaces songs. An unreadable playlist or a quota error stops the scan with an error.

## Back up and restore

```sh
python cli.py backup-playlist --playlist-id PLAYLIST_ID --output backups/eighties.json
python cli.py restore-playlist backups/eighties.json --dry-run
```

Omit `--output` to generate a timestamped file in `backups/`. Backups are explicit personal JSON exports of your own playlist metadata. They preserve order, repeated URIs, available titles, artists, dates added, local entries and missing slots. They contain no audio or login tokens. Keep exports private and delete them when no longer needed.

Backup and scan use the same identity checks as restoration verification. A valid track or episode URI is enough, as is an ID with its explicit item type. A track and episode sharing an ID remain distinct. An unresolved slot keeps its position and available metadata with a null URI and an explanation. The preview and restore command both report every skipped position and reason. Contradictory identity fields stop the scan or backup. A destination slot without a reliable identity prevents a verified restore.

The exporter checks ownership and the playlist snapshot around the full read. It validates the document, writes a private temporary file and publishes the completed file using a hard link. Existing names are never overwritten. Choose a filesystem with hard-link support. If a requested backup fails, the associated Spotify write stops.

**Inspect locally first.** `restore-playlist FILE --dry-run` validates the complete file without login or Spotify requests. It lists supported track and episode URIs with their original positions and explains each skipped slot. Local files and rows without a usable catalog URI are skipped. A backup containing only skipped slots can be inspected and will not create a copy.

The reader accepts complete `spotify-cleanup-playlist-v1` files, including older rows with a null issue and reason. It rejects missing, extra or duplicate fields, invalid timestamps, incomplete source metadata, unsupported issues, contradictory slots and malformed URIs, even on skipped rows. Older files missing visibility or snapshot information need a fresh export. Validation checks structure and consistency. It cannot prove who produced a file or detect every edit to its contents.

Earlier prototypes could turn a bare ID into a track URI. A v1 file does not record how the URI was obtained. If an older backup may contain such entries, compare it with the original playlist or make a fresh backup before restoring. Verification can only compare the new copy with the supported sequence recorded in the file.

**Restore a private copy.** After reviewing the preview, omit `--dry-run`. Use `--name` to override the default name. The CLI requires a new, empty, owned private playlist with a different ID from the source. It appends supported items in order, including repeats. Original addition dates, collaborators, followers and access to unavailable recordings cannot be restored. The original playlist and Liked Songs stay untouched.

After all writes are acknowledged, the client reads every page of the new copy. It checks the destination ID, account, owner, privacy, name and final snapshot around this read. The separate `verification` result has four possible values.

| Result | Meaning |
| --- | --- |
| `verified` | The ordered track and episode URIs match exactly, including repeats. Playback may still be restricted. |
| `incomplete` | The report identifies missing, extra or reordered occurrences. Identical URIs are paired in occurrence order. |
| `uncertain` | A read failed, destination metadata changed or an item could not be identified. |
| `not_attempted` | Creation, destination validation or population stopped before verification. |

Only a verified restore exits successfully. For any other restore result, inspect the reported destination before taking further action. The CLI leaves the copy in place and never automatically recreates it, replays ambiguous writes or rolls back changes.

## Classical music and artist quotas

The classifier in `classifier.py` uses genres from credited artists when available. Any matching classical genre wins. If any genres are known and none match, the track is treated as non-classical. When no genres are known, strict title, album, composer and ensemble rules apply. Tests cover catalog numbers, key signatures and false positives such as “Mambo No. 5”.

Year-based organizers select release dates before requesting genres. Artist IDs are deduplicated across credits. The CLI reports artist coverage, request counts and the number of tracks using fallback rules. Use the single-track debug commands to inspect each credit and the evidence behind the decision.

| Artist evidence | How the classifier uses it |
| --- | --- |
| Fresh | Use the returned labels. One classical match on any credit is sufficient. |
| Empty | Spotify returned an empty list. No label contributes to the decision. |
| Missing | The genre field or artist ID was absent. Other credits and fallback rules remain usable. |
| Expired | Ignore old labels, including when a refresh is blocked or fails. |
| Blocked | Mark the lookup unresolved and report the wait and any other requests in flight at the stop. |
| Unavailable | The artist request returned 404. Classification can use other evidence. |
| Failed | A request failed or returned malformed data. Inspect the partial classification and retry before writing. |

With incomplete coverage, a known pop genre still takes precedence over a classical-looking title. An artist with no usable genres cannot override another artist's labels. Classification changes never automatically remove existing playlist entries.

The local cache at `~/.config/spotify-cleanup/artist_genres.json` keeps usable labels and confirmed empty lists for a **provisional 90 days** pending M1.5. Older cache entries containing empty lists are rechecked because the previous format also used them for missing data and unavailable artists. Missing fields and 404s are remembered for the current client only. Failed lookups can be retried. Completed results and active artist blocks survive a normal interruption or restart.

Concurrent instances sharing this cache on macOS or Linux use a private `artist_genres.json.lock` file. Leave it in place. Each writer waits up to two seconds for the lock, reloads the file, keeps the newest valid evidence per artist and the longest active block, then atomically replaces the cache. Equal timestamps favor the published evidence. A lock or publication failure stops the operation. A forced exit can leave a private temporary file and lose unpublished results. The operating system releases the lock on exit.

The lock covers local publication only. The client checks for newly published blocks before further artist requests and retries. Requests already admitted can finish, and two processes can start the same lookup before either publishes a result. Coordination requires a shared local cache and cooperating clients. It does not extend to other machines or older clients. Spotify's actual quota scope and permitted retention remain open for M1.5.

```sh
python cli.py analyze-saved-tracks
python cli.py decade-breakdown
python cli.py debug-saved-track --track "Mambo No. 5"
python cli.py debug-classical-playlist
```

The last command revisits all Liked Songs and can use considerable quota. A short rate limit honors `Retry-After` with at most five retries per request. A wait over 120 seconds, exhausted retries or an explicit `QUOTA_EXCEEDED` stops new artist requests. Requests already in flight can finish. After the reported wait, rerun the command to refresh unresolved artists. See [Spotify quotas and rate limits](https://developer.spotify.com/personal/documentation/web-api/concepts/rate-limits-personal).

**An interrupted classification can still produce a read-only summary.** A quota stop, failed lookup or evidence expiring during the scan gives a nonzero exit. Dependent organizers stop before playlist inventory, backups or writes, including during previews. Missing optional metadata, confirmed empty lists and 404s alone allow fallback. The scope of Spotify's quota remains open for M1.5.

## Other commands and exports

```sh
python cli.py search-artist --name "The Weeknd" --export
python cli.py search-tracks --query "Blinding Lights" --limit 10 --export
python cli.py my-saved-tracks --limit 50 --export
python cli.py my-top-tracks --limit 20 --time-range medium_term --export
python cli.py interactive
```

Where available, `--limit` requires a positive integer. Omit it on `my-playlists` to list all playlists. Python callers can use `get_user_playlists(limit=None)` for the same behavior. Invalid limits fail before login, requests or export creation.

Catalog search counts distinct usable IDs in first-seen order. Empty slots still count toward page offsets, and overlapping pages do not duplicate results. A search can return fewer tracks if the catalog is exhausted. If a continuation fails, repeats, skips positions or conflicts with the reported total, the command exits nonzero without exporting partial results. The same applies if more results are needed beyond the client's maximum search offset of 1,000.

Artist albums, profile and playlist listings export JSON. Track lists export CSV. A playlist listing export contains summaries. Only `backup-playlist` captures the entries for `restore-playlist`. Interactive mode supports `search`, `tracks`, `profile`, `playlists`, `saved`, `top`, `create`, `help` and `quit`.

Personal JSON exports select profile identity fields or playlist summaries. CSV exports select track or artist metadata. The exporter removes nested credential fields, drops URLs with embedded user credentials and strips HTTP URL query strings and fragments. It preserves music and playlist names such as `Basic Instinct`, `Basic Channel` and `Bearer of Light`. A prefix alone cannot distinguish a credential from a title in a display field. Keep secrets out of those fields and treat the files as private.

Exports use a private temporary file and publish the completed file with an exclusive hard link. This requires a filesystem with hard-link support. Generated names receive a numeric suffix on collision, even within the same second. A caller-supplied filename must be unused. Export and setup failures return a nonzero exit code.

## Development and verification

```sh
python -m unittest discover -s tests -v
python -m pip check
```

The tests use simulated responses and temporary files. They need no Spotify login. `spotify_client.py` contains authentication, HTTP, playlist operations and library methods. `playlist_tools.py` handles availability and backup files. `cli.py` exposes the commands. `data_exporter.py` provides general-purpose exports.

The `spotify-2026-api` branch merged into `main` in commit `a7de217`. Its three commits covered PKCE login, the [2026 API changes](https://developer.spotify.com/personal/documentation/web-api/references/changes/february-2026) and classical detection with repeatable organizer runs. The merged revision contained 17 classifier test methods. Current playlist creation uses `POST /me/playlists`, playlist operations use `/playlists/{id}/items`, and the Python library write methods use `/me/library` in batches of 40.

**Live checks still outstanding** include the reported visibility mismatch, playlist removal, saving and removing Liked Songs, decade and classical updates, interactive login and the new scan, backup and restore commands. Start with read-only checks and dry runs. For live write tests, use a separate playlist and verify its visibility in Spotify.
