# Test Catalog Design

## Purpose

The test catalog converts customer-authored spreadsheets, CSV files, and other test documentation into a portable YAML model. It separates reusable test definitions from execution results and supports bidirectional links to the delivery backlog.

- Schema: [test-catalog.schema.json](../../.copilot/skills/test-catalog-generation/references/test-catalog.schema.json)
- Generator: [test-catalog generation skill](../../.copilot/skills/test-catalog-generation/SKILL.md)
- Backlog schema: [delivery.schema.json](../../.copilot/skills/delivery-manifest-generation/references/delivery.schema.json)

## Conceptual model

| Object | Purpose |
| --- | --- |
| Test case | Reusable objective, setup, test data, actions, and expected results |
| Test suite | Static, requirement-based, or query-based grouping of test cases |
| Test plan | Scope and governance for a sprint, milestone, release, or test objective |
| Configuration | Environment variation such as locale, browser, device, or operating system |
| Imported run | Historical execution evidence, outcomes, actual results, and defects |

A test definition is reusable across suites, plans, and runs. Mutable execution data does not belong in the reusable definition.

## Backlog interoperability

Traceability is bidirectional:

```yaml
test_cases:
  - id: sign-in:TC-001
    source_id: TC-001
    title: Sign in with valid credentials
    objective: Confirm that a registered user can sign in.
    traceability:
      requirement_ids: [FR-005]
      story_ids: [E1-F1-S1]
    preconditions:
      - A registered test account exists.
    steps:
      - sequence: 1
        action: Submit valid test account credentials.
        expected_results:
          - The user is signed in and the home page is displayed.
    sources:
      - path: projects/example/input/test-cases.xlsx
        sheet: Sign In
        rows: [2]
```

The corresponding delivery item uses the same canonical test ID:

```yaml
- id: E1-F1-S1
  test_ids:
    - sign-in:TC-001
```

Tests default to User Story links. Feature links are reserved for tests that span Stories or validate Feature-level concerns. Feature coverage from Story tests is derived rather than duplicated.

## Generic workbook design considerations

The following illustrative structures describe common test-workbook patterns:

- A high-level scenario tab with requirement mappings, scenario names, descriptions, and objectives.
- Optional scope or estimate tabs, including hidden worksheets.
- Functional test tabs such as Sign In, Profile Settings, and Search.
- Detailed case columns for identifiers, setup, actions, expected results, and optional execution evidence.
- Repeated source IDs such as `TC-001` across tabs, requiring stable namespaced catalog IDs.
- Merged and continuation rows, requiring logical-row reconstruction rather than treating each physical row as a separate test.

Blank conversation, status, and defect columns do not create execution records. Populated values belong under imported runs rather than reusable test cases.

## Standards basis

The design uses publicly described concepts from:

- [ISO/IEC/IEEE 29119-3:2021](https://www.iso.org/standard/79429.html), which specifies test-documentation templates applicable across software lifecycle models.
- [IEEE 829-2008](https://standards.ieee.org/ieee/829/3787/), a superseded test-documentation standard replaced by the ISO/IEC/IEEE 29119 family.
- [Azure Test Plans test cases](https://learn.microsoft.com/en-us/azure/devops/test/create-test-cases), which pair actions with expected results and support requirement links, configurations, suites, and reusable cases.
- [Azure Test Plans test plans](https://learn.microsoft.com/en-us/azure/devops/test/create-a-test-plan), which organize reusable cases into suites for a sprint or milestone and track execution separately.

The repository schema is industry-aligned and tool-portable. It does not claim formal compliance or reproduce proprietary standard templates.
