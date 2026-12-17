# Library management and playlist ownership

[Project plan](../README.md) · [Pending Changes](change-management.md) · [Rotation](playlist-rotation.md)

## Choose the destination first

**Agreed.** The user chooses the playlist to modify before any edits are proposed for it. Opening a library, scanning for issues or selecting a source grants no write approval.

1. Show the connected account and available playlists. Display title, owner, visibility, item count and a Spotify link or ID to distinguish identical names.
2. Choose one existing playlist by ID, or explicitly choose **Create new playlist** and provide its name. New playlists request private visibility by default.
3. Choose an operation. Retain the selected ID through preview and execution. If multiple destinations are needed, list and approve each one.
4. Recheck account, owner, visibility and version before applying. A renamed or changed target needs a fresh review. Never silently substitute another playlist.

Liked Songs is its own destination. A cleanup inside a playlist cannot unlike the song, and a library cleanup cannot remove occurrences from playlists.

## Protecting manual curation

**Proposed default.** Let the user explore suggestions freely. Protect intentional choices at the point where a song could leave the playlist.

| Choice | Result |
| --- | --- |
| **Keep this time** | Decline just this change. The track is eligible again when the user asks for another rotation. |
| **Pin** | Keep the song in this playlist until the user unpins it. Exclude it from rotation, duplicate removal and substitution. |
| **Allow rotation** | Mark a selection as eligible for suggested swaps. Approval is still required. |
| **Protect playlist** | Make the whole playlist read-only in the application until the user changes that setting. |

**My recommendation for existing playlists.** Treat hand-picked entries and entries of unknown origin as protected from bulk removal. They can still appear in a requested rotation under **Needs individual review**. A user can approve that exact pair or deliberately mark a selection as rotatable. Pinned entries never appear as outgoing suggestions.

A playlist owner can add a song in Spotify or through this app under the same account. Spotify's `added_by` alone cannot distinguish the two. When the application cannot reliably establish origin, default to the more protective treatment. See [retention constraints](../privacy-and-storage.md) before saving choices across sessions.

## First-release boundaries

- **Proposed.** Allow writes to playlists the connected user owns. Treat followed and collaborative playlists as read-only initially. Show the reason when access is limited.
- Preserve the relative order of untouched entries. Show any proposed reordering explicitly.
- Protect entries with ambiguous identity. If the available API operation might remove other occurrences, block that action and explain why.

## Acceptance examples

- Two playlists called “80s” belong to the same user. Selecting one never changes the other.
- A manually added song is the oldest entry. It can be reviewed individually. A bulk approval leaves it in place.
- A pinned track is also the newer half of a duplicate pair. Keep both and show the conflict. Never silently discard the earlier one.
- The user switches accounts during review. The previous account's proposal cannot be applied.
