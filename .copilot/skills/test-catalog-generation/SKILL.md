---
name: test-catalog-generation
description: "Generate or regenerate a schema-valid test-catalog.yaml from customer spreadsheets, CSV files, and test documentation. Use when: import test cases, convert an Excel test workbook, build a test catalog, normalize test IDs, create test suites or plans, preserve test execution evidence, or link tests to backlog Features and User Stories. Reads projects/<project-name>/input/ and writes projects/<project-name>/output/test-catalog.yaml."
---

# Test Catalog Generation

Generate a portable catalog of test definitions from every relevant customer artifact in a project input directory. Preserve source evidence, normalize structure without inventing test intent, and make the result interoperable with `$HOME/.copilot/skills/delivery-manifest-generation/references/delivery.schema.json`.

## Workspace and installed resources

Resolve `projects/` relative to the user's selected workspace, not the skill or
dotfiles checkout. Resolve tools and `references/test-catalog.schema.json` beside
this `SKILL.md`; command examples use `$HOME/.copilot/skills/`.
Use an activated Python 3.11+ environment with this skill's `requirements.txt`.
The bundled parser dependency handles XLSX; use an appropriate available reader
for XLS, ODS, PDF, or DOCX, and report unsupported formats rather than skipping them.

## Inputs

- Project name supplied by the user or resolved from an unambiguous directory under `projects/`.
- Every regular file recursively under `projects/<project-name>/input/` that contains test definitions, scenarios, scope, configurations, plans, or execution evidence.
- Shared schema: `$HOME/.copilot/skills/test-catalog-generation/references/test-catalog.schema.json`.
- Optional backlog manifest: `projects/<project-name>/output/delivery.yaml` for validated traceability targets.

Never modify files in `projects/<project-name>/input/`.

For Python-based spreadsheet parsing and validation, use the selected workspace environment and install dependencies from this skill's `requirements.txt` when they are not already available.

## Output

Write exactly one canonical catalog to:

`projects/<project-name>/output/test-catalog.yaml`

Begin it with a `yaml-language-server` `$schema` comment pointing to the resolved
absolute path of this skill's `references/test-catalog.schema.json`. Expand the
installation path first; YAML tooling does not expand `$HOME` in generated files.

Do not overwrite an existing catalog until the proposed catalog validates. When regenerating, preserve stable canonical IDs and user-maintained links for corresponding tests.

## Industry-Aligned Model

The model is informed by ISO/IEC/IEEE 29119-3 test-documentation concepts, common ISTQB terminology, and Azure Test Plans practices without reproducing proprietary standard text.

- A **test case** is a reusable test definition with an objective, preconditions, test data, ordered actions, expected results, postconditions, and requirement traceability.
- A **test step** pairs one tester action with one or more observable expected results. Split materially different workflows into separate test cases rather than data iterations.
- A **test suite** groups reusable test cases statically, by requirement, or by query.
- A **test plan** defines testing scope for a release, sprint, milestone, or objective and references suites, configurations, entry criteria, and exit criteria.
- A **configuration** defines an execution variation such as browser, operating system, locale, device, environment, or model version.
- A **test run** is execution evidence against a version/build and environment. Keep mutable outcomes, actual results, defects, and timestamps separate from reusable test definitions.

Use the smallest useful representation supported by source evidence. Do not fabricate steps, expected results, priorities, owners, configurations, dates, or execution outcomes.

## Supported Sources

Use structured readers:

- XLSX/XLS/ODS: inspect every worksheet, including hidden sheets; account for merged cells, formulas, continuation rows, filters, and hidden rows/columns.
- CSV/TSV: detect headers, delimiters, multiline cells, and encoding.
- YAML/JSON/XML: parse structurally.
- Markdown/text/DOCX/PDF: extract tables, headings, numbered procedures, and explicit metadata with an appropriate reader.

