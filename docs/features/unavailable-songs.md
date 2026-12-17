# Unavailable songs and suggested replacements

[Project plan](../README.md) · [Duplicate detection](duplicate-detection.md) · [Pending Changes](change-management.md)

**Agreed goal.** Help a user locate greyed-out songs and blank playlist entries, even if Spotify no longer returns a title. Keep detection read-only. Replacement is a separate reviewed action.

## Report what Spotify actually returns

Scan the selected collection in order. Retain null slots across page boundaries. Show the playlist, original one-based position, available title and artist, and the reason for each finding.

| Evidence | Display | Next step |
| --- | --- | --- |
| Null item | Missing entry · title unknown | Preserve its position. Offer manual review. |
| Explicit playback restriction | Restricted · reason when supplied | Explain whether the evidence concerns market, subscription or account settings. |
| `is_playable=false` | Unplayable for this account | Look for a supported alternative if enough identifying information remains. |
| Local file | Local · device dependent | Avoid treating it as a removed catalog recording. |
| Missing identifier or absent playback evidence | Unknown or unconfirmed | Avoid declaring the song deleted. |

Spotify can omit a playback flag or hide an item completely. A clean report means no confirmed issue in the returned entries. See [playlist items](https://developer.spotify.com/personal/documentation/web-api/reference/get-playlists-items).

## Replacement review

Use an available recording code to look for another release. Show the evidence, edition, duration and availability. If only a title survives, let the user search and choose. A blank placeholder with no identity cannot support an automatic match.

Preserve the original position where the API allows it. Show any ordering difference before approval. Verify the replacement before removing the old entry. If the original is unaddressable or the change could remove other occurrences, leave it for manual resolution. Never infer permission to alter Liked Songs.

## Acceptance checks

- A null slot at position 50 does not shift the displayed position of entry 51.
- A local file and a regional restriction appear under different reasons.
- An absent playback flag alone does not trigger a replacement.
- If no candidate is confirmed, the original stays. If the user rejects the candidate, nothing changes.
