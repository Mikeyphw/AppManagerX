# AppManagerX roadmap

Direct upstream: `ShiroiKuma0/shiroikuma-oyokanri`, branch `custom`.
Original App Manager mirror: `master`. Preserve upstream commit history and version-pin semantics.
Initial base: `ab3dc8f01bede9a0e9ef0da33ce4ec59ac6b0278`.

| ID | Dependency | Scope | Acceptance |
| --- | --- | --- | --- |
| M00 | Fork | Native Devtool config; required Tests/Lint CI; manual repository-specific CI24; source tests and preview APK packaging check | Native overlay, exact hosted PR results, separately verified CI24 |
| M01 | M00 | Compact Material main list; preserve all actions and state indicators; independent debug identity after auditing package-specific integration contracts | RecyclerView binding, accessibility, screenshot/device checks, existing operations |
| M02 | M01 | Standard toolbar and search; retain access to existing toolbar actions | Narrow/wide layouts and search regressions |
| M03 | M01 | Expanded app pane; preserve freeze, backup, notes, tags and profiles | Operation routing and state preservation |
| M04 | M03 | Material dialogs, menus and controls; preserve confirmation and permission semantics | Dialog/menu action and cancellation checks |
| M05 | M02, M04 | Consistent light/dark Material appearance; retain original customization engine and opt-in original skin | Theme migration, contrast, configuration import/export |
| M06 | M00–M05 | Reviewed upstream synchronization and regression protection | Source-bound sync review, optional patch compatibility, dual hosted/device gates |
| M07 | M06 | Original AppManager release package identity (`io.github.muntashirakon.AppManager`); ShiroiKuma remains synchronization upstream | Audit package-bound integrations and verify both release manifests; official signing compatibility out of scope |

## M00 operating boundaries

The lightweight local target runs Python source-contract tests without Gradle or an SDK. Android compilation, APK packaging, Gradle tests and lint run in GitHub Actions. No build or release-signing credential is supplied by this overlay. The inherited debug APK (`shiroikuma.oyokanri.debug`, public development signing key) is a preview only, not an upgrade of the official release. A separate AppManagerX identity is planned with an audit of the privileged and sister-app contracts; do not blindly rename Java packages, authorities or intent actions.

The existing `Tests` and `Lint` workflow names and numeric IDs are preserved. Both run on pull requests to `custom` without path exclusions. The separate `AppManagerX CI24` workflow is manual; it runs the complete discovered debug JVM test-class roster in 24 disjoint shards and verifies the exact report inventory. Normal Tests still runs the full upstream `test` task and assembles the debug APK. Lint retains the upstream configured severity policy; this is not evidence of a zero-warning lint baseline. No emulator/device or release acceptance is implied.

Do not use Devtool's repository-specific Python CI24 provider for this Android project. After the manual workflow is registered on the default branch, observe its explicit run ID, source SHA, attempt, all shards and summary. Do not dispatch again solely because a prior observation is incomplete. A failed CI24 attempt must be rerun with all jobs to produce one coherent, attempt-bound roster. The summary artifact is a report, not a signed release receipt.

For sync, fetch `upstream/custom` and `upstream/master`, review the range and update the mirror without rewriting unrelated history. Use a dedicated worktree and reviewed merge/rebase plan; never force-push the public branch automatically. Do not merge UI modifications into the upstream mirror. Changes to the fork's generated palette/resources must be covered by the role-generator regression.

## M00-HF01 — hosted SDK setup recovery

PR #2 Tests run 47718895570 and Lint run 47718895488 stopped before Gradle with
`sdkmanager: command not found` (exit 127). Every hosted Android build lane now
uses the reviewed SHA-pinned `android-actions/setup-android` v4.0.3 (command-line
tools 14742923), accepts SDK licenses, installs the exact API 36 / Build Tools
36.1.0 / platform-tools packages, and executes a fail-closed SDK preflight before
Gradle or CodeQL. The inherited AGP owns any automatic NDK/CMake installation;
its version selection and native build configuration are unchanged. CodeQL
retains its existing triggers, with the same version mirror and SDK setup.
The other migrated Actions use Node 24 with pinned commits; the CI24 upload and
download pairing still uses ZIP artifacts. No test, lint, APK, summary, or
manual-only CI24 gate is removed. Hosted results remain independent of SDK-free
local fixtures.

## M00-HF02 — stale debug manual resource alias

PR #2 Tests run 47740370994 and Lint run 47740370938 successfully provisioned
and verified the SDK, then failed `:app:compileDebugJavaWithJavac` because the
legacy debug-only `R.java` alias still linked five resources from the `:docs`
module, which Oyokanri intentionally stopped bundling in +139. Remove that
unreferenced alias and its obsolete shrinker keep rule. Keep the upstream docs
module itself, HelpActivity's external-help fallback, all runtime functionality,
and the existing build/lint/test/CI24 policy unchanged. A bootstrap regression
rejects reintroduced references to the unbundled resource class. Hosted Android
acceptance remains pending.

## M00-HF03 — stale VirusTotal test signature

