# Agile Planning Flow for GitHub Projects (Iterative Development)

This guide explains how to plan work across iterations using the structure:

Epic -> Feature -> User Story

It is tailored to this repository's GitHub Project setup.

## 1. Role of Each Work Item

### Epic (multi-iteration outcome)

- Represents a meaningful business outcome across a broad timeline.
- Spans multiple iterations.
- Used for strategic prioritization, not sprint commitment.

### Feature (capability slice)

- Represents a deliverable capability under an Epic.
- Can span multiple iterations.
- Should be small enough to complete in about 1 to 3 iterations when possible.

### User Story (iteration unit)

- Represents a testable, user-centered slice of value under a Feature.
- Should fit within one iteration.
- If a story does not fit, split it before committing to the sprint.

## 2. How Iteration Should Be Used in GitHub Projects

### Core rule

- Set Iteration on User Stories.
- Do not rely on Iteration for Features/Epics.

### Why

- The GitHub Projects Iteration field stores one iteration value, not a date range.
- Features often span multiple iterations, so one Iteration value is misleading at Feature level.

### Recommended timeline representation

- Use Start date and Target date fields for Feature-level roadmap bars.
- Use Iteration only for Story-level sprint planning.

## 3. Field Usage Model (Recommended)

- Epic field: set on Features.
- Parent issue: set on Stories to link each Story to its Feature.
- Iteration field: set on Stories only.
- Status field: move Stories through Backlog -> Ready -> In progress -> In review -> Done.

## 4. Planning Cadence

### Quarterly or monthly planning

- Prioritize Epics based on outcomes.
- Sequence Features within each Epic.
- Break Features into Stories with clear acceptance criteria.

### Pre-iteration planning

- Pull only ready Stories into the next Iteration.
- Confirm each Story can be completed within one iteration.
- Leave Features in roadmap/backlog views as planning containers.

### During iteration

- Track progress at Story level.
- Move Story statuses as work progresses.
- Re-scope by splitting Stories rather than carrying oversized ones.

### Iteration close

- Review done/not-done Stories.
- Re-forecast remaining Stories under each Feature.
- Update Feature dates and roadmap based on actual throughput.

## 5. Definition-of-Ready and Definition-of-Done Heuristics

### Story Definition of Ready

- Clear user value statement.
- Acceptance criteria are testable.
- Dependencies are identified.
- Estimated size fits one iteration.

### Story Definition of Done

- Acceptance criteria met.
- Tests and validation completed.
- Documentation/notes updated.
- Merged and deployed according to team policy.

## 6. Anti-Patterns to Avoid

- Assigning Iteration to Epics and expecting accurate timeline behavior.
- Committing Features directly to a sprint instead of Stories.
- Carrying oversized Stories across multiple iterations repeatedly.
- Using status movement on Features as a substitute for Story-level execution tracking.

## 7. Practical Checklist for This Project

- Keep Epics as long-horizon outcome buckets.
- Keep Features as cross-iteration capability containers.
- Ensure every Story has a Parent issue (Feature).
- Assign Iteration only on Stories selected for the sprint.
- Use Story completion to compute Feature progress.
- Re-plan remaining Stories each iteration boundary.

---

If you later add workflow automation, prioritize these two automations first:

1. Validate new Stories have Parent issue + acceptance criteria.
2. Block sprint start if selected Stories have no Iteration value.
