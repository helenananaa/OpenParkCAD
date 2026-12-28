# Attempted deadline versus never evaluated

The correction is now integrated and independently audited. All 1065 full tests
pass (84.8356 percent combined coverage); the installed wheel passes all 15
review/viewer contracts. Its 61 package files, four schemas and two runtime
assets match main. Two installed CLI exports were inspected in the browser
across four current and two stale states. Attempted incomplete candidates retain
their duration and budget reason; never evaluated candidates remain distinct.
See the [terminal delivery audit](verification/review_budget_viewer_delivery_audit_20261002.json).
Only controlled synthetic status fixtures were used for the browser checks.
This does not establish parking feasibility, field performance or release readiness.
The earlier characterization, failed attempts and queue descriptions below are
retained as historical evidence; their pending integration statements are superseded.

The [current characterization](verification/review_budget_characterization_20260930.json)
reproduces a bundle classification error using saved clipped-corner failure
evidence: candidates that consumed 60.30 and 18.33 seconds before becoming
incomplete appear as `not_solved`. The current network-row conversion treats
every incomplete row as never evaluated, and that flag takes priority over
the road status. The viewer uses this bundle status in its candidate line.

`output/review-budget-20260930/prototype/review_bundle.py` is an isolated
component proposal. It keeps genuinely skipped/never-evaluated rows as
`not_solved`, classifies attempted incomplete validations as `over_budget`,
and preserves candidate-specific budget reasons and elapsed time. Explicit
search incompleteness also remains authoritative when the nested road check
has already returned `passed` before the global deadline expires.

The qualified 250-input main and the frozen 258-input algorithm experiment
are unchanged. Saved-row and status-control checks completed after the
25-pair physical batch, without concurrent timed solves. The
[component receipt](verification/review_budget_component_20260930.json)
verifies all eight saved candidate rows, two additional status controls,
schema compatibility and source/artifact hashes. Its artifact hashes were
rechecked separately. The component remains isolated and unintegrated.
The characterization uses the actual bundle builder with an empty official
shell and saved candidate rows; it claims no capacity or feasibility for
that shell. Browser rendering, product integration and full regression for
the component are still unverified.

On 2026-10-02 the algorithm root has advanced to an integrated 268-input candidate
with product qualification still running. A new isolated status proposal at
`output/review-budget-current-20261002` copies that exact frozen source and assets,
changes only the bundle classification/diagnostic fields, and adds nine regression
contracts for attempted deadlines, unstarted rows, completed previews and stale
snapshots. The resulting 269-input source and original root bytes are verified.
This preparation performs no tests or solves and does not alter the currently
qualifying source. Targeted tests and visible viewer validation remain pending.

The isolated review-status test follow-on is now live at
`output/review-budget-current-20261002/run_after_qualification.py`, waiting on
both exact algorithm-qualification manager identities and any remaining
qualification children. It requires the passing immutable 268-input/1056-test/
32-report terminal audit before running the nine new status contracts plus the
existing review-bundle and viewer-bundle contracts from the isolated 269-input
source. Source/assets/helpers remain hash-guarded; main is not modified.
Missing or failed terminal qualification stops without tests or automatic restart.
No UX tests or browser validation have run at queue creation. Source algorithm
CLI delivery currently has seven verified cases; full qualification is pending.

The algorithm qualification has since completed with 1056 passing tests and
32 independently audited source/installed reports. The isolated status follow-on
then failed before entering its assertions: its test attempted assignment to a
frozen `LayoutResult`. The original failed XML, log and frozen source remain
unchanged. The new `output/review-budget-repaired-20261002` copy replaces only
that test setup with `dataclasses.replace`; production code and all nine status
assertions are identical to the previous proposal. All fifteen targeted tests
now pass (nine budget-status cases and six existing review/viewer cases), with
no failures, errors or skips. See
[the repaired receipt](verification/review_budget_repaired_contracts_20261002.json).
Root source remains the qualified 268-input algorithm. Browser rendering,
UX integration and full regression of the UX change are still pending.

Actual browser inspection of the repaired bundle found a second product gap:
the viewer omitted candidate duration, budget reasons and failure class from
its visible Details panel. The new isolated viewer proposal at
`output/review-budget-viewer-20261002` adds these fields and plain explanations
for budget exhaustion, unstarted rows and stale diagnostic snapshots. Four
current and two stale states now pass actual browser checks with controlled
synthetic fixtures. These fixtures make no solve or feasibility claim. DOM
observations and a screenshot are frozen in the
[browser receipt](verification/review_budget_viewer_browser_20261002.json).
The complete isolated regression suite is running with 1065 expected tests.
Qualified root source and assets remain unchanged; integration is pending.

The reviewed integration plan is now prepared without applying it. Exactly two
existing files change (`review_bundle.py` and `viewer_assets/review.js`) and one
test file is added. `integrate.py` requires the completed 1065-test raw XML,
coverage floor, all frozen evidence hashes, unchanged 268-input root and original
assets before copying those three files and retaining backups. Main remains
unchanged while full regression runs. Updated wheel/viewer delivery is a separate
post-integration requirement; old algorithm capacity reports are not relabeled
as new UX delivery evidence.

The first isolated full regression stopped with 398 passed and one failure,
before status integration: the isolated snapshot omitted the benchmark manifest.
The original failed log/XML/source remain unchanged. A new complete snapshot at
`output/review-budget-complete-20261002` adds six original benchmark/release
support files without changing the 269 functional inputs or viewer asset bytes.
Eight targeted resource preflight tests pass, including the formerly failing
manifest contract and release-document consistency. A fresh full 1065-test run
is active there. Its reviewed integration and wheel helpers are copied to the
same new directory and remain unexecuted. Main is still unchanged.

The sequential follow-on at
`output/review-budget-complete-20261002/run_after_regression.py` is now live.
It waits for all four exact regression process identities and matching regression
children to disappear, verifies the completed 1065-test XML, coverage and artifact
hashes, then applies the reviewed three-file UI patch and qualifies its local
wheel. It checks 61 package files, four schemas, fifteen installed review/viewer
contracts and two installed CLI viewer exports. A failed/missing full receipt or
nonzero stage stops without retry. Installed browser delivery remains a subsequent
requirement. At queue creation the full regression is still running; no integration
or new wheel build has occurred.