Do not silently skip unsupported, malformed, protected, empty, or contradictory content. Record every input and worksheet in `sources` with its parse status.

## Workflow

### 1. Resolve and inventory

1. Resolve `projects/<project-name>/input/`; ask only when the project is ambiguous.
2. Recursively enumerate all regular files, including ignored files.
3. Parse all relevant documents and every non-empty spreadsheet tab.
4. Classify each source or tab as test cases, scenarios, scope, plan, suite, configuration, execution, reference, or unknown.
5. Build a source ledger before generating test objects.

### 2. Interpret customer structures

For structured test workbooks, use the following illustrative mappings while still inferring by meaning rather than exact header spelling:

| Customer field or tab | Canonical target |
| --- | --- |
| `TC_ID` | `test_cases[].source_id`; use as `id` only when globally unique |
| `Module` | `test_cases[].module` and candidate suite grouping |
| `Scenario` | `test_cases[].title` |
| `User Input` | step-level `test_data` or action detail, according to context |
| `Preconditions` | `test_cases[].preconditions[]` |
| `Test Steps` | `test_cases[].steps[].action` |
| `Expected Bot Prompt` | step `expected_results[]` or `overall_expected_results[]` |
| `QA Validation Steps` | observable expected results; do not misclassify validation assertions as tester actions |
| `Conversation ID` | imported run result `conversation_id`, never reusable test definition data |
| `Status` | imported run result `outcome` only when it clearly represents execution; otherwise test-case lifecycle `status` |
| `Linked Defect` | imported run result `defect_ids[]` |
| `Remarks` | test notes or run-result notes according to context |
| High-level scenario `FRD Mapping` | suite/scenario `traceability.requirement_ids[]`; normalize each requirement ID separately |
| High-level `Description` / `Objective` | suite description/objective or plan scope |
| Scope/estimate tab | plan scope, candidate suites, estimates retained in notes; never synthesize nonexistent test cases to meet estimates |
| Disclaimer/reference tab or row | source notes, not a test case |

Generic example tabs might include Sign In, Profile Settings, and Search. Treat domain tabs/modules as candidate suites. Include hidden scope or estimate tabs when present. Handle merged and continuation rows by forward-filling only fields visually merged for the same logical case; never forward-fill through an unrelated blank.

### 3. Create stable unique IDs

1. Every `test_cases[].id` must be globally unique within the catalog and stable across regeneration.
2. Preserve the customer ID as `source_id` exactly, except trimming surrounding whitespace.
3. If a source ID is globally unique, it may also be the canonical `id`.
4. If IDs repeat across tabs/modules—as in separate tabs each containing `TC-001`—derive a deterministic namespaced ID such as `sign-in:TC-001`. Use the normalized stable sheet/module slug plus the exact source ID.
5. Preserve prior canonical IDs for corresponding source path, sheet, row, and source ID. Never renumber merely because source order changes.
6. Expand customer ranges such as `TC01-TC05` into individual IDs before linking. Apply the range-normalization rules from the delivery-manifest generation skill.

### 4. Normalize test cases

1. Create one case per distinct workflow. Use parameterized `test_data` for data variations only when actions and expected behavior remain the same.
2. Pair each action with explicit expected results. When a source has one combined procedure and one combined validation block, retain one step rather than inventing a step-by-step pairing.
3. Set `objective` from an explicit objective, validation purpose, scenario description, or a faithful concise restatement. Flag cases whose objective cannot be supported.
4. Preserve preconditions, inputs, expected prompts, validations, postconditions, attachments, tags, and automation references when present.
5. Record exact source path, sheet, rows, and cells in `sources`.
6. Keep credentials, secrets, and unmasked sensitive personal data out of the catalog. Record a safe placeholder and report the redaction.

### 5. Link tests to the backlog

Use bidirectional traceability:

1. In `test-catalog.yaml`, place external requirement identifiers in `traceability.requirement_ids` and validated delivery IDs in `story_ids` or `feature_ids`.
2. Default to `story_ids`: link a test to the lowest-level User Story whose requirement or acceptance criteria it verifies.
3. Use `feature_ids` only for tests spanning multiple Stories or Feature-level end-to-end, security, performance, accessibility, resilience, or release behavior.
4. Do not duplicate all Story-level links at Feature level. Feature coverage is derived through its Stories.
5. In `delivery.yaml`, each linked Feature or Story lists the same canonical catalog IDs under `test_ids`.
6. Validate every backlog target against `delivery.yaml` and every backlog `test_ids` value against the catalog when both files exist. Report unresolved or asymmetric links; do not guess.
7. Keep original customer requirement IDs even when no delivery item has yet been mapped.

### 6. Build suites, plans, configurations, and runs

- Create suites only from explicit grouping or strong structural evidence such as worksheet/module grouping. A test can belong to more than one suite.
- Create plans only when source material supplies plan-level scope or when the user explicitly requests a proposed plan. Label unsupported proposals as assumptions and seek confirmation.
- Create configurations only from explicit execution dimensions.
- Add `imported_runs` only for genuine execution records. Blank tracking columns do not create a run. Never infer `passed` from a documented expected result.
- A reusable test case can be referenced by many plans and runs; do not clone definitions for each plan.

### 7. Generate deterministically

Use block-style YAML without anchors. Order objects by preserved prior order, then source file, worksheet order, and row order. Recommended key order:

1. Root: `schema`, `catalog`, `sources`, optional `configurations`, `test_cases`, optional `test_suites`, optional `test_plans`, optional `imported_runs`.
2. Test case: `id`, `source_id`, `title`, `objective`, descriptive/classification fields, `traceability`, `preconditions`, `test_data`, `steps`, `postconditions`, `overall_expected_results`, configuration/tags/automation/owner, `sources`, `notes`.
3. Step: `sequence`, `action`, `expected_results`, optional `test_data`, optional `attachments`.

Quote strings that YAML could reinterpret as numbers, dates, booleans, null, or comments.

### 8. Validate

Run:

```bash
python3 $HOME/.copilot/skills/test-catalog-generation/tools/validate_test_catalog.py \
  projects/<project-name>/output/test-catalog.yaml \
  --delivery projects/<project-name>/output/delivery.yaml
```

Omit `--delivery` when no delivery manifest exists. Validation must pass before reporting success. Do not weaken validation to accommodate malformed source data.

## Quality Gates

- Every source and non-empty worksheet is accounted for.
- Every test has a globally unique stable ID, objective, at least one action/expected-result pair, and source reference.
- Step sequence numbers are unique and contiguous from 1 within each case.
- All suite, plan, configuration, run, and backlog references resolve when their target file/object is available.
- Test design and execution evidence remain separate.
- Requirement ranges and test ranges are expanded to individual array entries.
- No unsupported source meaning is presented as fact.

## Completion Report

Report:

1. Output path and validation result.
2. Parsed, partial, unsupported, empty, and malformed files/tabs.
3. Counts for cases, suites, plans, configurations, and imported runs.
4. Duplicate source IDs resolved through namespacing.
5. Cases missing source-supported objectives, expected results, or traceability.
6. Story-, Feature-, requirement-, and unlinked test counts.
7. Expanded ranges, unresolved IDs, asymmetric backlog links, and assumptions.
8. Source content intentionally excluded or redacted.

## Standards Basis

- ISO/IEC/IEEE 29119-3:2021 defines test-documentation templates applicable across software lifecycle models.
- IEEE 829-2008 is superseded by the ISO/IEC/IEEE 29119 family; do not claim IEEE 829 compliance.
- Azure Test Plans uses reusable test cases with action/expected-result steps, configurations, suites, plans, requirement links, and separate runs.

This schema is industry-aligned and tool-portable; it is not a certification of conformance to any proprietary standard.
