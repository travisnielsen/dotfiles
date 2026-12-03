---
name: delivery-manifest-generation
description: "Generate or regenerate a schema-valid delivery.yaml from all project requirements and planning files. Use when: create delivery manifest, convert CSV or Markdown requirements, infer epics/features/stories, consolidate project inputs, build delivery.yaml, or validate a generated delivery hierarchy. Reads projects/<project-name>/input/ and writes projects/<project-name>/output/delivery.yaml."
---

# Delivery Manifest Generation

Generate a canonical Epic -> Feature -> Story delivery manifest from all available project input artifacts.

## Workspace and installed resources

Resolve `projects/` relative to the user's selected workspace, not the skill or
dotfiles checkout. Installed tools and schemas live beside this `SKILL.md`;
the examples use the personal installation under `$HOME/.copilot/skills/`.
Use an activated Python 3.11+ environment with this skill's `requirements.txt`.

## Inputs

- Project name supplied by the user or resolved from an unambiguous directory under `projects/`.
- Every regular file recursively under `projects/<project-name>/input/`.
- Shared schema: `$HOME/.copilot/skills/delivery-manifest-generation/references/delivery.schema.json`.

Never modify source files in the project's `input/` directory.

## Output

Write exactly one canonical manifest to:

`projects/<project-name>/output/delivery.yaml`

The output is YAML, not JSON. Begin it with a `yaml-language-server` `$schema`
comment pointing to the resolved absolute path of this skill's
`references/delivery.schema.json`. Expand the installation path before writing
the comment; YAML tooling does not expand `$HOME` inside the generated file.

Do not overwrite an existing output manifest until the proposed hierarchy has been validated. When regenerating, preserve stable IDs and user-maintained write-back fields whenever the corresponding work item still exists.

## Supported Sources

Use structured readers instead of ad hoc text manipulation whenever possible:

- Markdown and text: headings, tables, lists, requirement statements, acceptance criteria, and explicit parent references.
- CSV and TSV: headers, identifiers, parent columns, type/tier columns, and row order.
- JSON and YAML: parse structurally and preserve explicit hierarchy and IDs.
- Spreadsheet formats: use an available workbook parser and inspect every non-empty sheet.
- Other common document formats: use an available extractor; report files that cannot be read.

Do not silently skip unsupported, empty, malformed, binary, or contradictory files. Include them in the findings and ask the user how to proceed when they affect coverage.

## Workflow

### 1. Resolve the project

1. Use the project name provided by the user.
2. Otherwise list directories under `projects/`.
3. Select automatically only when exactly one project exists.
4. Ask the user to choose when multiple projects exist.
5. Hard-fail if `projects/<project-name>/input/` does not exist or contains no usable files.

### 2. Inventory all input

1. Recursively enumerate every regular file under the project input directory, including ignored files.
2. Classify each file by format and record whether it was parsed successfully.
3. Build a source ledger containing file path, discovered identifiers, headings/tables, and candidate work items.
4. Treat an existing input or output `delivery.yaml` as a prior manifest: use it to preserve IDs and write-back values, but reconcile it against all other current inputs.

### 3. Normalize evidence

For each candidate work item, retain:

- Source file path relative to the repository root.
- Explicit source identifier, if present.
- Explicit test-case identifiers or test citations associated with the requirement, including citations attached at either Feature or Story grain.
- Title and descriptive text.
- Parent reference or surrounding heading hierarchy.
- Acceptance criteria or verifiable requirement statements.
- Concrete examples such as request/response payloads, event samples, schemas, field values, and required/optional annotations.
- Source status, when present.
- Phase, layer, service, dependencies, and outcome where stated.
- Conflicts or assumptions requiring user confirmation.

Never invent a requirement merely to fill the hierarchy.

Exclude a candidate from the generated hierarchy when its explicit source status, after trimming whitespace and ignoring case, is `done`. Keep the item in the source ledger and report it as excluded. When regenerating, remove a previously generated work item that is now marked `done`; do not infer completion from descriptive prose or from a missing status.

### 4. Build the hierarchy

Apply these rules in order:

1. Preserve explicit Epic, Feature, and Story classifications and parent references.
2. Interpret portfolio outcomes or broad product goals as Epics.
3. Interpret coherent capabilities or deliverables spanning multiple stories as Features.
4. Interpret independently testable user outcomes or requirements as Stories.
5. Split compound stories only when each result is independently testable.
6. Do not create a Feature with no Stories or an Epic with no Features.
7. Remove empty parent Features and Epics after excluding completed source items.

Use schema-compatible IDs:

- Epic: `E1`, `E2`, ...
- Feature: `<epic-id>-F1`, `<epic-id>-F2`, ...
- Story: `<feature-id>-S1`, `<feature-id>-S2`, ...

Preserve explicit or previously generated IDs. Assign new IDs deterministically in source order. Never reuse an ID for a different work item.

### 5. Resolve required fields

Use these framework defaults without prompting:

```yaml
schema: 1
ado_process: Agile
state_map:
  New: [factory:planning, factory:ready, factory:split]
  Active: [factory:queued, factory:running, factory:blocked, factory:conflict]
  Resolved: [factory:pr-open]
  Closed: [factory:done]
  Removed: [abandoned]
```

For hierarchy fields:

- `tier`: preserve or derive it when useful to downstream consumers; otherwise omit it because hierarchy position determines the value.
- `ado_id`: preserve a positive existing value; otherwise omit it.
- `evidence`: include at least one repository-relative input path for every node.
- `layer`: use `experience`, `intelligence`, `orchestration`, or `platform` when supported by source evidence; otherwise use `unclassified`.
- `phase`: use an integer from 1 through 4 only when explicit source evidence or a user-confirmed mapping supports it; otherwise omit it.
- `source_id`: preserve an explicit source identifier when one exists.
- `test_ids`: include an ordered, de-duplicated array of canonical individual test-case identifiers when the source links a Feature or Story to tests. Do not add this field to Epics.
- `status`, `due_date`, `notes`, and `category`: preserve non-empty source values without treating them as canonical workflow fields.
- `acceptance_criteria`: derive only from explicit, testable source statements or user-confirmed criteria.
- Example payloads: preserve their object structure, field names, representative values, and required/optional semantics in the acceptance criteria of every story that produces or consumes that contract. Normalize comments or annotations into valid field semantics rather than copying malformed pseudo-JSON.

Ask concise, grouped questions when required product meaning is unresolved, especially:

- Epic outcomes.
- Ambiguous parent-child relationships.
- Missing or non-testable acceptance criteria.
- Whether concrete sample payloads, API examples, event examples, or data contracts should be included in the relevant stories' acceptance criteria when the source does not make their scope clear. Recommend inclusion and list the affected stories and fields.
- Ambiguous required/optional payload fields, inconsistent field names, invalid sample syntax, or uncertainty about which workflows share a sample contract.
- Conflicting requirements or duplicate identifiers.

Offer a proposed value and its source-based rationale when possible. Do not ask about fields that can be determined from explicit evidence.

#### Test-case citation normalization

Normalize test traceability before writing `test_ids`:

1. Read both requirement-to-test citation sources and available test-case catalogs. Keep requirement IDs such as `FR001`, `FR-003`, and `NFR001` separate from test IDs.
2. Attach each test ID to the lowest-level work item it directly verifies. Default to the User Story when a test verifies a requirement, behavior, or acceptance criterion represented by that Story.
3. Attach a test ID to a Feature only when the test validates behavior spanning multiple child Stories or verifies a Feature-level concern such as end-to-end flow, performance, security, accessibility, resilience, or release acceptance.
4. Do not copy all child Story test IDs onto their parent Feature. Feature coverage is derived from child Stories; `feature.test_ids` contains only tests that independently operate at Feature scope.
5. When a source maps one test to a Feature but its text clearly identifies exactly one child Story, place it on that Story and record the source mapping in evidence. If the target remains ambiguous, preserve the source-level Feature link and report the ambiguity rather than guessing.
6. Preserve each catalog's exact canonical test ID spelling, including its prefix, separator, and zero padding (for example, `TC-001`).
7. Split cells containing multiple explicit test IDs on unambiguous delimiters such as commas, semicolons, or line breaks.
8. Expand an inclusive numeric range into one array item per test case. For example, `TC01-TC05` becomes `[TC01, TC02, TC03, TC04, TC05]`, and `TC-001-TC-003` becomes `[TC-001, TC-002, TC-003]`.
9. Expand a range only when both endpoints have the same prefix and compatible numeric width. Preserve the left endpoint's separator and zero padding, then reconcile every result against the test catalog when one is available.
10. Never store a range token, comma-separated list, worksheet citation, or free-form prose as one `test_ids` entry. A `test_ids` element identifies exactly one test case.
11. De-duplicate IDs while preserving source order. The same test ID may appear on more than one Feature or Story when it genuinely verifies multiple requirements.
12. If a cited test ID or expanded member does not exist in an available test catalog, retain the traceability finding but stop and report the unresolved reference rather than silently inventing or dropping an ID.
13. If range syntax is ambiguous, descending, mixes prefixes, or has incompatible padding, ask for clarification instead of guessing.

### 6. Generate deterministically

Order Epics, Features, and Stories by preserved prior order, then explicit source ordering, then stable source path and row/section order. Use block-style YAML with stable key ordering and no YAML anchors.

Required key order:

1. Root: `schema`, `ado_process`, `state_map`, `epics`.
2. Epic: `id`, optional `tier`, `title`, `outcome`, `layer`, optional source metadata, optional `ado_id`, `evidence`, `features`.
3. Feature: `id`, optional `tier`, `title`, `layer`, `summary`, optional source metadata, optional `test_ids`, optional `ado_id`, optional `github_issue`, `evidence`, `stories`.
4. Story: `id`, optional `tier`, `title`, `layer`, optional `phase`, optional `summary` and enrichment, optional source metadata, optional `test_ids`, `acceptance_criteria`, `evidence`.

Quote strings when YAML could reinterpret them as booleans, nulls, dates, numbers, or comments.

### 7. Validate before completion

Run:

```bash
python3 $HOME/.copilot/skills/delivery-manifest-generation/tools/validate_delivery.py \
  projects/<project-name>/output/delivery.yaml
```

Validation must pass before reporting success. Correct local generation defects and rerun validation. If validation depends on missing source meaning, ask the user rather than weakening the schema or fabricating content.

## Completion Report

Report:

1. Output path.
2. Number of parsed, unsupported, empty, and malformed input files.
3. Epic, Feature, and Story counts.
4. Preserved and newly assigned ID counts.
5. Assumptions confirmed by the user.
6. Source items excluded because their status is `done`.
7. Remaining conflicts or uncovered source material.
8. Validation result.
9. Count of Features and Stories with test traceability, unique referenced test IDs, expanded ranges, and unresolved test references.
