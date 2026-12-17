# Technology stack

[Project plan](README.md) · [Architecture](architecture.md) · [Decision 0001](decisions/0001-local-application.md)

**Agreed starting point.** Keep the existing Python logic and offer a lightweight local web experience. The table describes target choices for later implementation. For CLI installation, follow the [repository README](../README.md) for the checked-out revision. The [development workflow](development-workflow.md#starting-point) distinguishes the merged CLI from the unreviewed prototype.

| Responsibility | Choice | Reason |
| --- | --- | --- |
| Application language | Python | Reuse Spotify integration, matching logic and classifier tests. |
| Web and API transport | FastAPI | Share application operations between web routes and a future JSON API. |
| Initial interface | Jinja2 and HTMX | Render lists and update selected parts of the review screen with a small client. |
| Styling | Tailwind CSS | Maintain consistent, responsive controls and tables. |
| Validation | Pydantic | Validate Spotify responses, rule settings and proposed changes at boundaries. |
| Local persistence | SQLite | Run on one Mac without a separate database service. |
| Data access and migrations | SQLAlchemy and Alembic | Manage schema changes for permitted application data and support a later database migration. |
| Python tooling | uv | Manage the environment, dependencies and reproducible installs when M2 introduces it. |
| Testing | pytest and Playwright | Exercise rules and HTTP behavior offline, then test the browser review workflow. Preserve existing unittest cases. |
| Formatting and types | Ruff and Pyright | Keep style and contract checks repeatable. |

## When to add complexity

| Trigger | Decision to evaluate |
| --- | --- |
| Persistent multi-user access or measured contention across writers | Move application state to PostgreSQL and test migration, rollback and account isolation. |
| Complex asynchronous interactions become hard to maintain in templates | Evaluate React and TypeScript against the existing API. Keep domain rules in Python. |
| Users need schedules while the Mac is offline | Evaluate an authorized hosted process, operational cost and Spotify access requirements. |
| Long-running tasks routinely block the interface | Add job execution with progress, cancellation and recovery. Start with one writer per target. |
| The responsive website cannot meet a specific device need | Evaluate a dedicated desktop or mobile client using the same API. |

Use [continuous measurements from M2](development-workflow.md#performance-checks) and observed write failures to guide infrastructure decisions. Assess deployment at M14.5 before enabling remote features. Reassess at M20 with actual demand, cost and reliability data. Changing languages cannot raise Spotify's account quotas.
