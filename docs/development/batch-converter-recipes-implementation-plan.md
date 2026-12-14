# PlayForm Batch Converter Recipes

## Full implementation plan

**Target branch** `feature/batch-converter-recipes`
**Target release** the current planned PlayForm version
**Status** implementation plan
**Scope** additive recipe authoring and reuse for the existing FFmpeg Batch Converter

## 1. Goal and boundary

Add a friendly, reusable recipe layer to PlayForm's existing Batch Converter. Preserve the existing converter window, its Source, Convert, Processing, and Destination tabs, its job controls, and its current behavior for users who do not opt into recipes. Recipe controls sit above and alongside that workflow, and use PlayForm's current processing model and FFmpeg effect catalog.

A recipe is a named, ordered, validated set of processing steps that can be previewed, saved, loaded, applied to the current batch, and optionally shared. It can include the current audio edits and filters, their supported per-step options, and clear output behavior. The feature is specific to PlayForm's current FFmpeg capabilities. It does not attempt to reproduce another editor's effect set.

Keep implementation and state handling in new recipe modules. Touch existing Batch Converter files only at narrow, documented integration points for recipe controls, current effect-chain handoff, and job execution. Avoid changes to other PlayForm tools. Do not change the existing Source, Convert, Processing, or Destination tab arrangement or remove existing controls.

## 2. Existing PlayForm foundation

The inspected code already provides:

- A four-tab Batch Converter in `src/tools/ffmpeg/batch_converter/`.
- A visible, ordered Processing list with edit, remove, move, clear, and categorized Add Edit/Add Filter dialogs.
- A catalog in `src/media_core/ffmpeg/effects_catalog.py` with typed parameters, categories, builder functions, secondary-input metadata, and analysis-pass metadata.
- An engine in `src/media_core/ffmpeg/conversion_job.py` for folder expansion, output naming, FFmpeg filter construction, analysis passes, file-level result reporting, logs, pause, and cancellation.
- User-preset storage in `app_db.user_presets`, with legacy JSON migration, currently storing Convert settings and Processing effects.
- Shared parameter forms in `gui_controls.effect_dialogs`.
- Existing user documentation for the Batch Converter in `docs/source/en/04-tools.md`.

The recipe work should extend these capabilities through adapters and new modules. It must not silently change existing job semantics, preset contents, or defaults.

## 3. User experience

### 3.1 Existing interface remains recognizable

Keep the current Batch Converter window, its four tabs, and Begin and progress flow. Add a compact Recipe row or expandable recipe section at the top of the existing dialog. It should include a recipe selector, a clear active/inactive state, and actions to create, edit, save, duplicate, import/export, and preview. Selecting a recipe makes its steps visible in the existing Processing tab or in a directly linked recipe editor while preserving Add Edit/Add Filter and the existing list interactions.

The four-tab layout remains the primary workflow. Source and Destination stay independent from recipe definitions so a saved recipe cannot unexpectedly change which files are selected, where they are written, or whether source files are deleted. Convert behavior is explicit in the recipe definition and can be included or excluded when saving, with an obvious indication of what will be applied.

Existing batch presets continue to load as before. A legacy preset must never be rewritten as a recipe merely by selecting it. Recipe selection and legacy batch preset selection must be unambiguous. Keep existing preset migration intact.

### 3.2 Recipe authoring

A user can start from an empty recipe or capture the current Processing list and, optionally, Convert settings. The recipe editor provides:

- A human-readable name and optional description.
- An ordered list with category, short parameter summary, enabled state, and optional note per step.
- Add, edit, duplicate, remove, move, and clear operations, with undo for authoring edits if feasible in the existing Qt patterns.
- Search and category filtering over the existing effect catalog.
- Friendly forms backed by the catalog parameter definitions. Keep raw filter strings out of ordinary recipe editing.
- Validation inline, including unsupported combinations, missing files, invalid values, and order-sensitive warnings.
- A read-only summary of the effective output settings and a preview of the generated filter plan for troubleshooting.
- A clean distinction between edits, filters, analysis operations, and conversion settings.

A recipe is declarative data. It stores stable effect IDs and parameter values, never Python callables or arbitrary shell command text.

### 3.3 Applying and previewing

A recipe may be applied to the current batch without saving it, saved for later, or copied into a new version. Preview uses a selected source file and a bounded segment when possible. It uses the same settings, order, mappings, and FFmpeg binary as the batch runner. The UI shows source and output details and makes clear which operations require a full-file analysis pass. Preview output is temporary and cleaned up on success, failure, cancellation, or window close.

