# 0001 · Start with a local Python application

**Accepted · 15 December 2026**

## Context

The existing Python CLI already handles Spotify login and classification. The immediate need is a clearer way to review changes on one Mac. The product might later support a hosted group experience or a dedicated client.

## Decision

Keep one modular Python application. Serve the initial pages through FastAPI, Jinja2 and HTMX with Tailwind CSS. Use SQLite for permitted local state. Give the CLI and future clients access to the same application operations.

## Consequences

The team can preserve tested behavior and develop workflows without a second implementation. The local process must run for scheduled work. Real-time multi-user coordination may eventually require hosting and a database that handles more concurrent writers.

A TypeScript rewrite would duplicate the current Spotify integration during migration. A separate React frontend and PostgreSQL are viable later choices when interaction complexity or concurrent use justifies them. See the [stack](../technology-stack.md) for the criteria.