PR #2 head `75665d943c4eec3647ae3e59c5b616d419a90794`: Lint run
47745552424 passed; Tests run 47745552455 compiled the application but failed
`:app:compileDebugUnitTestJavaWithJavac` at `VirusTotalTest.java:31`. The
upstream fixed-length streaming API requires the file byte length and optional
progress callback. Pass the opened file channel's size and `null` for the
optional callback. Preserve both existing integration methods, their opt-in
credential behavior, production upload implementation, and all hosted gates.
A local regression binds the integration call to the production API and the
tracked APK fixture. Full hosted unit-test and APK acceptance remain pending.


## M00-HF04 — per-package v5 backup test recovery

PR #2 head `3a583e7ee25ecb2de1fe73e3d0fd268a482a9054`: Tests run
47824410430 completed both app variants (505 tests each, 14 failures each);
Lint run 47824410405 passed. The four affected test classes still read
`backups/{uuid}`, but Oyokanri creates `{packageName}/{timestamp-or-name}`.
Assert exactly one committed backup under the explicit fixture package, check
its name, metadata identity and relative-directory round trip, then retain all
existing APK, data, metadata and verification assertions. No production backup
layout, legacy restore behavior, test method, or hosted gate changes. Full
Android tests and preview APK qualification remain hosted-only.

## M00-HF05 — metadata-bound preview APK verification

PR #2 head `2cfeeb67e94f1ff468c13a0c3d649aecd80db644`: Tests run
47835977317 completed full JVM tests and `:app:assembleDebug`; Lint run
47835977275 passed. The subsequent verification referenced a nonexistent
hardcoded APK filename. Resolve the debug APK from AGP output-metadata.json,
validate its variant, application ID, output type and ABI, reject unsafe or
ambiguous paths, run the existing ZIP/server payload verification and SDK
apksigner against the selected file, and emit its exact path only on success.
Upload consumes this step output, retaining the missing-file error policy.
The full hosted Tests/Lint and manual CI24 gates remain unchanged. Actual
metadata and signature acceptance must be observed in the next hosted run.

## M01 — compact main list and isolated preview identity

M00 required Tests and Lint passed on `39ead824235f3a9be716ae041ed0e1bbefb123d0`
(runs 47873160898 and 47873160890); PR #2 merged as
`b0548b2db8e4248cbb8902a12bc946ee31b96510`. Manual CI24 and device acceptance
remain independent gates.

The default main-list skin uses a compact icon/title/package/state row and a
separate disclosure button for existing metadata and quick actions. Disclosure
is keyed by package and user, not recycled position; lenses remain visible.
The existing row tap, icon action, multi-select, backup column gestures,
profile/note actions, freeze, kill and exemption controls and expanded app pane
remain available. The original row layout and custom styling remain selectable
via the main overflow menu; grid settings are unchanged. Battery and other
shared-card screens retain their existing skin. The compact row's light/dark
palette follows the original ground luminance, rather than individual original
skin colour and sizing overrides. Toolbar, pane and global theme redesign are
separate later milestones.

Debug preview application ID: `shiroikuma.oyokanri.appmanagerx.debug`, label
`AppManagerX Preview`. The release application ID, Java namespace, privileged
protocol, sister-app VT intent action, and version pinning remain unchanged.
Provider authorities based on `${applicationId}` follow the new debug ID.
This is not a release identity migration; do not install a release variant over
Oyokanri. Side-by-side installed package identity does not prove coexistence of
privileged processes, external callers, storage migrations or device operations.
Full hosted compile, Robolectric tests (including layout and contrast), CI24,
large-text/RTL visual checks, real-device interactions and preview coexistence
are separate acceptance requirements.


## M02 — bounded Material toolbar and search

M01 required Tests/Lint passed on `a78fcfb1ae24b5485cb65f615a5cd89dd9b4082b`
(runs 47885776245 and 47885776082); PR #3 merged as
`f92835d50ede320537af3bbe7a9816670561aa67`.
The main toolbar now defaults to a bounded 56dp Material bar, with the same
AdvancedSearchView, a dedicated mode selector and clear control. Under 360dp,
search and overflow are the only top-level controls; from 360dp the filter
becomes direct, and from 600dp sort becomes direct. All existing menu IDs,
conditional visibility, normal actions and overflow long-press are retained.
The legacy scrollable 40dp toolbar is an independent persisted appearance
option; switching reparents the same toolbar rather than recreating the
activity, resetting selection or replacing its query listener. Compact palette
follows the M01 ground-luminance rule. The search popup uses a scoped neutral
Material overlay, checks the selected mode, and describes it for accessibility.
Global dialog, bottom selection toolbar and shelf styles are unchanged.
Saved shelf views now capture the actual model search type; applying or
clearing a view cancels stale keyboard debounce and silently synchronizes the
query and type. Old unknown search type values normalize to contains. The
search engine, existing market search entry point and filter/sort operations
remain in place. Required hosted Android compilation, Robolectric tests, Lint,
manual CI24, narrow/wide/RTL and real-device visual/interaction acceptance are
separate gates.

## M03 — Material expanded application pane