A preflight report lists input count, detected media types, skipped or unsupported files, output paths, collisions, required secondary assets, analysis passes, and estimated job stages. Errors are actionable and tied to a recipe step or file. Recipe preview must never overwrite an input or destination file.

## 4. Processing and effect coverage for this version

The first implementation supports the effects already present in the PlayForm catalog. Preserve each effect's catalog ID, category, parameter ranges/defaults, secondary-input requirements, and analysis requirements. Add no effect solely to imitate another application's inventory. Any new effect proposed during this implementation must have a reviewed FFmpeg implementation, validated parameters, coverage in tests, and a concise user-facing explanation.

### 4.1 Current Edits catalog

- **Loudness:** Normalize Peak, Normalize RMS, EBU R128 Loudness (`loudnorm`), ReplayGain analysis and apply, Dynamic Normalize (`dynaudnorm`), Speech Normalizer (`speechnorm`).
- **Volume:** increase/decrease in dB or multiply by a factor.
- **Silence:** remove leading silence, remove trailing silence, remove all silence longer than a configured duration, and advanced threshold-based silence trimming.
- **Fade:** fade in and fade out.
- **Trim:** select start/end or start/duration.
- **Noise reduction:** FFT denoiser (`afftdn`).
- **Reverse:** reverse audio.

### 4.2 Current Filters catalog

- **EQ:** 10-band EQ, 3-band parametric EQ, high-pass, low-pass, band-pass, notch, bass shelf, treble shelf.
- **Dynamics:** compressor, limiter, expander, noise gate, de-esser.
- **Pitch and speed:** speed without pitch and pitch without speed, with the current FFmpeg-backed implementations and their stated limitations.
- **Time-based:** delay, echo, algorithmic reverb, chorus, flanger, phaser, tremolo, vibrato, convolution reverb.
- **Enhancement:** Crystalizer/transient sharpening.

Convolution reverb requires a readable impulse response file. Recipes must store a portable asset reference or prompt for relinking at load time. They must not embed a machine-specific absolute path as if it were portable.

### 4.3 Capability and safety matrix

Create a catalog-backed capability report for each step. It identifies whether the effect changes duration, needs an analysis pass, needs a secondary input, is supported for audio-only input, is allowed on an audio stream inside video conversion, affects metadata, and can be previewed from a shortened segment. The UI and runner consume the same capability data to avoid contradictory promises.

Before the job starts, validate parameter types and ranges, the selected mode, required input streams, output encoder compatibility, sample rate/bit depth constraints, and secondary files. Preserve order because effects are cumulative. Show warnings for risky or irreversible sound changes and for lossy output, but do not silently reorder effects or normalize settings.

## 5. Recipe data and compatibility

Define a versioned JSON schema, owned by the recipe package. At minimum it contains:

- `schema_version`, stable recipe ID, name, description, and creation/update metadata.
- An ordered `steps` array. Each step has a stable step ID, effect ID, enabled flag, parameter object, and optional note.
- Optional conversion settings, clearly separable from processing settings.
- Optional named groups or section labels if needed for clarity. Grouping is presentational and must not alter execution order.
- Optional asset declarations for secondary inputs, with portable relative-path support and validation.

Validate and migrate data at every load boundary. Reject unknown schema versions with a clear message. Preserve unknown fields when safe so a newer recipe can round-trip through an older build without data loss. Report unknown effect IDs and offer to disable/remove affected steps while retaining the rest of the recipe. Never execute embedded commands or trust recipe paths without validation.

Recipes and existing batch presets use distinct storage kinds. Store recipes via `app_db.user_presets` behind new recipe-specific persistence modules, preserving the existing legacy batch preset migration. Add import/export in a documented format, with explicit overwrite behavior, path and size limits, duplicate-name handling, and validation before persistence.

## 6. Architecture and module ownership

Put new implementation under a dedicated package such as `src/tools/ffmpeg/batch_converter/recipes/`. Exact filenames may follow the repository's conventions, but responsibilities remain separated:

| New module | Responsibility |
|---|---|
| `schema.py` | Versioned recipe/step data structures, canonical serialization, IDs, validation errors. |
| `validation.py` | Catalog-aware validation, mode/stream/output compatibility, assets, warnings, preflight report. |
| `repository.py` | Recipe CRUD, uniqueness rules, import/export, migrations through the user-preset database adapter. |
| `compiler.py` | Convert validated enabled steps into the existing effect tuple contract or an explicit execution plan; no UI imports. |
| `preview.py` | Safe preview job request, temporary output lifecycle, cancellation and cleanup. |
| `job_adapter.py` | Bridge compiled recipe plans to `ConversionRunner` and preserve callbacks/results. |
| `editor_dialog.py` | Recipe creation/editing, step list and parameter form composition. |
| `recipe_bar.py` | Compact selector and actions layered onto the existing converter. |
| `preflight_dialog.py` | Review source inventory, output paths, issues, and run summary. |
| `tests/` | Unit, integration, migration, GUI smoke, FFmpeg execution, and regression coverage. |

Small adapters in `ui.py`, `processing_tab.py`, `job.py`, `conversion_job.py`, and the tool's packaging/import configuration may be needed. Before implementation, verify the smallest correct seam in each file. Do not relocate or rewrite the current effect catalog, conversion panels, Source tab, Destination tab, or whole Batch Converter window as part of this feature. Any functionality that can stay wholly inside the new package should do so.

## 7. Execution and output behavior

Compile a recipe once into an immutable execution plan, validate it, then execute the same plan for every selected file. Do not rebuild user-controlled filter text by shell concatenation. Use the existing FFmpeg wrapper's argument API and safe filter-graph construction. Escape file paths and graph values according to FFmpeg syntax, and test commas, colons, quotes, Unicode, spaces, and Windows drive paths.

Preserve current result statuses, progress, pause-between-files behavior, and cancel-current-file behavior unless a separately reviewed improvement is needed. Keep analysis passes visible in progress and logs. Preflight distinguishes a skipped file from a failure and reports the reason. A failed temporary output is removed. Existing overwrite and delete-original settings remain authoritative and visible. Deleting an original happens only after successful output completion and must not occur for a skipped or failed file.

Maintain deterministic output naming, collision checks, subfolder preservation, and log behavior. Do not create a new default that overwrites or deletes files. Make recipe compilation failures fail before the batch starts. Per-file failures remain isolated and allow the rest of the batch to continue, with retry of failed files as a follow-on capability if the current job model can retain a safe retry list without duplicate processing.

## 8. Implementation sequence and acceptance gates

### Phase 0 — Baseline and seam verification

- Record current Batch Converter behavior and run existing targeted checks before feature work.
- Inventory existing effect IDs, serializers, database preset behavior, command construction, packaging, translation extraction, and test commands.
- Confirm supported FFmpeg versions and the minimum version needed by every current effect.
- Decide and document schema version 1 and the exact UI insertion point without changing the four-tab navigation.

**Gate:** baseline tests and smoke checks pass or known failures are recorded. Existing dirty work in the working tree is not reformatted or included.

### Phase 1 — Recipe core

- Implement schema, stable IDs, validation, canonical JSON, repository, and schema migration.
- Round-trip current effect IDs and default values. Keep legacy presets untouched.
- Implement the compiler and prove it produces the same effect sequence/settings as the existing Processing list.
- Implement unit tests for corrupt data, unknown steps, missing IR files, range errors, version errors, import collisions, and path security.

**Gate:** recipes can be created, stored, loaded, validated, imported/exported, and compiled without Qt dependencies.

### Phase 2 — Additive UI and legacy compatibility

- Add the recipe bar to the current Batch Converter with inactive/default state matching current behavior.
- Add editor operations, searchable effect picker, parameter editing, per-step enable/order/notes, and conversion-setting inclusion controls.
- Make recipe selection and legacy preset selection distinct. Support create-from-current-state without changing current unsaved settings until the user applies it.
- Add translations, accessible names, keyboard focus order, screen reader labels, and narrow-window layout checks.

**Gate:** existing four tabs and current workflows remain intact when no recipe is active. Saved legacy presets still load, save, and delete as before.

### Phase 3 — Preflight, preview, and execution integration

- Add catalog-backed preflight and review dialog.
- Add short-segment preview with temporary-output isolation and guaranteed cleanup.
- Bridge recipe plans to the current job runner using a small adapter. Add per-step/file progress context and retain current log semantics.
- Confirm audio edits on video sources affect the intended audio stream only, and validate unsupported input/output combinations before Begin.

**Gate:** the same recipe compiled for preview and batch has matching processing order and parameters. Preview never touches original/output files. Existing pause, cancel, logging, and per-file result behavior is regression-tested.

