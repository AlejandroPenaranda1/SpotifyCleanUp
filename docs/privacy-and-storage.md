# Privacy, credentials and storage

[Project plan](README.md) · [API feasibility](spotify-api.md) · [Data model](data-model.md)

**Review baseline · 15 December 2026.** Spotify [announced](https://developer.spotify.com/blog/2026-12-08-updates-to-spotify-for-developers) that the updated terms apply to existing developers from 7 January 2027 and to new developers at sign-up. Design for those conditions now. Recheck the operative terms before enabling each affected workflow.

The [M1.5 assessment](roadmap.md#m15-feasibility-review) must distinguish technical access from permitted use. Document retention, deletion controls and unsupported recovery paths before adopting storage or backups. Revisit privacy and account isolation at M14.5 before remote features.

## What lives where

| Data | Intended treatment |
| --- | --- |
| User-written preferences and recipes | Persist locally in SQLite while useful to the user. Provide edit and delete controls. |
| App credentials and per-user tokens | Keep outside version control, exports and logs. Separate account grants. Use an appropriate protected credential store for each deployment. |
| Spotify titles, artwork, artist information and playlist contents | Read for the requested task. Keep only the temporary cache essential for delivery and clear it promptly when the need ends. |
| Vocal-language choices | A recipe may save the user's language and instrumental settings. Keep manual recording confirmations in the current preview only. Verify each evidence source before use. |
| Pins, exclusions, playlist references and group contributions | Review any Spotify-derived or account-linked data separately. Start with session-only choices where persistent use is unverified. |
| Pending Changes | Keep draft details scoped to the user and task. Invalidate stale versions, expire abandoned proposals and remove details when no longer needed. |
| Activity and recovery | Retain minimal permitted operational details. Limit recovery to supported actions. Assess export scope, destination and retention before enabling backups. |

The [Developer Terms](https://developer.spotify.com/terms) restrict persistent storage of Spotify content and processing of personal data. A local database or a user-selected file does not automatically make retention permissible.

## Consent and account controls

- Tell users which data the feature needs, who may see the output, and how to disconnect. Present the applicable privacy notice before connection.
- Request only necessary permissions. Keep each person's Liked Songs private. Group members see contributions approved for the shared playlist.
- Disconnect stops scheduled work, invalidates the account's pending approvals and removes its authorization. Aim for immediate deletion of controlled personal data. The updated terms require completion within five days of disconnection.
- A participant can withdraw an unpublished contribution. Recalculate affected proposals before publication. Explain that an existing playlist on Spotify is a separate object under its owner's control.
- Preserve Spotify attribution and links for displayed Spotify content. Follow [Spotify's design guidance](https://developer.spotify.com/personal/documentation/design).

## Decisions requiring verification

1. **Existing cache and export prototype.** Review the 90-day artist cache, general exports and playlist JSON backups. Confirm which uses are permitted and document cleanup. Avoid adopting existing durations as product requirements.
2. **Analysis and suggestions.** The [Developer Policy](https://developer.spotify.com/policy) contains broad restrictions on analysis, user profiling and AI ingestion. Review matching, classification, rotation and cross-account selection against the intended use. Keep the product user-directed. Exclude inferred taste profiles and sending Spotify content to AI models.
3. **Schedules.** Review automated access before running unattended reads or writes. A local reminder that opens a review on request is a separate option.
4. **Group Mix.** Confirm the permitted scope of participant-authorized filtering and sharing. Offer direct selection of a few songs if automatic filtering is unsupported. Consent to read a library does not grant blanket permission to share it.

Document the outcome of each review and any resulting limits in the affected feature specification. A technical endpoint alone cannot establish policy approval.
