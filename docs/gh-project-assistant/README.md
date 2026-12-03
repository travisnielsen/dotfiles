# GH Project Assistant

Personal skills and an agent for planning **and maintaining** backlogs in existing
GitHub Projects. This framework lives in dotfiles; planning inputs and generated
artifacts belong to the workspace you are working on.

## Capabilities

| Operation | Skill |
| --- | --- |
| Consolidate requirements into a delivery manifest | [delivery-manifest-generation](../../.copilot/skills/delivery-manifest-generation/SKILL.md) |
| Draft and refine Epics, Features, and Stories | [backlog-authoring](../../.copilot/skills/backlog-authoring/SKILL.md) |
| Deploy/reconcile issues and Project Epic metadata | [backlog-project-deployment](../../.copilot/skills/backlog-project-deployment/SKILL.md) |
| Verify, repair, or reassign Story parents | [link-stories-to-features](../../.copilot/skills/link-stories-to-features/SKILL.md) |
| Transfer existing issues while preserving history and Project metadata | [backlog-issue-transfer](../../.copilot/skills/backlog-issue-transfer/SKILL.md) |
| Generate test catalogs and validate backlog traceability | [test-catalog-generation](../../.copilot/skills/test-catalog-generation/SKILL.md) |

Use the [gh-project-assistant agent](../../.copilot/agents/gh-project-assistant.agent.md)
to route these operations. It also supports reviewed maintenance of existing
Status, Iteration, priority, date, and issue metadata through `gh` when no packaged
script implements the requested change. Those operations are not automatic bulk
synchronization: the agent inspects the target, proposes changes, and requests confirmation.

## Optional GitHub MCP integration

MCP supplements the CLI workflows; it is not a dependency or a replacement for
their safeguards. Enable/authenticate a GitHub MCP server separately through your
host's trusted configuration. No server configuration or credentials are copied
into dotfiles. The agent permits `github-mcp-server/*` tools when that server is
exposed; a differently named server must be enabled in the host's agent tool
selection. Changing the allowlist is not a permission grant.

| Operation | Routing |
| --- | --- |
| Issue search/details, comments, labels, parent/sub-issues, PR context | Optional discovered MCP read tools; CLI remains the default |
| Project fields/options/items | MCP only if those exact capabilities are exposed; otherwise `gh api graphql` |
| Deployment, Epic reconciliation, hierarchy repair, transfer, deletion | Packaged CLI workflows, preserving previews/checkpoints/confirmations |
| Other metadata writes | Reviewed CLI operation, or an exposed MCP mutation when the user requests MCP; confirmation and verification required |

Tool capabilities vary by server, host, and enabled toolsets. Discover actual
schemas rather than assuming a generic GraphQL mutation tool exists. Issue
custom-field access does not prove access to Project item fields.

MCP and CLI can authenticate as different users. Check the exact target through
the selected backend. Report access failures rather than silently switching
identities; after an ambiguous write failure, inspect state before any retry.
When MCP-only execution is requested, missing capabilities block that operation
instead of triggering CLI fallback.

Example request:

```text
Use available GitHub MCP read tools to inspect the issues and parent links in
OWNER/REPO. Report missing capabilities and propose repairs without changing
anything. Use the packaged workflow for any later confirmed hierarchy repairs.
```

Integration check on 2026-12-03: the session's exposed `list_issues` MCP tool
successfully read `travisnielsen/dotfiles` (zero issues). The discovered issue
reader supports parent/sub-issue inspection, and a PR reader is available.
Project-specific reads/writes and MCP mutations were not verified or required;
no remote writes were made. Restart the agent to load its updated tool selection.

### Set up GitHub MCP in a VS Code workspace

**The developer/operator owns server setup, authentication, and approvals.**
Installing GH Project Assistant does not perform those actions. Workspace setup
shares a server definition with a project; user-level configuration is an
alternative when you want the same server across workspaces.

The agent should offer these instructions when MCP is requested, a relevant
capability is missing, or authentication/startup fails. It should explain the
specific gap and CLI alternative, not require MCP for a working CLI workflow.
It must not change server configuration or trust without an explicit request.

#### 1. Select the workspace and configuration format

Open the target workspace in VS Code. For Ubuntu WSL2, use the **WSL-connected
window** in which the agent runs. Check whether a GitHub server is already
available before adding another one.

In the intended chat session, run **Chat: Open Customizations** and select
**MCP Servers**, then **Add Server**. Alternatively, run **MCP: Add Server**.
Choose **HTTP**, enter `https://api.githubcopilot.com/mcp/`, and use the server ID
`github-mcp-server` to match this agent's tool entry.

Current configuration formats differ by harness:

| Session/configuration | Workspace location | Root property |
| --- | --- | --- |
| Copilot harness (current native configuration) | `.mcp.json` at the workspace root | `mcpServers` |
| Older/editor-managed Local harness | `.vscode/mcp.json` | `servers` |

For new Copilot configurations, prefer workspace-root `.mcp.json`. Its guided
destination may require the experimental `chat.mcp.workspaceRootConfig.enabled`
setting. Follow the active host's setup UI and the official configuration
reference rather than assuming `.vscode/mcp.json` is read directly by Copilot.

For reference, the native Copilot workspace entry is:

```json
{
  "mcpServers": {
    "github-mcp-server": {
      "type": "http",
      "url": "https://api.githubcopilot.com/mcp/",
      "tools": ["list_issues", "search_issues", "issue_read", "pull_request_read"]
    }
  }
}
```

The tool list deliberately starts with read operations. Discover the server's
actual tool names; adjust the selection only for needed capabilities. This list
does not enable Project mutations or grant permissions.

For an older editor-managed workspace, the equivalent entry uses a different
schema; enable the read tools through the host's tool selection:

```json
{
  "servers": {
    "github-mcp-server": {
      "type": "http",
      "url": "https://api.githubcopilot.com/mcp/"
    }
  }
}
```

Use **one applicable configuration**, not both. Merge only the server entry into
an existing file; do not replace other servers. These are instructions/examples,
not files installed by dotfiles.

For personal native Copilot setup instead, select **Global > Copilot Global**.
The default user file is `~/.copilot/mcp-config.json` (or under `COPILOT_HOME`).
For WSL/remote sessions, user configuration refers to the host where the harness
runs; Windows user configuration and saved credentials are not automatically
forwarded to WSL.

#### 2. Authenticate and enable tools

Review the publisher/endpoint and workspace/server trust before starting.
Workspace configuration can inherit Workspace Trust rather than show a separate
server prompt. Use the session's MCP controls or **MCP: List Servers** to start
the server and choose **Authenticate** when offered. Complete GitHub browser
sign-in/OAuth yourself, reviewing the requested account and permissions.

Do not paste tokens into chat, commit credentials, or add literal authorization
headers to workspace files. Organization/enterprise policy can restrict MCP or
GitHub access; ask the administrator when blocked rather than bypassing policy.
`gh auth login` does not prove that the MCP connection is authenticated.

Enable only needed tools and confirm the custom agent can see the server in its
tool selection. A different server ID needs a corresponding agent selection.
Reload/restart the agent session after configuration changes if necessary.

#### 3. Verify a real read

Ask the agent:

```text
Use GitHub MCP to list up to five issues in OWNER/REPO, returning only issue
numbers, titles, and states. Show the tool used. Do not write to GitHub.
If MCP is unavailable, report the setup problem rather than falling back.
```

Replace the repository with your actual target and inspect the tool result.
An empty successful response is valid; a plausible answer without an MCP call
does not verify setup. Check Project fields/items separately if needed; repository
read access does not establish Project access or mutation support.

If no tool appears, check the selected session/harness, configuration location,
server enablement/output, organization policy, and agent tool selection.
For permission failures, verify the OAuth account and target access. Report the
failure before switching backends; do not silently retry writes through CLI.

Setup references (checked 2026-12-03):