M02 merged through PR #4 as `92e480f569d1a4b66f9a3e277cae358bf733b718`.
The expanded main-list pane now defaults to a scoped Material surface with
wrapping, labelled information cards, note and profile annotations, and
48dp-minimum multiline action targets. Current freeze level has selected state
and an accessible description. Destructive operations use warning ink without
changing confirmations or permission checks. The existing action registry,
visibility settings, action dispatcher, profile editing, backup and row
operations remain unchanged. The pane appearance is independent from the row
and toolbar preferences; the old pane remains available in the main overflow.
Reordering preserves unavailable action slots, refuses stale configuration,
and only saves a successful drop. Pane dispatch resolves the current row by
package/user identity and existing eligibility; selection clicks select, and
removed rows no longer leave an invisible expanded state. Note edits refresh
all matching package rows and reapply the existing with-notes filter.
Hosted Android compilation, five new Robolectric tests, Lint, manual CI24 and
physical-device narrow/wide/RTL, drag, selection and privileged-operation
acceptance remain independent.

## M03-HF01 — isolated JVM test fixtures

PR #5 Tests run 47904257812 passed source validation and Android compilation,
but the debug and release unit-test tasks overlapped and failed 11 and 9 tests
respectively. The exact JUnit artifact records missing or truncated files in
shared `/tmp/test`, `/tmp/AppManager` and fixed archive fragment paths. Lint
passed. Move all mutable fixed temporary output paths in the app's JVM tests
into per-test JUnit 4.13.2 `TemporaryFolder` rules with assured deletion, remove
unused XML parser scratch directories, and keep ADB extractor copies within its
existing isolated test directory. Preserve every existing test and all content,
hash, metadata and layout assertions; only path expectations follow the new
root. Guard partially initialized fixtures and stream cleanup. Add independent
workspace and failure-cleanup tests and a source regression for fixed global
paths. No production code, test task, roster, assertion threshold, CI24 or
required CI policy changes. Hosted JVM execution remains required.

## M04 — Material dialogs, menus and controls

M03 + HF01/HF02 required Tests and Lint passed on
`852e62cf55bb8f78a4102fbf8a72221d412f1f2f` (47955394839 and 47955394783);
PR #5 merged as `601f8dcbda705717785c94b29b2c892293b5c8ce`.

Material dialogs and menus default on, with an independent persisted main
menu switch. The surface-local light/dark roles follow the original ground
luminance; the original row, toolbar, pane and palette settings are preserved.
Standard message, confirmation, list and choice dialogs use a scoped Material
builder; the original builder is still used for explicitly themed or manually
styled custom panels, full-screen panels and authentication-specific surfaces.
Shared searchable choices, text input, dropdown and scrollable dialogs inflate
ordinary Material content from the actual builder context, preserving original
content context when the option is off. Existing choice, action, permission,
button, cancellation, validation and dismissal handlers are retained.
Batch confirmations list every package and warning in a scrollable standard
Material alert; confirmation is explicit and one-shot; the original panel
remains available. Menus retain actual menu IDs, enabled/checked state,
submenus, action dispatch and cancellation. The main sort popup has exclusive
sort choices and an independent reverse toggle; the original sort panel remains
available. The normal PopupMenu object owns callbacks and dismissal in Material
mode. App-wide palettes, explicitly custom bottom sheets, security/authentication
panels and other bespoke full-screen controls are not globally restyled here;
M05 covers application-wide theme consistency.

Local source-contract tests check scope, theme contrast, controls, menu routing
and preservation of security/CI gates. Hosted Robolectric tests check actual
confirmation/cancellation, input/selection, batch target review and sort routing.
Android Java/resource compilation, hosted Tests/Lint, manual CI24 and device
visual/accessibility/interaction acceptance are separate gates.

### M05 — application-wide appearance

On Android 11+ the Material palette is the default. Choose system, battery,
light or dark in Appearance; pure black is effective only in dark mode.
The original customizable dark skin is opt-in and retains all saved color,
font, layout, independent compact-row/toolbar/pane/dialog and action settings.
The new profile applies coordinated roles to ordinary windows, transparent and
floating windows, generated XML role resources, programmatic indicators and
service/toast contexts. Semantic warning, freeze and selected states are not
collapsed into a single accent. The OS-owned initial splash remains subject to
Android's launch theme. Explicit M04 custom-panel exclusions remain intact.
An active code-editor session is not forcibly recreated solely for a skin change;
it adopts the selection when reopened to avoid losing unsaved edits.

The existing public resource loader is required for application-wide changes.
Android 10 and below, or an actual loader failure, retain the original complete
skin and independent M01–M04 options rather than mix unreadable palettes. The
unavailable setting is visibly explained; a process-local failure does not
change the saved choice. Old settings migrate missing keys only. New profile
selection travels in the existing appearance store; original overrides and
legacy general preferences retain their existing backup locations. Full backups
retain both; appearance-only imports do not change unrelated general settings.

Source tests exercise role coverage, XML contrast and migration wiring. Hosted
JVM tests cover the actual immutable palette and preference precedence; local
JDK tests may execute the pure palette without Android dependencies. Full
Android Java/resource compilation, Tests/Lint, CI24 and device visual/editor
acceptance remain separate and are not inferred from these checks.