### Phase 4 — Full catalog validation and release readiness

- Exercise every current effect's default and boundary values against the supported FFmpeg build, including effects requiring analysis or secondary input.
- Add representative multi-step chains, order-sensitive tests, duration-changing steps, mono/stereo and sample-rate variants, audio-in-video conversion, and mixed-validity batches.
- Verify generated documentation and translations. Add troubleshooting text for missing encoders, unsupported filters, IR relinking, and FFmpeg version mismatches.
- Run the repository's required test, lint, build, packaging, and documentation checks. Inspect build inclusion for all new modules.

**Gate:** clean test suite for the new path, existing Batch Converter regression suite passes, release build includes recipe modules, and user documentation matches behavior.

### Phase 5 — Optional follow-up after the first release

Evaluate shared community recipe bundles, reusable nested recipes, per-file conditional steps, recipes applied by file type or media metadata, advanced chapter/cue-point selection, retry-only-failed-files, and richer waveform previews. These are not prerequisites for the first complete recipe release unless discovery during Phase 0 shows that an existing PlayForm capability makes them low-risk and essential.

## 9. Test plan

- **Schema and repository:** deterministic round-trips, stable IDs, duplicate names, delete confirmation logic, legacy records unaffected, schema migration and rejection, import/export, malformed/oversized payloads, unknown fields/effects, path traversal and symlink handling where applicable.
- **Catalog and compiler:** every effect ID and parameter type, valid bounds, malformed/missing values, order preservation, disabled steps excluded, assets resolved safely, conversion settings included only when selected.
- **FFmpeg integration:** generated argument/filter graph, analysis-pass execution, duration changes, secondary input graph, supported codec combinations, error reporting, temp cleanup, overwrite and delete-original safety.
- **Batch regression:** empty recipe, one-step recipe, mixed chain, selected legacy preset, original folder output, destination folder output, preserved subfolders, collision skip, per-file failure followed by success, pause/resume/cancel, and logs.
- **UI/accessibility:** same four tabs and core controls, no recipe selected behavior, keyboard-only authoring, focus order, accessible descriptions, translations, responsive layout, error messages tied to steps.
- **Quality:** tests run with the repository-supported Python environment and FFmpeg minimum. Add deterministic synthetic test media instead of depending on private user media.

## 10. Documentation and release work

Update `docs/source/en/04-tools.md` after behavior stabilizes. Cover how recipes differ from existing batch presets, recipe creation/editing, included/excluded settings, preview, preflight, portability and impulse-response relinking, import/export, output safety, and troubleshooting. Regenerate built documentation using the repository script instead of hand-editing generated HTML. Update release notes and translation templates using the existing extraction workflow. Make no manual claim of effect support without a catalog and integration test.

## 11. Commit organization

The user requested one targeted commit per changed file. Follow this strictly during implementation:

1. Each commit changes exactly one tracked file.
2. Each commit message names the single module/document and its purpose, for example `feat(recipes): add recipe schema` or `test(recipes): cover recipe schema validation`.
3. Group related one-file commits in a readable sequence by area: schema, persistence, compiler, validation, UI, preview/job integration, tests, translations/docs, release notes.
4. Never put multiple files in one commit, even if they form one feature. Do not create a catch-all implementation commit.
5. Stage by explicit path, inspect `git diff --cached --stat` and `git diff --cached --name-only`, and verify the staged file count is one before committing.
6. Keep each commit narrow. Split unrelated edits to the same file into separate commits only when that gives a useful, reviewable history. A file with a coherent implementation change gets one commit.
7. Leave all pre-existing user changes out of these commits. Before each commit, verify no unrelated staged content is present. Do not reset, stash, amend, or rewrite pre-existing commits.
8. After implementation, report the branch, ordered commit list, tests, and any outstanding failures.

This makes a multi-file implementation produce a correspondingly organized sequence of single-file commits rather than bundling all files into one commit.

## 12. Completion criteria

The work is ready for this version when users can author and reuse safe, portable recipes for the complete current PlayForm edit/filter catalog; see and change effect order and parameters; validate and preview representative input; apply recipes to audio batch conversions without disturbing the familiar four-tab interface; understand preflight, output, and per-file results; continue to use existing conversion presets; and export/import recipes with versioned validation. Automated tests cover the new modules and protect current Batch Converter behavior. Documentation, translations, packaging, and the required single-file commit history are complete.
