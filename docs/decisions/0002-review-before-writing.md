# 0002 · Review and verify every change

**Accepted · 15 December 2026**

## Context

A playlist name can match multiple IDs. Another device can edit a playlist during review. A connection can fail after Spotify accepts a request. Each of these cases can cause an unintended write.

## Decision

A feature proposes changes against a selected target. A shared operation handles review, approval, validation, execution and verification. The first release requires explicit approval. A future automatic mode would need separate authorization, policy review and clearly bounded rules.

## Consequences

Every client needs a way to show the proposed result and handle a stale plan. The user can approve a subset without granting blanket access to all playlists. A retry may require a fresh read and a new preview. Direct writes from individual feature modules would make these guarantees difficult to test consistently.

Revisit the approval mechanism before introducing scheduling or multi-user publishing. Preserve the target selection and verification guarantees. See [Pending Changes](../features/change-management.md).
