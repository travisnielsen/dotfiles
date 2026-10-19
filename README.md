# Dotfiles

Portable personal skills copied from an Ubuntu installation. This repository contains skill definitions
and their supporting scripts and references, not account settings or machine state.

## Contents

| Location | Contents | Upstream |
|---|---|---|
| `.agents/skills/` | 28 Azure skills, including nested skills and supporting files | [microsoft/azure-skills](https://github.com/microsoft/azure-skills) |
| `.copilot/skills/ai-ready/` | Standalone copy of the installed ai-ready plugin skill | [johnpapa/ai-ready](https://github.com/johnpapa/ai-ready) |
| `licenses/` | Upstream MIT license notices | Microsoft and John Papa |

The snapshot was taken on 2026-10-18. Skill versions are retained in their original frontmatter where provided.
The ai-ready skill was updated to upstream version 1.4.0; any separately installed plugin is independent of this snapshot.
These files are snapshots, not automatic subscriptions to upstream updates.

No personal custom-agent definitions were present in `~/.copilot/agents/`, `~/.agents/agents/`,
or `~/.claude/agents/` at export time. Built-in Copilot agents and built-in skills are supplied by
Copilot itself and are not copied here. Project-specific agents and skills remain in their project repositories.

## Set up another Ubuntu or macOS machine

Install Git and GitHub Copilot CLI separately, and authenticate to GitHub with an account that can access
this private repository. If `~/repos/dotfiles` already exists, use that checkout instead of cloning again.
On macOS, use Terminal; the paths below are relative to your macOS home directory, usually `/Users/your-user`,
rather than Ubuntu's `/home/your-user`. The same commands work in Bash and Zsh.

```bash
mkdir -p ~/repos
git clone https://github.com/travisnielsen/dotfiles.git ~/repos/dotfiles
cd ~/repos/dotfiles
```

Link the two personal skill locations using these commands on either operating system:

```bash
for config in .agents .copilot; do
  target="$HOME/$config/skills"
  if [ -e "$target" ] || [ -L "$target" ]; then
    printf 'Skipped existing path: %s\n' "$target" >&2
  else
    mkdir -p "$HOME/$config"
    ln -s "$PWD/$config/skills" "$target"
  fi
done
```

Run the link commands from the repository root. They skip existing directories and links, including broken
links, rather than replacing them. If a destination was skipped, inspect and back it up or merge its skills
first; do not delete or overwrite it blindly. No links were installed on the original machine.
The commands avoid GNU-only `ln` options, so macOS does not need GNU coreutils.

The ai-ready copy works as a personal skill without installing its plugin. If that plugin is already
installed, use either the plugin or this standalone copy to avoid duplicate discovery.

In an interactive Copilot session, run:

```text
/skills reload
/skills list
```

Skill files alone do not install the external tools, Azure MCP integrations, credentials, or permissions
that individual skills may require. Configure those separately on each machine.
On macOS, some bundled scripts may require additional tools such as PowerShell or GNU utilities,
or may target Linux-only workflows; copying a skill does not make every supporting script cross-platform.

## Keep machines in sync

On a machine using the links above, edits to personal skills edit this checkout. Review the changes,
commit them, and push them to GitHub. On another linked machine:

```bash
git -C ~/repos/dotfiles pull --ff-only
```

Then reload skills in Copilot. Commit or otherwise preserve local edits before pulling.
The original Ubuntu installation still uses its original skill directories, so edits there do not
automatically update this snapshot.

## Exclusions and licenses

Only skills and their supporting resources were copied. This repository does not export credentials,
authentication files, session history, databases, permissions, MCP configuration, hooks, or general
Copilot settings. `.gitignore` restricts the tracked configuration locations and ignores common secret
file types; it is not a substitute for reviewing every commit for secrets.

The Azure skills retain their Microsoft MIT notice in `licenses/azure-skills-MIT.txt`;
ai-ready retains John Papa's MIT notice in `licenses/ai-ready-MIT.txt`.
Any license notices already present inside skill directories are preserved.

Created: a portable snapshot of 29 top-level skills and upstream notices. Skipped: built-in agents,
built-in skills, project-specific configuration, and machine state. Next: clone on another machine,
link the skill directories, and reload Copilot's skills.