### M06 — reviewed synchronization and optional patch layer

M05 required Tests/Lint passed on `ef8daf604df693709711a8b8c32dd9e36a967270`
(runs 48061680590 and 48061680697); PR #7 merged as
`322782f7c3e39526db779186c41e3205078690d2`.

Cumulative M06 scope: P01 upstream review foundation; P02 UI regression
protection; P03 declarative optional patch management; P04 port the original
APK cleanup implementation and tests from historical PR #1 (exclude its old
CI modifications); P05 automatic compatibility and conflict detection; P06
patched/unpatched build qualification; P07 integration and recovery tests.
The old installer branch stays separate; the default APK may contain the
feature only after qualification, with deletion disabled by default.

#### P01 — upstream review foundation

`ShiroiKuma0/shiroikuma-oyokanri:custom` is the only feature upstream.
`master` is an original AppManager version-history mirror, not a feature
merge target. GitHub's fork network metadata is not the sync authority.
`tools/appmanagerx_upstream.json` pins the last reviewed upstream commits;
advance these pins only in the corresponding reviewed integration, never
just because a scan succeeded. Historical PR #1 remains untouched.

The read-only `AppManagerX Upstream Review` workflow checks daily at 06:17 UTC
(provider scheduling is approximate) and supports manual dispatch on `custom`.
It records origin and upstream branch commits/trees, the unique merge base,
both changed-path sets, overlapping paths, missing upstream commits, original
mirror status and a Git three-way merge preview. A conflict produces no
admissible candidate tree and a failed job. Rewritten history, missing refs,
mirror divergence or moving refs during a scan fail closed. A clean preview
is still a review request, not permission to merge, a release, or CI acceptance.
The scan uses a disposable bare object store, fixed public HTTPS remotes,
read-only workflow permissions and no checkout credential persistence. It
does not update public refs or touch an owner worktree. Existing Tests, Lint
and manual CI24 still apply; actual sync integration must use the reviewed
native lifecycle and preserve both parents. Review the exact new tips again
before applying. If the original mirror needs a fast-forward, it requires
a separately reviewed action and must never carry our UI changes.

Local fixtures exercise real Git fetch, ref readback, three-way preview,
conflict, stale/rewritten ancestry, mirror drift, and refusal behavior.
The live scheduled workflow and any actual upstream merge remain separately
subject to hosted/native acceptance. P02–P07 complete the remaining cumulative
implementation; P01 alone is not a distributable launcher.

#### P02 — exact UI regression protection

`tools/appmanagerx_ui_pins.json` records the Git blob and executable mode of
all 128 paths under `app/` and `libcore/ui/` changed by M00–M05 relative to the
reviewed Oyokanri baseline, including the intentionally absent debug alias.
This includes UI wiring, layouts, palette and preference code, preview identity,
and the associated JVM regressions and fixture repairs. The existing SDK-free
source contract verifies the working bytes, file modes and absence on every
required Tests/Lint source job and local Devtool validation. The existing
behavioral assertions and full hosted Android tasks are not replaced.

The upstream scan reads the protection manifest from the exact fetched origin
commit (not from the incoming candidate), reconstructs its required inventory
from the two immutable baseline commits and requires M05 ancestry. It compares
Git objects without checkout or executing incoming code, including the manifest,
review scripts, tests and existing CI controls. A current pin mismatch or a
candidate change to a protected path removes the admissible candidate tree and
fails the review job as `UI_REVIEW_REQUIRED`; it reports the affected paths.
Unrelated changes remain eligible for ordinary reviewed integration. Conflicts
still suppress the candidate independently. No result grants merge permission.

A protected change is not automatically a behavioral regression. Review the
exact source diff, preserve UI semantics and original fallback, and explicitly
update affected pins in the reviewed integration (never drop original inventory
paths, including deletions). Run full source and hosted Android checks against
the exact resulting tree. Do not automatically refresh pins from incoming
source. The pin ledger is a review boundary, not a defense against a trusted
maintainer intentionally modifying both code and the policy. Device visuals,
accessibility, CI24 and actual synchronization remain separate acceptance gates.
P03–P07 must preserve this unpatched baseline guard; optional patch builds
require their own exact postimage and behavioral checks.

### M06-P03 — Optional feature patch catalog

`tools/appmanagerx_patches.json` declares ordered feature groups, build defaults,
ordered SHA-256-pinned patch payloads, and exact before/after Git blobs and modes
for every changed path. P04 populates the catalog with the installer cleanup
feature. A feature default is a build-time choice, distinct from the app's
runtime opt-in preference. `--none` requests
an unpatched review; `--feature ID` selects explicit groups in catalog order.

