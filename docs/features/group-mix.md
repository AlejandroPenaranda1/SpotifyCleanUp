# Group Mix

[Project plan](../README.md) · [API feasibility](../spotify-api.md) · [Privacy and storage](../privacy-and-storage.md)

**Agreed goal.** Friends contribute a few songs each from their own Liked Songs. The group chooses a genre and can narrow the mix to a decade. The host previews one balanced playlist. Similar songs within the genre are an optional discovery idea.

**Dependencies.** [M1.5](../roadmap.md#m15-feasibility-review) assesses permitted cross-account use and genre evidence. M14.5 must identify a viable deployment for remote participants before M15 authorization and M16 invitations. Defer remote work if that decision is unresolved. M17 covers the mix and M18 covers preferences, voting and separate evaluation of discovery.

## Intended experience

1. The host starts a mix, chooses the genre, optional decade and desired number of songs per person, then invites participants.
2. Each participant connects their own Spotify account and explicitly chooses whether to use Liked Songs for this mix. The participant sees the intended use and audience before proceeding.
3. **Needs verification.** Where permitted, read that participant's Liked Songs on request using their own `user-library-read` grant. Find candidates for the selected genre. Each participant can approve or replace their contributions before anyone else sees them.
4. If genre evidence is incomplete, let the contributor confirm the genre or choose tracks explicitly. If a library scan is unavailable or impermissible, support direct selections or a playlist deliberately shared for this purpose.
5. Combine approved contributions, remove duplicate recordings from the output and preview the final list. Each member can withdraw unpublished choices. Rebuild the proposal when selections change.
6. The host explicitly selects a destination or creates a private playlist, reviews it in [Pending Changes](change-management.md) and approves publication. Participant libraries stay unchanged. Sharing access in Spotify is a separate action.

## Proposed contribution rule

Take one approved, eligible song per person in turn. Repeat up to the requested count. A recording contributed by two people appears once. Credit both contributions and give the participant whose turn was skipped another distinct pick if available.

For four people contributing five tracks each, aim for 20 distinct songs. If one person has only two qualifying songs and the others have five each, preview 17. Offer to invite additional picks or allow redistribution. Never quietly relax the genre or decade rule.

## Similar-song suggestions

**Exploratory.** Keep optional suggestions separate from the friends' contributions and off by default. A first experiment could search the selected genre and an explicitly chosen artist. Explain the matching criteria, require review and reject out-of-genre results. Label these as related catalog picks. Genre and artist filters alone cannot establish that two recordings sound alike.

Do not depend on a personalized recommendation endpoint, shared listening profiles or AI processing of Spotify data. Check the [Developer Policy](https://developer.spotify.com/policy) before advancing this experiment.

## Conditions to resolve before release

- Verify the permitted use of group filtering and sharing, artist genre coverage and withdrawal behavior. Permission to read a library alone does not establish that the group use is permitted.
- Verify the host's tier and the test group size. The [Personal tier](https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers) covers the owner and up to five other registered users.
- A local-only callback on the host's Mac cannot serve remote friends' browsers. Decide how authorized participants connect before implementing remote invitations.
- The host and other participants must never receive someone's complete Liked Songs list, credentials or rejected choices.

## Acceptance checks

A declined invitation contributes nothing. A user without write permission can contribute. Two releases of one recording produce one output song. With no genre matches, show the shortfall. Removing a participant invalidates the earlier proposal. Publishing edits only the chosen destination.
