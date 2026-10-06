# Verification record and practical limits

This is a frozen record of the original delivery's checks: isolated Python tests, local Chromium workflows, rendering probes, and setup/package checks. A test that was written but did not complete was not counted as passing. The machine-readable source is [validated-results.json](../verification/validated-results.json).

**Status note, 2026-10-06.** During a documentation refresh the backend suite was re-run unchanged: `python -m pytest -q` reported **156 passed** in 218 s. Static counts were re-checked against the tree: 12 test modules, 76 test functions, 17 `parametrize` decorators, 33 Python files, 5 templates, 30 pinned packages in `requirements.lock`. The browser and rendering verifiers were *not* re-run in that pass; their results below are from the original delivery.

## Completed evidence

The delivered implementation has **176 distinct passing checks**: 156 backend tests (collected cases: 76 test functions under `tests/` expanding through 17 `parametrize` decorators; check with `pytest --collect-only -q | tail -1`), 15 real browser workflow checks, and five isolated rendering probes. Repeated regression and clean-environment smoke cases are counted once. The machine-readable [validated results](../verification/validated-results.json) retain the executed commands and outcomes.

The complete backend run `full-01` passed 154 tests (411.14 pytest seconds). It covered the original workflows, contracts, authentication, calendar arithmetic, migration preservation and rollback, scoped reports, intake receipts, history movement, CRUD, attachments, setup, and storage audit. Subsequent timer review added two regressions. The 12-case focused run passed both new timer checks and ten existing CRUD/original-workflow checks; the union contains 156 backend cases.

The final Chromium run `browser-05` passed all 15 workflow checks against a new disposable dataset. It exercised administrator sign-in, customer and canned-reply CRUD, all seven administration forms, stale edits with retained drafts, staff ticket creation/edit/reply, a private attachment download, customer history/reply, deletion, and an accepted anonymous submission whose response was deliberately lost. No uncaught browser script errors were observed. The final five rendering probes passed hostile text through ticket lists, message bodies, attachment names, metadata, selectors, and the administration list helper.

A fresh virtual environment installed the 30-package version lock and this project. `pip check` passed. A wheel built successfully and contained all five templates and both static assets. Its clean-environment contract/boundary/timer smoke run passed 53 tests. These repeat cases strengthen setup evidence and are not added again to the distinct total. Node syntax validation passed. Python formatting preserved the parsed abstract syntax trees of all 33 checked Python files.

Earlier browser runs exposed an ambiguous administration selector label and a test timeout that still used Playwright's five-second assertion default. Those were corrected. Screenshot review then found low-contrast list text, stretched sidebar controls, and a mobile image captured before form initialization. A later run exposed an enabled Delete control whose handler was still busy refreshing after a save. The final run verifies that newly rendered fields and related actions remain disabled until the operation completes, along with the corrected presentation and readiness checks. All nine final screenshots were opened and reviewed for readable content and layout; page-width checks found no horizontal overflow at the tested viewports.

| Reviewed view | Screenshot |
| --- | --- |
| Empty login and navigation | [Desktop home](images/01-home-desktop.png) |
| Customer editor with literal hostile text | [Customer editor](images/02-customer-editor.png) |
| Retained draft and latest-record comparison | [Conflict review](images/03-conflict-review.png) |
| Administration list and form | [Desktop administration](images/04-administration-desktop.png) |
| Ticket fields and public conversation | [Desktop staff workspace](images/05-staff-desktop.png) |
| Ticket workspace at 390 pixels | [Mobile staff workspace](images/06-staff-mobile.png) |
| Loaded administration form at 390 pixels | [Mobile administration](images/07-administration-mobile.png) |
| Anonymous submission receipt | [Mobile portal](images/08-portal-mobile.png) |
| Signed-in public conversation | [Customer history](images/09-portal-history.png) |

## Reproduce the checks

From the project root, use the virtual environment described in [setup](../README.md):

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe verification\verify_browser.py
.\.venv\Scripts\python.exe verification\verify_rendering.py
```

Each browser verification directory must be new. Set `HELPDESK_BROWSER_OUTPUT` or `HELPDESK_RENDER_OUTPUT` to a new output path when rerunning. The scripts refuse to overwrite an existing verification directory. `ASTRA_BROWSER_EXECUTABLE` optionally selects an already installed Chromium executable; otherwise Playwright uses its installed browser. These tools do not need a real email provider or a live customer account.

## Limits that remain part of the learning design

This is a local SQLite application. It has no production deployment configuration, distributed writer coordination, external email delivery, automated worker scheduling, account invitation service, password reset service, or provider-backed identity verification. The explicit demo uses known credentials and belongs in a disposable loopback dataset. Owner setup avoids those demo identities.

SQLite transaction tests and consistent backups do not certify behavior under every power-loss or filesystem failure. Ordinary request rollback removes tracked new uploads; abrupt process termination can leave orphan files, which the read-only audit reports. Attachments are bounded and downloaded rather than rendered, but there is no malware scanning service.

In-memory drafts survive handled errors and conflict review while the page stays open. Navigation prompts reduce accidental loss; they are not persistent offline storage. Review snapshots can themselves become stale, so a subsequent save may legitimately conflict again. Administration uses full replacement, and users must review retained fields before accepting a newer version.

Configuration reference selectors display bounded result sets. The staff customer lookup supports searching to narrow its first hundred results. Unknown legacy database layouts are refused for manual review rather than automatically rewritten. Historical onboarding pages describe the original implementation and link to this current course; they should not be treated as current setup instructions.

The recorded checks passed for this delivery. They do not replace the explicit operational limits above. Known review findings that the tests do not cover (for example a no-op ticket PATCH still advancing the version) are listed with reproductions in [06-SOLUTIONS-AND-REVIEW.md](06-SOLUTIONS-AND-REVIEW.md#part-2-senior-review-of-the-current-code). Use a new data/output directory when reproducing an experiment, and retain its logs and results rather than overwriting previous evidence.