`python3 -B tools/appmanagerx_patches.py --repo . --base FULL_SHA --catalog-commit FULL_SHA`
reads committed catalog bytes, not working files. It uses a disposable bare
object store with read-only source object access and an isolated index. It checks
all declared payloads, exact preimages, Git apply check and actual application,
complete changed-path inventory and exact postimages. Only regular source/test
files under `app/src/` are eligible; no workflows, hooks or arbitrary commands.
No three-way merge, automatic repinning, source mutation, or published candidate
on failure. Output tree identity is a preview; the temporary store is discarded
on return. Later P05/P06 consume the same API in their own isolated store for
compatibility checking and build staging. P02 remains a guard on the unpatched
source; patch-specific changes have their own independently reviewed pins.


#### P04 — optional installer cleanup feature port

Source: historical AppManagerX PR #1 (`master` base
`dc4154f4c04399602895f31f9390bb66b25ea8a0`, exact head
`c11a4a709dd3115ae45ecf6c66d9f36b2150ee71`). The 16 installer implementation,
resource and regression paths were reconstructed from the original source and
matched against the authenticated PR blob identities, including its nullable
MIME restoration fix. The three historical workflow changes are excluded.
The single atomic payload is `patches/optional-apk-cleanup/0001-installer-cleanup.patch`;
its exact current preimages and adapted postimages are in the catalog. No
historical feature commits are merged into `custom`. HF02 adds one native
implementation path to the optional payload (17 paths total), without altering
the unpatched Android source. The ordinary source
remains byte-identical under `app/` and `libcore/ui/` to M05.

The feature is selected in the default *patched* build, but deletion is
**off by default at runtime**. The installer Settings default is opt-in; each
eligible queue item has a reversible confirmation switch. The existing
Oyokanri result hero, title and dialog state transitions remain in place. The
original content frame is preserved inside the layout with a separate
Material switch, using the existing theme and style. Existing options and
cached-source serialization are preserved, including missing MIME handling.

Only successful installs with an explicit queued choice and eligible original
source can attempt deletion; cancelled or failed installs, install-existing,
unsafe paths, old history replay and missing queued options are excluded. Known
later queue entries referencing the same archive defer cleanup. File removal
uses the application's ordinary permission context and non-recursive POSIX
`unlink` through the existing `libam` JNI library (public-SDK compatible HF02),
not the privileged file-manager backend, and refuses nonregular files and
final symlinks. External content providers are checked for an archive name and
non-directory MIME type and must permit deletion. A refused cleanup preserves
the successful installation result and reports that the archive was retained.

Scope limits: deletion targets the selected URI, not a cryptographic content
identity; provider behavior and races in external storage remain platform
constraints. Known duplicate entries are checked at submission; an independent
new request after submission cannot be guaranteed to retain that same archive.
The local source tests exercise the real Git payload and inspect its Java/XML
postimages. Android compilation, Robolectric behavior, permission denial on
real devices, accessibility and release acceptance remain separate gates.
P05 integrates compatibility checking into the upstream review; P06 stages
and qualifies both patched and unpatched Android builds. Neither is claimed
complete by P04. Historical PR #1 remains open and unchanged.

#### P05 — automatic exact-tree patch compatibility review

The scheduled/manual read-only upstream review now chains the UI protection
and optional patch compatibility gates after the exact Git merge preview.
It reads the catalog from the fetched **current** origin/custom commit, verifies
all payload digests (including disabled features), and refuses any change in the
candidate's catalog or payload namespace. Each default selection and each
individually selectable feature is applied in the disposable bare review store
using P03's exact preimage, Git apply, complete inventory and postimage checks.
The report records catalog commit/digest, selected features, ordered payload
identities, unpatched merge-preview tree and each compatible patched tree.
No checked-out source, local refs or source object store are changed.

`PATCH_REVIEW_REQUIRED` fails the review job and withholds **all** admissible
candidate trees when a selection or control fails. Exact net postimages across
an entire selected sequence are classified `EXACT_POSTIMAGE_REVIEW_REQUIRED`
(possible upstream incorporation), not automatically retired or repinned.
Partial matches, changed modes or other preimage drift require manual review.
Inconsistent ordered image chains, unlisted payloads and failed postimage
checks also refuse. Disabled features must remain individually compatible;
this deliberately conservative gate prevents accumulating broken optional
payloads. It does not assert that every arbitrary combination of future
features is compatible; the actual explicit selection must still be verified
by P03 at build staging. An earlier ancestry/merge/UI refusal is never
replaced with a patch success. A review report is bound to the exact remote
refs reread after the preview, not a lease or authorization to publish.

Both tree identities are previews, not APKs or hosted acceptance. P06 will
stage and build the exact reviewed selections with independent Android gates;
P07 completes integration/recovery; final native delivery qualification follows M07. No
historical installer commit or workflow is merged, no patch is automatically
rewritten, and no blocked review changes the last qualified release.


#### P06 — dual hosted build qualification

Existing required workflow IDs, `source` and `build` jobs, and unconditional
`custom` PR triggers remain unchanged. Both variants run the same full upstream
Gradle test/build and lint tasks, with the build cache disabled. In each hosted
job, `tools/appmanagerx_dual_build.py stage` creates a fresh independent Git
checkout in `RUNNER_TEMP` using the exact checkout commit, original upstream
mirror and catalog. The real source commit remains HEAD; the isolated index and
worktree materialize the reviewed patched tree without a synthetic commit.
Recursive submodules are cloned locally from the initialized exact source
submodules and reverified by Gitlink and tracked bytes. Source checkout and
original Git objects are not changed by the patch manager. Both variants are
verified by exact index, actual tracked file bytes/modes, recursive Gitlinks,
source commit and version ancestry before and after qualification. No Gradle
runs locally; the SDK-free test suite uses real Git fixtures.

