# Pending Changes, verification and recovery

[Project plan](../README.md) · [Architecture](../architecture.md) · [Interface](../user-experience.md)

**Agreed.** Pending Changes is the shared review screen for edits. A user can prepare several operations, inspect their combined effect, decline suggestions and apply only the approved selection. A preview never changes a Spotify playlist or library.

## Delivery checkpoints

**M5A** covers proposal creation, dry run, review, validation, execution and read-back. Verify that a stale target blocks execution and a declined row stays untouched.

**M5B** independently checks [backup and recovery](#recovery), including failure paths. A verified edit alone cannot establish that a restore will work.

## What the user sees

Group actions by connected account and selected destination. Show the operation, source, destination, owner, visibility and before/after counts. Each row explains which song is affected, why it is proposed, and whether it is protected or uncertain.

| Example request | Review unit | Decision |
| --- | --- | --- |
| Clean up a single and an album copy | One recording pair with the earlier addition marked | Keep either edition, keep both or defer |
| Replace an unavailable item | One original and one candidate | Accept the substitution, request another or skip |
| Rotate a playlist | One linked removal and addition | Accept or decline the pair together |
| Create a playlist | One named destination plus its proposed contents | Review the items, visibility and name before creation |

Before approval, explain which export, backup or recovery options are unavailable, why, and what cannot be recovered. If a requested backup is unavailable or fails, block the associated write.

Show **Apply selected changes** with an exact count. A bulk action must identify the destinations it covers. Protected rows and M8B duplicate removals require individual approval. Keep unsaving Liked Songs separate from playlist edits, with a specific confirmation that names the library impact.

## Proposed state transitions

| State | What happens next |
| --- | --- |
| Draft | The requested read and rule checks build an editable proposal. Incomplete input blocks the affected action. |
| Awaiting review | The user accepts, declines or defers rows. Cancelling leaves Spotify untouched. |
| Approved | Approval covers the connected account, actions, targets and versions. Switching accounts or changing any approved detail invalidates approval and requires a fresh review. |
| Stale | A source, target or permission changed. Refresh and show what changed before requesting approval again. |
| Applying | Recheck the target and perform bounded writes. Prevent a second click or competing writer from starting the same operation. |
| Verified | A fresh read confirms the intended result. Record the outcome and clear temporary details when their purpose ends. |
| Incomplete or unknown | Stop dependent actions. Show confirmed, pending and uncertain steps. Read Spotify before proposing any retry. |

## Conflicts within a review

A user might queue duplicate cleanup and rotation for the same song. Build one combined proposal per target before approval. Collapse identical additions, flag conflicting edits to the same entry and recalculate counts. A rejected replacement must never leave behind an approved removal.

**Proposed default.** Apply one playlist at a time. If an operation fails, stop and show the remaining work. Earlier verified changes may remain because Spotify applies each request separately.

## Recovery

At M5B, simulate a failed backup, a partially applied batch and a lost reply after an accepted write. Verify that no associated write follows a requested backup failure. Separate confirmed changes, remaining work and uncertain outcomes after a fresh read. Document unsupported recovery paths.

For every permitted backup, preserve order, repeated entries and placeholders at their original positions. For each supported restore, check that the preview and result report each skipped entry with its original position and reason. Never count a skipped entry as restored.

| Recovery check | Expected result |
| --- | --- |
| Back up a playlist containing A, a missing entry, A again and B | The backup contains all four slots, including a placeholder at position two. |
| Preview the restore | The preview lists A, A, B and explains the skip at position two. |
| Restore and verify | Confirm the new copy is private before populating it. Read back A, A, B and verify that the result reports one skipped entry at position two. |

- Before a supported edit, prepare the permitted recovery information. If a requested backup cannot be produced, stop before the write.
- If the playlist changes between preview and execution, discard stale positions. Follow the [Spotify version rules](../spotify-api.md#request-and-write-behavior).
- If an append or creation reply is lost, inspect the resulting state. Do not send the same write again until the outcome is known.
- Where possible, offer **Undo** as a new reviewed proposal against the current state. Preserve intervening manual edits. Explain when undo is unavailable.
- **Recovery limits.** A restore creates a new private copy after review. It cannot reproduce original addition dates, invited users, removed recordings or historical playback rights. Review [retention limits](../privacy-and-storage.md) before release.

## Acceptance checks

One declined row never changes Spotify. Two conflicting operations cannot be submitted together. A changed snapshot requires a new review. A timeout after a successful append does not duplicate it. A private playlist that comes back public receives no tracks. A partially completed run shows the exact remaining work.
