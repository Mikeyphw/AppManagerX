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
| M06 | M00–M05 | Reviewed upstream synchronization and regression protection | Source-bound sync/rebase review, full hosted/device gates |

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