The existing Tests workflow runs full debug and release JVM tests for both
variants and independently verifies debug APK metadata, archive payloads and
signature integrity. Source-bound dual receipts include commit, source tree,
variant tree, master/merge base, submodule pins, catalog/patch digests,
run/attempt, APK hash/size, report hashes and complete JVM class rosters.
The canonical `AppManagerX-preview-arm64-v8a` artifact is the patched preview;
`AppManagerX-preview-arm64-v8a-unpatched` retains the independent standard
preview. Both upload only after dual qualification passes. Tests and lint
reports are uploaded separately for both variants, including on failure.
Lint preserves upstream severity/abort policy and additionally rejects new
error/fatal findings in the patched variant relative to the unpatched variant;
it does not claim existing upstream lint findings are absent. The independent
manual CI24 workflow remains unchanged (unpatched debug roster), and neither
hosted gate is proof of device/release qualification.

#### P07 — integrated source reconciliation and recovery

The read-only upstream review does not grant merge authorization. Keep its
exact GitHub Actions artifact, run/attempt, digest and four branch tips. Before
any native merge, recheck the live refs and use the separate reviewed native
merge lifecycle with its own explicit approval. Never use a preview tree as
a commit or manually bypass a native transaction. A mirror fast-forward is a
separate reviewed operation; after moving the mirror, obtain a fresh scan.

After a successful native integration, `tools/appmanagerx_reconcile.py`
observes the exact clean integrated checkout. It takes the retained report,
its independently verified SHA-256, the source checkout and exact HEAD. The
`--patched` option additionally compares an existing isolated default-patched
checkout (created through the P06 staging route). The verifier requires the
ordered two-parent merge or the exact already-integrated HEAD, exact current
mirror, clean tracked source and recursive submodule identity. It recomputes
the full merge preview, UI guard and patch compatibility in a disposable bare
store and compares the whole review, rather than trusting reported tree IDs.
It then verifies the actual unpatched tree and, if supplied, patched tree and
ordered patch evidence. A digest binds report bytes; it is not an attestation
of their provenance or freshness. Reconciliation has no network or mutation
route and reports hosted acceptance `NOT_RUN` and authorization false.

Recovery rules:

- Refused ancestry, conflicts, changed protected paths, patch drift or stale
  reports: preserve the last accepted build and existing native sessions;
  obtain a fresh exact review. Never repin or retire patches automatically.
- Failed source reconciliation: retain the checkout and its native receipt;
  inspect its parents, tree, mirror and prior report. Do not repeat a completed
  merge or repair it by force-push. A manually resolved merge that differs
  from the preview must undergo a new review and qualification, not reuse the
  old preview as proof.
- Failed patch staging or build: keep the previous qualified output and
  diagnostic reports. Stage again in a fresh directory from the exact source
  only after the fault is corrected. Existing directories are never overwritten.
- After source reconciliation, require both hosted Tests and Lint reports on
  the exact integrated commit, the separate CI24 evidence and device/release
  qualification as applicable. A source reconciliation receipt cannot replace
  any of those gates. Do not republish old APK bytes under a new source identity.

All P01–P07 source routes are implemented; the retained local evidence is
not hosted, device or release acceptance. M07 changes the application identity
and its protection before the final cumulative launcher is authored and
qualified. No earlier native operator is replayed for this private work.


### M07 — original AppManager package identity (P01–P05 local source implemented)

Release builds must use the original upstream MuntashirAkon/AppManager
application ID `io.github.muntashirakon.AppManager` rather than
`shiroikuma.oyokanri`. Synchronization still follows ShiroiKuma's `custom`;
its `master` mirror remains upstream ancestry only. Retain the Java namespace
and isolated debug identity as appropriate, not a global string replacement.
P01 restore the release application ID; P02 audit provider authorities,
permissions, intents, self-identification and literal package references;
P03 preserve integrations, UI and optional patch behavior; P04 protect identity
against synchronization drift; P05 verify both release APK manifests. Retain
our signing configuration; matching the official AppManager signing certificate
is explicitly out of scope. Installing over another signer may require
uninstallation and data backup; no forced migration or signing bypass.
M07 is implemented cumulatively after M06-P07, before final launcher
qualification.

#### P01 — release application ID

The original upstream `MuntashirAkon/AppManager:master` commit
`dc4154f4c04399602895f31f9390bb66b25ea8a0` declares
`io.github.muntashirakon.AppManager` in `app/build.gradle` (blob
`f3b32e80479b28af523dc29c173d3386b4fd077d`). The same literal now defines
AppManagerX's release application ID. The Java namespace, build types,
version calculation, signing configuration and ShiroiKuma synchronization
upstream are unchanged. The existing `.appmanagerx.debug` suffix now yields
`io.github.muntashirakon.AppManager.appmanagerx.debug`; the old preview is a
separate installed package and is not updated in place. The existing preview
metadata verifier and both dual-build fixtures require the new preview ID
and reject the stale ID. The exact reviewed `app/build.gradle` pin is updated;
no historical UI inventory entries are removed or weakened.

