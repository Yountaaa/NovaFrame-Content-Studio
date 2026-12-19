# Test report

**Run date:** 19 December 2026  
**Local environment:** Windows, Python 3.12.14  
**Result:** 30 automated tests passed; static Python and JavaScript syntax checks passed.

## What passed

- `python -m unittest discover -s tests -v` — 30 tests passed.
- `python -m compileall -q src tests` — all Python modules compiled.
- `node --check site/dashboard.js` — dashboard JavaScript syntax passed.
- `python -m novaframe.cli --help` — command-line entry point opened successfully.
- Mocked end-to-end pipeline simulation — processed a batch of ten distinct source-backed video records and exercised quality, review, retry, and publication controls.
- Daily generation-cap test — a second request after ten successful videos is blocked before rendering; the dashboard reports the remaining 24-hour generation quota.
- Source-shortage handling — the run report and dashboard explain when fewer eligible topics are available than requested.
- GitHub checkout-root test — installed CLI commands resolve `config.toml` from the checked-out project instead of Python's installation directory.
- Subtitle regression tests — all ten sample scripts fit the two-line mobile safe area; word content is preserved when a cue needs to split.
- Title-to-narration check — all ten sample titles now match a meaningful narration term, including short proper names such as “Sun”.
- Recovery test — a quarantined video can retry on a later run using the same stable ID and complete after a temporary voice failure.
- Workflow guard test — manual sample runs are blocked from every publishing and Instagram media-staging step.
- Local diagnostics test — credential presence is reported without printing credential values.
- Publication-claim test — an in-flight publication reserves its daily slot against another worker; failed attempts remain retryable.
- Publication dry-run test — eligibility preview performs no API call and makes no publication-state changes.
- Source provenance test — RSS publication dates, consultation timestamps, and claim-to-source links persist into the database/dashboard data.
- AI disclosure tests — YouTube and Instagram publishing requests carry their respective synthetic-content declarations.
- Publishing adapter tests — checked YouTube and Instagram flows, duplicate/retry behavior, missing credentials, and temporary Instagram media staging and cleanup without contacting either platform.

The unit tests also cover source allowlists and feed outages, language and number checks, subtitle layout, visual frame generation, narration adapter output, media metadata and decode gates, SQLite persistence and idempotency, review-mode publishing lock, quarantine after repeated quality failure, and dashboard/API statistics separation.

## What these results do not establish

- The ten-item pipeline test mocks speech synthesis, FFmpeg rendering, and the external platform APIs. It verifies coordination and safety rules; it does **not** create or watch ten finished MP4 videos.
- The daily generation count is tracked in the local SQLite state restored from the GitHub Actions cache. The workflow prevents overlapping runs, but a cache restore/save is not a transactional database shared by multiple independent deployments.
- This local environment did not have FFmpeg/FFprobe or Piper installed, and package downloads were unavailable. So no real MP4 encode, Piper voice quality, or render duration was verified here.
- GitHub Actions has not been run. Its runner may differ in package versions and speed; a ten-video schedule is a cap and target, not a measured daily guarantee.
- No YouTube or Instagram credentials were supplied or used. OAuth approval, channel limits, Reels eligibility, live publishing, metrics, and public Pages behavior still need an account-level review run.
- No repository was created or pushed from this environment. Public source files are prepared in the project archive, but GitHub authentication was unavailable here.

## Suggested first live review

Follow [Installation](INSTALLATION.md) and [Connections](CONNECTIONS.md), enable GitHub Pages if Instagram is planned, then trigger the workflow manually with review mode. Inspect the MP4 artifact, GitHub log, dashboard and temporary-media cleanup. Measure one and then several real renders before enabling daily publishing. The production switches stay off by default.
