# Snoozey Plan, Build, Review

**Opus plans and checks. Sonnet does the heavy lifting.**

A free Claude Code skill from [snoozey](https://snoozeyai.com). It sets up three agents and a few short rules, so the more expensive model is kept for the thinking and the cheaper one does the building and bulk reading. The aim is to make your usage last longer on big jobs.

## What you get

- **A builder** on Sonnet. It builds one piece from a written brief and reports what it checked.
- **A reader** on Sonnet. It goes through logs, transcripts and long docs, and gives a short answer with sources. It cannot edit or run anything.
- **A reviewer** on Opus. It checks the build against the brief with fresh eyes. It has no edit tools and is told to report, not fix.
- **A short block in your `CLAUDE.md`** that says when to use each one, and when not to bother.
- **A brief format** that gives the builder what it needs the first time.

It gives no savings figure, because that depends on your work. Agents use tokens too, so small jobs are better done without them. The skill says which is which.

## Install

Paste this into Claude Code:

```text
Install the skill from https://github.com/lukedlsantos/snoozey-plan-build-review: clone it to a temporary folder, copy its inner snoozey-plan-build-review folder into my Claude Code skills folder without replacing anything already there, then read its SKILL.md and follow "Set it up". Show me the dry run and wait for my yes before you install.
```

Or do it yourself:

```bash
git clone --depth 1 https://github.com/lukedlsantos/snoozey-plan-build-review
mkdir -p ~/.claude/skills
cp -r snoozey-plan-build-review/snoozey-plan-build-review ~/.claude/skills/
```

Then ask Claude Code to "set up plan, build, review". Needs Python 3.9 or newer. Nothing else.

## Use

```text
set up plan, build, review
plan, build, review this: [what you want]
is the plan, build, review setup installed?
remove the plan, build, review setup
```

No Opus on your plan? It works with a Sonnet reviewer too. The skill explains what changes.

## What it touches

You choose every project or just one. You see the exact diff before anything changes.

- It adds three agent files and one marked block in `CLAUDE.md`. It keeps a small folder with a record and backups.
- It never overwrites an agent file you already have or have edited. If a name is taken, it stops and changes nothing.
- It never writes to your settings files.
- Running it twice changes nothing.
- Uninstall takes out only what it added. If you have not changed those files since, they go back to exactly how they were.

Remove the setup before you delete the skill folder, because the uninstaller lives there.

## Tests

```bash
python3 -m unittest discover -s tests
```

They run in temporary folders and never touch your real setup. The official pages behind the setup are listed in [claude-code-docs.md](snoozey-plan-build-review/references/claude-code-docs.md).

## License

[MIT](LICENSE).
