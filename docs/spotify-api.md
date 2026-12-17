# Spotify API feasibility and integration

[Project plan](README.md) · [Privacy and storage](privacy-and-storage.md) · [Change management](features/change-management.md)

**Documentation review · 15 December 2026 · Personal tier.** The decisions here describe API capabilities and constraints. A live-account check and a permitted use case are both necessary before relying on an operation.

## Access and credentials

The [Personal tier](https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers) covers personal, non-commercial projects. It requires Premium for the owner and allows the owner plus up to five additional Spotify users registered in User Management. An invitation from this application alone cannot grant Spotify access. Public distribution requires a separate assessment of business registration, verification and Spotify approval.

- **Local user access.** Keep Authorization Code with PKCE and validate the returned state. Register `http://127.0.0.1:8888/callback` for the existing flow. A denial received at the callback ends login. A closed browser without a callback needs a timeout. See [PKCE](https://developer.spotify.com/personal/documentation/web-api/concepts/authorization-code-pkce-flow) and [redirect URIs](https://developer.spotify.com/personal/documentation/web-api/concepts/redirect_uri).
- **Public catalog.** Client Credentials can serve public requests from a process that can keep the secret private. Provide a market when the request lacks a user country. This flow cannot read a participant's Liked Songs.
- **Future hosting.** Use HTTPS and a separate authorization for each participant. A confidential server can use Authorization Code. Keep secrets server-side. Refresh when necessary and offer reauthorization after expiration or revocation. Check each app's refresh lifetime in the dashboard. See [authorization](https://developer.spotify.com/personal/documentation/web-api/concepts/authorization).
- **Permissions.** Request scopes for the chosen feature. A participant who only contributes tracks does not need playlist write access. Requesting the current CLI's full scope set for every login is a migration issue. Use the [scope reference](https://developer.spotify.com/personal/documentation/web-api/concepts/scopes) when adding commands.

## Capability and permission map

All paths below are relative to `https://api.spotify.com/v1`. Recheck field availability for the app's actual tier and authorized user.

| Task | API and scope | Design consequence |
| --- | --- | --- |
| Identify a connected user | [Current profile](https://developer.spotify.com/personal/documentation/web-api/reference/get-current-users-profile) via `GET /me` | Use only the identity fields needed. Compare the current profile ID with the playlist owner ID. |
| Read Liked Songs | [Saved tracks](https://developer.spotify.com/personal/documentation/web-api/reference/get-users-saved-tracks) via `GET /me/tracks` with `user-library-read` | Follow all pages. Keep each save date. Each user's own authorization determines whose library is returned. |
| Select a playlist | [Current user's playlists](https://developer.spotify.com/personal/documentation/web-api/reference/get-a-list-of-current-users-playlists) via `GET /me/playlists` | Request `playlist-read-private` for private content and `playlist-read-collaborative` when needed. Separate owned from followed playlists. |
| Read contents | [Playlist items](https://developer.spotify.com/personal/documentation/web-api/reference/get-playlists-items) via `GET /playlists/{id}/items` | Preserve occurrences, null slots, local files and dates. Some addition dates can be missing. Handle account-specific restrictions. |
| Create a playlist | [Create playlist](https://developer.spotify.com/personal/documentation/web-api/reference/create-playlist) via `POST /me/playlists` | Request `public=false` by default. Read back the ID and visibility before adding content. |
| Edit items | [Add](https://developer.spotify.com/personal/documentation/web-api/reference/add-items-to-playlist), [remove](https://developer.spotify.com/personal/documentation/web-api/reference/remove-items-playlist) or [reorder](https://developer.spotify.com/personal/documentation/web-api/reference/reorder-or-replace-playlists-items) via `/playlists/{id}/items` | Use `playlist-modify-private` or `playlist-modify-public` for the target. Add and remove batches have a 100-item limit. |
| Change Liked Songs | [Save](https://developer.spotify.com/personal/documentation/web-api/reference/save-library-items) or [remove](https://developer.spotify.com/personal/documentation/web-api/reference/remove-library-items) via `/me/library` with `user-library-modify` for tracks | Require a separate library action. Send up to 40 URIs per request. |
| Find another release | [Search](https://developer.spotify.com/personal/documentation/web-api/reference/search) via `GET /search` | ISRC and genre filters are available for track search. A match needs verification before replacement. |

## Where evidence runs out

| Feature | What can go wrong | Product response |
| --- | --- | --- |
| Duplicate detection | Different IDs can represent the same recording. An ISRC can be missing. | Require reliable evidence for a single/album pair. Keep uncertain entries and show why. |
| Precise removal | A repeated URI can represent several playlist positions. | Verify that one intended occurrence can be removed while preserving the others and their order. Block ambiguous M8B removals. |
| Vocal language | The [track schema](https://developer.spotify.com/personal/documentation/web-api/reference/get-track) and [search filters](https://developer.spotify.com/personal/documentation/web-api/reference/search) list no vocal-language field or filter in the supplied 17 December 2026 review. Market describes availability. | Assess permitted recording-specific sources at M1.5. Explain gaps in coverage and offer manual confirmation for this preview. Keep [automatic detection](features/vocal-language.md) disabled until validated. |
| Availability | `is_playable` can be absent. A null item can lack title and artist. | Keep unknown and local entries separate from confirmed problems. Never promise recovery of a lost title. |
| Decades | An album date may be a reissue date. | Label the date as the edition date. Leave unknown dates out of strict ranges. |
| Genre rules | The [Personal artist response](https://developer.spotify.com/personal/documentation/web-api/reference/get-an-artist) does not document a guaranteed genre list. A search filter cannot label an arbitrary library. | Show uncertainty. Allow explicit participant selections. Never assume every track has a genre. |
| Rotation | Oldest membership differs from listening frequency. | Order eligible tracks by playlist addition date. Full listening history is unnecessary. |
| Group Mix | One token cannot read friends' private libraries. Access does not authorize profiling. | Obtain independent authorization, opt-in and contribution review. Validate permitted processing before using Liked Songs across accounts. |
| Similar songs | Genre matches do not establish musical similarity. | Keep discovery optional and separate. No dependency on a recommendation endpoint or a model trained on Spotify data. |
| Automated refresh | Scheduled collection and processing require review against current terms. | Start with an explicit request and a preview. Evaluate reminders before unattended work. |

## Request and write behavior

1. Read complete pages, following Spotify's continuation URLs. Treat a malformed or partial page as an incomplete read. Never treat a failed lookup as an empty playlist.
2. On a short rate limit, honor `Retry-After` with a bounded retry count. On `QUOTA_EXCEEDED`, stop the affected work and surface the next possible attempt. Personal quotas are shared across the developer's apps. See [quotas and rate limits](https://developer.spotify.com/personal/documentation/web-api/concepts/rate-limits-personal).
3. Re-read the owner, visibility and snapshot before execution. [Spotify snapshots](https://developer.spotify.com/personal/documentation/web-api/concepts/playlists) support version-aware removal and reordering. Additions operate on the latest playlist. A snapshot check cannot guarantee an atomic edit.
4. After an ambiguous create or append, check the actual state before any new request. Verify the resulting membership and order. Record unconfirmed work separately from rejected work.

## Compatibility checklist

M1 records offline prototype results and outstanding account checks. Use this map as a baseline for the [nine-area M1.5 review](roadmap.md#m15-feasibility-review) before major implementation. At M1.5 and before each dependent feature, record the review date, tier, endpoint, scope, tested response shape, fallback and remaining live checks. Date each evidence review independently of roadmap revisions. Use synthetic examples in Git.

- Recheck the [December 2026 changes](https://developer.spotify.com/personal/documentation/web-api/references/changes/december-2026) and later changelogs. Treat the earlier February migration as the historical baseline.
- Verify the reported public/private discrepancy using a disposable playlist only after authorization. Check the API result and Spotify's [privacy and profile controls](https://support.spotify.com/us/article/playlist-privacy-and-access/) independently.
- Verify actual genre coverage, restriction flags, expired login behavior and snapshot changes. Exercise quota errors with fixtures rather than consuming the live quota.
- Review [data handling](privacy-and-storage.md) before introducing exports, cross-account processing or scheduled operations.
