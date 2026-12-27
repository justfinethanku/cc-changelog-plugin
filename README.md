# Git Changelog Plugin

Create structured, searchable changelog entries while committing code with
Claude Code. The skill records what changed, why decisions were made, problems
encountered, testing notes, and next steps in individual Markdown files. A
regenerated index groups entries by month and keyword.

The workflow runs when Claude invokes the skill. It does not intercept every
`git commit`: there is no Git hook or background process. You can request a
changelog in conversation or invoke the installed plugin skill explicitly.

## Prerequisites

- A local Claude Code installation. Setup commands below were checked with
  **Claude Code 2.1.318 on Linux** on November 6, 2026. See the official
  [Claude Code setup guide](https://code.claude.com/docs/en/setup) to install it.
- Git and Bash available to Claude Code, and a Git repository containing work
  you intend to commit. Configure your Git author identity before committing.
- Network access to GitHub for marketplace installation and updates.
- A working Claude Code sign-in or provider configuration for actual skill use.
  Installing and inspecting the plugin does not make a model request.

Python 3.8+ on Linux or macOS is required for changelog generation, amendment
and index publication; the helper uses the standard library, including
`fcntl.flock`. Windows is not supported. Committing uses Bash and Git alone,
with stock commands available before Git 2.36. No `npm install`, virtual
environment or separate API key is needed. The tests also require Python 3.

## Installation

### Install from the marketplace

Run these commands in your terminal. The default user scope makes the plugin
available to you across projects on this machine.

<!-- install-marketplace -->
```bash
claude plugin marketplace add https://github.com/justfinethanku/cc-changelog-plugin
claude plugin install changelog@changelog-plugin-marketplace --scope user
```

Verify the installed version, enabled state, and skill inventory:

<!-- verify-marketplace -->
```bash
claude plugin list --json
claude plugin details changelog@changelog-plugin-marketplace
```

The list should include `changelog@changelog-plugin-marketplace` with
`enabled: true`. Details should show Git Changelog and one skill named `commit`.
Restart an existing Claude Code session after installation, then work from the
Git repository you want to document.

In an interactive Claude Code terminal session, the equivalent commands are
`/plugin marketplace add https://github.com/justfinethanku/cc-changelog-plugin`
and `/plugin install changelog@changelog-plugin-marketplace`. The install command
opens the plugin details panel; choose an installation scope and complete the
installation there.

### Copy the skill manually

Use this alternative when you want a personal or project skill instead of a
marketplace plugin. It does not register a plugin or receive plugin updates.
Choose one installation method to avoid loading duplicate copies. Review any
existing `commit` skill before copying: the copy overwrites same-named files.

First clone the source into a working directory:

<!-- clone-manual -->
```bash
git clone https://github.com/justfinethanku/cc-changelog-plugin
```

For a personal skill, run from the directory containing that clone:

<!-- install-personal -->
```bash
mkdir -p ~/.claude/skills
cp -R cc-changelog-plugin/skills/commit ~/.claude/skills/
test -f ~/.claude/skills/commit/SKILL.md
```

For a project skill, run from the root of your **target Git repository**:

<!-- install-project -->
```bash
mkdir -p .claude/skills
cp -R /PATH/TO/cc-changelog-plugin/skills/commit .claude/skills/
test -f .claude/skills/commit/SKILL.md
```

Replace `/PATH/TO/cc-changelog-plugin` with the absolute path to the source clone.
Commit `.claude/skills/commit/` if you want collaborators to receive this skill.
The `test -f` commands exit successfully without output when the layout is correct.
Start a new local Claude Code session and use `/skills` to inspect the copied
skill. Copied skills do not appear in `claude plugin list`.

See [installation methods and Claude surfaces](CLAUDE_SKILLS_EXPLAINED.md) for
how a plugin differs from copied skills and API or cloud environments.

## Try the workflow

From a Git repository with a change you intend to commit, start Claude Code:

```bash
claude
```

For a marketplace installation, enter:

```text
/changelog:commit
```

You can also ask in conversation, for example:

```text
Create a git commit with a changelog for these changes.
Commit with message: Add user authentication.
```

Claude can select the skill from its description; the explicit command avoids
relying on automatic selection. Review the proposed scope, entry, and diff.
The workflow asks for context, writes an entry and index, commits the selected
files, and offers to push. Unrelated staged files stay staged. Selected files
are committed in full; separate unrelated hunks in those files first.

After the workflow, inspect the result with:

```bash
git show --stat --oneline HEAD
git status --short
```

Check that the commit contains the intended code and changelog files and that
the reported SHA matches. A push is a separate step requiring a configured
remote and access to it. Review the destination and outgoing history, then push
the saved full SHA to the saved destination branch. A delayed push or retry
keeps that snapshot even if the local branch moves. A rejected push retains the
local commit; retrying it does not require another changelog entry or commit.
See [scoped push and recovery](skills/commit/SKILL.md#scoped-push-and-recovery).
The conversational flow is model-driven; installation
and deterministic Git tests do not guarantee every model's adherence.

For a trivial change, ask `Commit without changelog: Fix typo in README`.
To continue the same session entry, ask `Amend the last changelog entry with
these changes`. This edits the entry; it does not by itself request a Git
`commit --amend` or a history rewrite.

## Generated files and search

On first use, the workflow creates a keyword vocabulary, an index, and an entry:

```text
changelog/
├── .changelog-keywords.txt
├── README.md
└── YYYY-MM-DD-HHMM-descriptive-slug.md
```

Entries include **What Changed**, **Why**, **Issues Encountered**,
**Dependencies**, **Testing Notes**, and **Next Steps**. The index contains
monthly groups, summaries, and a keyword index. Search it with your editor's
find command for tags such as `[DATABASE]`, `[BUG_FIX]`, or `[DOCUMENTATION]`.
The skill suggests tags from changed paths and can add project-specific tags.

The helper publishes each completed entry with a hard link, so the changelog
filesystem must support hard links. Identical minute/slug inputs receive numeric
suffixes. A persistent lock at `$(git rev-parse --git-common-dir)/changelog.lock`
serializes entry and index publication across linked worktrees.

Before drafting an amendment or rebuilding the README, save a `snapshot` of
the changelog. Both `amend` and `rebuild` require that file as `--base`.
If the selected entry or README changed, the helper reports a conflict and
leaves both files intact. Rebuilding checks every entry and requires each
basename in the model-written draft. After an amendment, take a new snapshot
before drafting the index. See [locked generation](skills/commit/SKILL.md#locked-generation)
for the commands and conflict recovery.

Commits use a private reviewed index snapshot,
so later working-tree edits and unrelated staging survive. After merging entries,
take a snapshot and rebuild the index from all retained entries.

## Update or disable the plugin

Refresh the marketplace catalog and then update the installed user-scope plugin:

<!-- update-marketplace -->
```bash
claude plugin marketplace update changelog-plugin-marketplace
claude plugin update changelog@changelog-plugin-marketplace --scope user
```

Restart Claude Code and repeat the verification commands to check the enabled
state, version, and skill inventory. Updating the marketplace alone refreshes
its catalog; it is not the same as updating the installed plugin.

Temporarily disable and later re-enable a user-scope installation with:

<!-- toggle-marketplace -->
```bash
claude plugin disable changelog@changelog-plugin-marketplace --scope user
claude plugin enable changelog@changelog-plugin-marketplace --scope user
```

To uninstall it, use:

<!-- uninstall-marketplace -->
```bash
claude plugin uninstall changelog@changelog-plugin-marketplace --scope user
```

Restart the session after changes. These commands manage the plugin; they do
not remove committed project changelog files. For a manual copy, pull the source
clone and repeat the appropriate copy command to update it. Remove that copied
skill directory when you no longer want it loaded, preserving any local edits.

## Troubleshooting

- **Marketplace or plugin not found:** add the marketplace, refresh its catalog,
  and use the full `changelog@changelog-plugin-marketplace` identifier.
- **Copy reports a missing directory, or the skill is absent:** create the
  parent with `mkdir -p`, and check for `skills/commit/SKILL.md` at the chosen
  personal or project location. A file at `skills/SKILL.md` is one level too high.
- **Plugin is installed but the skill is unavailable:** inspect `plugin list`
  and `plugin details`, enable it in the intended scope, and start a new session.
  Use `/skills` to inspect available skills and `/changelog:commit` for the
  plugin's explicit command. Check for a duplicate personal or project copy.
- **No changes:** inspect `git status` in the target repository. The skill
  exits without creating a commit when there is no work.
- **Entry generation stops unexpectedly:** check the requested name and its
  numeric variants for the completed entry before retrying. An interruption
  before publication leaves the name available for the same draft. See
  [locked generation](skills/commit/SKILL.md#locked-generation).
- **Git rejects a commit:** retain the generated entry, fix the reported cause,
  then stage/check and review the same scope again. Staging can remain after a
  failed check. Follow [operation state and local recovery](skills/commit/SKILL.md#operation-state-and-local-recovery).
- **The session stops during a commit:** inspect history before restarting the
  workflow. Git might already have created the commit. Identify it from the
  recorded starting state and entry contents, save its full SHA, then continue
  from push review or finish locally. Recreating an entry can duplicate the
  operation. The skill relies on the session retaining its progress; it has no
  automatic transaction journal.
- **Push is rejected because the remote branch advanced:** retain the saved
  commit and entry. Follow [divergent push recovery](docs/recover-divergent-push.md)
  to reconcile both histories and rebuild a conflicting index in a separate
  worktree while preserving the original staged work.

See [Claude Code plugin management](https://code.claude.com/docs/en/discover-plugins)
for other installation scopes and current commands.

## Plugin structure

The marketplace installs this repository root (`"source": "./"`). The root
`.claude-plugin/plugin.json` owns the plugin metadata and release version;
`skills/commit/SKILL.md` contains the skill. Keep the marketplace entry pointed
at the root so marketplace installation and direct plugin loading use the same
manifest. The marketplace entry only supplies the name, source and listing
summary. In Claude Code 2.1.318, the installed skill is listed as `commit`
(the directory name), and the plugin is displayed as Git Changelog. Conversational
activation still uses the description in `SKILL.md`.

The skill runs through Claude Code's tools: it reads Git changes and changelog
metadata, writes private entry and index drafts, publishes them through the locked
helper, then stages and commits the reviewed files. Index generation searches
titles, summaries and keywords in batches; entries with unusual layouts get
targeted reads. It still rebuilds the complete
index after edits or merges. There is no background hook or bundled generation
service.

## Contributing

Issues and PRs welcome at: https://github.com/justfinethanku/cc-changelog-plugin

Run the regression tests from the repository root with Git, Bash and Python 3:

```bash
python3 -m unittest discover -s tests -v
```

The regression tests execute the marked shell blocks from the installed skill
source in disposable repositories. They cover private-index review/commit,
rejection and retry, post-review edits and staging, exclusive entry allocation,
shared worktree locks, and refusal to publish stale model-written indexes.
Push tests run the documented block under each available system Bash
(`/bin/bash`), zsh (`/bin/zsh`), Homebrew Bash (`/opt/homebrew/bin/bash` or
`/usr/local/bin/bash`), and a distinct Bash on `PATH`. Duplicate paths are tested
once. Each invalid input gets a fresh local bare remote, both as a standalone
block and inside a caller's `if` condition. Run just this shell matrix with:

```bash
python3 -m unittest discover -s tests -p test_push_workflow.py -v
```

The PR description records the fail-on-main evidence; no baseline adapter ships
with the tests.

With the Claude Code CLI installed, the suite also validates the package and
installs it from a local marketplace in a temporary configuration directory. It
checks the loaded skill inventory without making model requests or changing your
installed plugins. Without the CLI, that integration test is skipped. Validate
the manifests directly from the repository root with:

```bash
claude plugin validate .
```

See the [Claude Code plugin manifest reference](https://code.claude.com/docs/en/plugins-reference)
for the standard layout and metadata fields.

## License

MIT License - See [LICENSE](LICENSE) for details.

## Author

Jonathan Edwards
