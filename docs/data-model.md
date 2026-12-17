# Data model

[Project plan](README.md) · [Architecture](architecture.md) · [Privacy and storage](privacy-and-storage.md)

**Proposed design.** These logical objects describe the relationships the application needs. Some exist only while a user reviews a proposal.

## Distinguish the three dates

| Field | Meaning | Use |
| --- | --- | --- |
| Playlist entry `added_at` | When that occurrence joined this playlist | Keep the first occurrence of a duplicate in this playlist. Select the oldest eligible entries for rotation. |
| Saved track `added_at` | When the signed-in user liked the release | Keep the earliest save in Liked Songs. Filter by [date saved](features/smart-playlists.md#saved-date-example) or prioritize newly liked candidates. |
| Album `release_date` and precision | Release date of this edition, which may be a reissue | Apply year and decade filters. Never use as the user's save date. |

Compare timestamps in UTC and display them in the user's local time. Preserve missing dates as unknown. An undated entry cannot win an oldest-first decision by accident.

## Working objects

| Object | Essential information | Relationship |
| --- | --- | --- |
| Account connection | Local account key, provider reference, granted scopes, renewal status | One independent authorization per user. Credentials stay separate. |
| Playlist target | Account, playlist ID, display name, owner, visibility, snapshot ID | Re-read before writing. A name is a label, never the target key. |
| Playlist entry | Target, snapshot, position, item, date added, available attribution | Preserve each occurrence, including null items. Positions are meaningful only in their original version. |
| Saved entry | Account, track, date saved | A separate collection from every playlist. |
| Track | Spotify ID and URI, release type, title, artists, edition date, ISRC where supplied, duration and availability evidence | Several release IDs can represent one recording. Maintain the actual URI to edit. |
| Vocal-language evidence | Recording, known vocal languages, completeness, conflicts and instrumental status | Keep manual confirmations scoped to one preview. |
| Recipe | User-defined name, date basis, filters including supported language and instrumental settings, exclusions, desired count and contribution rules | Reusable settings. Each execution still requires a destination. |
| Protection | Owner's explicit pin or exclusion, target and scope of the choice | A pin for one playlist does not change others. |
| Proposal | Initiating account, target, version, source, requested rule, proposed actions, review state and expiry | One target per proposal. A review can contain several proposals. |
| Action | Type, affected entries, additions, explanation, dependencies, user decision and result | One rotation pair is one review decision. The corresponding API calls may complete separately. |
| Group session | Host, genre, optional decade, invitations, participant consent and approved contributions | Participant libraries remain private to their respective accounts. |
| Operation record | Local operation ID, status, counts, timestamps and recovery status | Limit retained details to what is needed and permitted. |

Example fields describe the information required during execution. Apply the [retention rules](privacy-and-storage.md) before persisting account links, pins, target references or operation records.

## Identity rules

- An exact Spotify URI identifies an item for a write. A matching recording code can help compare different editions. It cannot replace the URI in a change request.
- Two occurrences of the same URI may have different dates and different protection. Keep both until the selected operation can address them safely.
- A missing item keeps its position. Its title and identifier can remain unknown.
- A changed snapshot invalidates stored occurrence positions and the previous approval. Refresh the proposal before editing.
- A user's Spotify profile ID can be compared with the playlist owner ID. Keep that separate from the stable account-linking identifier described in Spotify's [May 2026 changes](https://developer.spotify.com/personal/documentation/web-api/references/changes/may-2026).