This is a source configuration change, not proof of runtime compatibility
or an inspected release APK. P02–P05 must qualify identity-bound authorities,
permissions, intents, integrations, patch behavior, upstream drift protection
and both actual release manifests. Do not publish or install these private
intermediate builds as qualified releases. Official signing compatibility
remains out of scope.


#### P02 — package-bound source audit

The source manifests (including local library and debug manifests) contain three
app-owned providers, all in the main app manifest. Their authorities resolve to
`<applicationId>.file`, `.shizuku` and `.automation`; the file provider remains
non-exported with URI grants, the Shizuku provider keeps its existing
`INTERACT_ACROSS_USERS_FULL` requirement, and the automation provider retains
its existing caller checks. No app-owned literal permission names were found.
Four manifest receiver actions use `${applicationId}` and match the Java
`BuildConfig.APPLICATION_ID` constants. Relative component classes and the four
explicit activity-alias class names still use the Java namespace. The server
uses its configured app package for the component target, not the constant
namespace used to name the receiver class. The legacy VT action is a wire
identifier and is not renamed merely because the package changes.

The package fallback in `LocalFileOverlay` previously guessed `.debug` if
reflection failed. The class lives in the app module and can use the generated
application `BuildConfig.APPLICATION_ID` directly. This now identifies all
private-directory listings correctly even with the isolated AppManagerX debug
suffix. The hosted Robolectric test exercises the actual directory overlay;
SDK-free source tests verify the binding for both staged selections.

The remaining 12 old-ID occurrences in production source are intentionally
classified: three in `VtContract` and one in its manifest filter (wire protocol
and its comments); two process-protection markers (legacy protections retained
alongside current self detection); six historical explanatory comments/examples
(installer, migration, activity alias, Shizuku, Huawei, string resource).
No global replacement or permission/signature relaxation is performed.
`ProtectedAppsProfile`, the process-reaper self check, the automation provider,
its caller allowlist and migration marker derive self identity from the actual
application ID. P03 must qualify external discovery, explicit-component callers,
certificate-pin behavior and optional installer interactions; this audit does
not claim the other apps will automatically retarget an installed APK.
P04 must protect the new identity-specific source and tests during sync, and P05
must inspect actual merged release manifests including external dependencies.


#### P03 — external integration compatibility

The app-owned automation provider must identify its installed package, not the
historic Oyokanri signing certificate. The same-UID route is unchanged. For the
same application across profiles, require exact package ownership from the
caller UID and a successful platform signature comparison with our own UID;
missing ownership, signature mismatch and inaccessible identity are refusals.
The separate Jiyusagyoban package/certificate pin is unchanged. The existing
automation switch/token gate still applies to every other UID. No permission,
certificate check, exported component or signer configuration is relaxed.

Preserve the shared VT action, extras, automation discovery keys and method
names; own reply/progress actions and provider authorities continue to derive
from the generated app ID. Discover Jiyusagyoban and Mahojuutan explicitly in
package visibility, retaining stock/fork Shizuku discovery, permissions and the
existing backup URI read grant. Preserve the existing refusal/reporting routes.

**External interoperability boundary:** the original package ID and new signer
are intentionally different from the upstream Oyokanri identity. Read-only
companion source review found the old package/signer pinned in:

| Companion | Reviewed tree | Caller policy blob |
| --- | --- | --- |
| ShiroiKuma0/shiroikuma-jiyusagyoban | `4df76c7751174a051123ca9d624dcfdfd3f3f43a` | `eed10cad5b9c7644149b948ebc0a4a2a13621269` |
| ShiroiKuma0/shiroikuma-shoruikanri | `ad5e9fcd939474538e975277f9925bd10a0537f9` | `74f2ad05756536e598a12aab86888466c90fd67e` |
| ShiroiKuma0/shiroikuma-shizuku | `ef04e3c587ba65fae114688339d7836724724f04` | `f734446485eb01edc273e40abf1a3459ec221711` |
| ShiroiKuma0/shiroikuma-mahojutan | `18c8f946dfba2b6aa7272639d9250eff1e85e6eb` | `8af25d75fb7734055a43adc58759f4e8443a1d91` |

These policies are external to AppManagerX. Calls to those protected automation
providers (including the EMUI app-launch delegate) need the companion's
explicit new package/certificate authorization. A companion that targets the
old VT package by explicit component must retarget the new installed package;
its old action string alone cannot redirect an explicit intent. The universal
installer repository was unavailable for independent review. Shizuku's distinct
policy API uses its own owner-managed allowlist and delegation, not the
companion automation pin; reauthorize the installed identity through its
normal owner-controlled settings if needed. Ordinary Shizuku binder delivery,
URI sharing and discovery must be checked independently on-device. Do not
impersonate another package, reuse a third party signing certificate or change
companion code/trust policy without authorization. Protocol compatibility on
our side does not prove external runtime acceptance.