- [VS Code: Add MCP servers](https://code.visualstudio.com/docs/agent-customization/mcp-servers)
- [VS Code: MCP configuration formats and locations](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
- [VS Code: Manage servers, trust, and remote workspaces](https://code.visualstudio.com/docs/agents/run/manage-mcp-servers)
- [GitHub: Set up the GitHub MCP server](https://docs.github.com/en/copilot/how-tos/provide-context/use-mcp/set-up-the-github-mcp-server)

## Installation and prerequisites

Follow the [dotfiles setup](../../README.md#set-up-another-ubuntu-or-macos-machine).
The existing personal-directory links expose all six skills and the agent; no
separate clone, plugin, MCP configuration, or new symlink is required.

Use Python 3.11+ and an isolated environment. For example:

```bash
python3 -m venv "$HOME/.local/share/gh-project-assistant/venv"
source "$HOME/.local/share/gh-project-assistant/venv/bin/activate"
python -m pip install \
  -r "$HOME/.copilot/skills/backlog-project-deployment/requirements.txt" \
  -r "$HOME/.copilot/skills/delivery-manifest-generation/requirements.txt" \
  -r "$HOME/.copilot/skills/test-catalog-generation/requirements.txt"
```

For execution tools that start a fresh shell for each command, use
`"$HOME/.local/share/gh-project-assistant/venv/bin/python"` directly instead of
relying on a prior activation.

Install `gh` separately and authenticate with access to the selected repositories
and Projects. Classic tokens need `repo` and `project` scopes for private-repository
and Project writes; `read:project` alone cannot update a Project. Fine-grained or
other credentials need equivalent resource access. Do not copy tokens or auth
configuration into this repository.

XLSX reading is covered by `openpyxl`. Other spreadsheet/document formats may
require an appropriate reader; unsupported files must be reported, not silently skipped.

Reload skills with `/skills reload`, then check `/skills list`. Restart Copilot
to discover the `gh-project-assistant` agent.

## Prepare a workspace

From the project workspace, not dotfiles:

```bash
mkdir -p projects/example/input projects/example/output
```

Place requirements and test documents in `input/`. Ask:

```text
Use GH Project Assistant to generate a delivery manifest for example from every
file in projects/example/input/. Draft the backlog and report validation findings.
Do not make remote changes.
```

Generated manifests, drafts, reports, and transfer checkpoints go in `output/`.
Add `projects/*/input/` and `projects/*/output/` to the workspace's Git exclusions
if those artifacts should stay local. Dotfiles itself remains an allowlisted
configuration repository and does not track project inputs/outputs.

## Validate and preview deployment

Run from the same workspace with the isolated environment activated:

```bash
python "$HOME/.copilot/skills/delivery-manifest-generation/tools/validate_delivery.py" \
  projects/example/output/delivery.yaml

python "$HOME/.copilot/skills/backlog-project-deployment/tools/deploy_backlog_complete.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml \
  --dry-run
```

Replace `OWNER`, `REPO`, and the Project number with the intended existing target.
Schema/hierarchy validation is a separate required step; the deployment preview
checks access and inventories the selected manifest but does not replace full
schema or post-deployment verification.

Review the preview and obtain confirmation before rerunning without `--dry-run`.
Features are issues, Stories are child issues, and Epics map to Project field
options. No new Project is created. Deployment reuses matching issues, but is not
a general-purpose synchronization of every existing issue body or Project field.
Use `--ignore-closed-issues` when closed issues must remain historical.

## Maintain existing work

Preview Epic field setup/reconciliation:

```bash
python "$HOME/.copilot/skills/backlog-project-deployment/tools/ensure_epic_field.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml --dry-run
```

Preview repairs to existing Project item Epic values:

```bash
python "$HOME/.copilot/skills/backlog-project-deployment/tools/backfill_epic_values.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml --dry-run
```

Verify parent links before proposing repairs:

```bash
python "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" \
  --repo OWNER/REPO --links "109:232,109:233" --verify-only
```

Example issue numbers are placeholders. Review actual targets before removing a
preview flag. Transfers use the staged plan/checkpoint/pilot/verify process in
their skill. Deletion is separate and destructive: its tool defaults to preview
and requires explicit intent plus its exact target-bound confirmation.

## Migration and provenance

Imported from the sibling `gh-project-creator` repository at commit
`9ae0f9b9e964de9972df84adcba03e8c1d8ae831` on 2026-12-03, including the committed
Getting Started improvements. This is a snapshot, not an automatic upstream subscription.

- Product/agent name: **GH Project Assistant** / `gh-project-assistant`.
- The six skill names remain unchanged to preserve invocation compatibility.
- Schemas moved into their generation skills; validators resolve them beside
  their installed resources, including through the personal symlinks.
- Deployment and Epic tools require explicit `--source-yaml`; old implicit
  `backlog-assistant` paths are no longer defaults.
- The shell deployer and deprecated Python entry point delegate to the maintained
  deployer using the same flags. The old shell positional interface and legacy
  Project-creation implementation are not retained.
- Useful prompt behavior, conversion rules, and safety requirements are folded
  into the agent/skills. Issue forms are optional skill templates, not dotfiles'
  own GitHub issue configuration.
- Machine settings, MCP configuration, session-memory notes, project data, trial
  reports, and bytecode caches are excluded.
- The source snapshot has no standalone license notice. No new license grant is
  inferred; existing dotfiles upstream notices remain unchanged.

The original repository is left intact. No repository rename, deletion, or archive
is part of this integration.

## Further reading

- [Skill inventory](skills.md)
- [Tool usage and safeguards](../../.copilot/skills/backlog-project-deployment/tools/README.md)
- [Agile planning flow](agile-planning-flow.md)
- [Test catalog design](test-catalog-design.md)

## Local validation

With dependencies installed, run the focused suites from the dotfiles root:

```bash
python -B -m unittest discover \
  -s .copilot/skills/backlog-project-deployment/tools -p 'test_*.py'
python -B -m unittest discover \
  -s .copilot/skills/backlog-issue-transfer/tools -p 'test_*.py'
```

Tests use synthetic data and mocked GitHub calls; they do not write to GitHub.