The required Tests build runs the actual Java caller policy against controlled
JDK fixtures for both selections and both application IDs, before Android
builds; these tests check same UID, self signature match/mismatch, unknown or
spoofed names, original package refusal, pinned sister and legacy certificate
refusal. Actual Android signing/UID visibility, cross-profile behavior and
companion integration acceptance remain external. The optional installer patch
is still independently staged and verified without changing its 16 paths.

#### P04 — identity synchronization protection

Extend the original M00–M05 inventory without dropping any historical pin.
Protect the reviewed application ID, manifest/provider/action definitions,
package-bound Java routes and their regressions, and the tracked Gradle inputs
and all local manifests. Candidate additions to build inputs or manifest
overlays also require review; a newly introduced current input must have a
reviewed pin. The unpatched tree remains the identity guard’s reference; the
separate exact installer patch verifier owns its postimages.

Even a repinned current app/build.gradle must declare the original namespace
and release ID and the isolated preview suffix exactly once. This is a literal
source invariant, not execution of Groovy or a substitute for P05’s merged
manifest/APK inspection. Any protected change withholds the candidate tree;
reconciliation independently repeats the same guard. Review legitimate
upstream build or protocol changes and their updated pins explicitly, never
blindly repin a candidate. Existing required CI and external authorization
boundaries remain unchanged.

#### P05 — actual release APK manifest qualification

The existing required Tests workflow assembles both release selections as well
as the inherited debug APKs and full JVM tests. Inspect the actual metadata-
selected ARM64 release APK with the provisioned SDK `apkanalyzer manifest print`,
not just AGP metadata or a source manifest. Require original AppManager package
identity, non-debuggable/non-test-only application, the three app-owned provider
authorities and their reviewed security attributes, the four receiver actions,
five alias targets and the shared legacy VT action. Reject duplicate or legacy
authorities, unresolved placeholders and legacy package-bound permissions.
The exact source/tree, patch selection, submodules, run/attempt, APK hash and
decoded-manifest hash are bound in a separate dual-release identity receipt.
Both release APKs must differ; unsigned release builds are inspection evidence
only and are not uploaded as distribution APKs. No new signer, no local Gradle,
no claim of release/device or external companion acceptance. Existing CI24 and
required workflow identities are preserved. SDK-free tests use controlled decoded
XML and real Git fixtures, not a fabricated hosted Android result.


### M08A — owner-dispatched release signing candidate

The permanent release identity is the owner-registered PKCS12 certificate with
SHA-256 `974d5841ac52a3a65b0c6ee544c88dd029ecf58a6350765f2afc8284ae2ac33a`.
Do not rotate it implicitly. The release key and password stay outside the
repository, in the protected `appmanagerx-release` environment and the owner's
private backup. The environment admits only `custom`.

The separate manual workflow `appmanagerx-signing.yml` requires exact successful
post-merge Tests and Lint runs for its source. It stages the default optional
patch and assembles an unsigned release on a credential-free runner, with an
explicit positive versionCode. The one-day unsigned transfer artifact is an
internal build input, never a GitHub Release asset. The independent signing job
checks the source/run/attempt, exact reviewed patch tree, APK hash, packaged
identity and version, the pinned certificate exported from the registered
keystore, alignment, APK signature and unchanged non-signature payload. The
secret is exposed only to the signing step and is never a command-line password.
A failed check must produce no signed artifact or success receipt.

The output is a signed **candidate**, not an automatic public release. Hosted
signing, device acceptance, monotonic version policy, release publication and
CI24 acceptance remain separate. The first installation over another signer
normally requires removal of the original package; do not erase user data
without a verified backup. Ordinary Tests and Lint remain unsigned and unchanged.

### M08A-HF01 — Startup inflation and robot branding

Owner reported a `Resources$NotFoundException: Resource ID #0x0` during
`MultiSelectionActionsView` inflation in the signed candidate. Theme attributes
can hold inline colors as well as selectors. Resolve both colors through a
recycled `TypedArray`, preserving disabled, checked, and default states.

The three owner-approved robot SVGs are retained unchanged in `app/branding/`.
Generate Android vectors with `python3 -B app/branding/generate.py`; `--legacy`
requires CairoSVG and Pillow and regenerates density PNGs and the API 21–23
splash fallback. Adaptive/themed launcher, legacy launcher and notification
resources, and the native splash mark are bound to the same visual identity.
The full portrait artwork is displayed with fit-center during authentication,
leaving live status and version fields visible; Android's system splash uses
the centered mark rather than a full-screen image. The separate file-manager
shortcut icon is unchanged. The release label is App Manager; preview label,
package IDs, certificate pin, companion identities and installer semantics are
unchanged. UI protection now includes the new reviewed resources; optional
installer patch pre/postimages are rebound only for the renamed string file.

Local source tests are separate from hosted APK builds, Robolectric UI
inflation, physical Android startup, visual acceptance and signed release
qualification.
