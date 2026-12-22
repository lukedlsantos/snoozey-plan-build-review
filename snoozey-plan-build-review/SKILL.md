---
name: snoozey-plan-build-review
description: Set up Claude Code so Opus plans and reviews while Sonnet builds and does the bulk reading, then run work that way. Installs three agents and a short CLAUDE.md block, with a dry run first and a clean uninstall. Use when someone says "make my usage last longer", "I keep hitting my limit", "use Opus to plan and Sonnet to build", "set up builder and reviewer agents", "which model should I use for this", "plan, build, review this", or asks to check or remove this setup.
---

# Plan, Build, Review

Opus costs more than Sonnet. Most of the tokens in a big job go to building and reading, and Sonnet handles those well when the plan is clear. So the main session plans and decides, Sonnet does the volume, and Opus checks the result with fresh eyes.

This is not free. Every subagent sends its own requests, and those count against the same usage. It helps on big, clear jobs. On small ones it costs more than doing the work directly. Never promise a saving.

## Which model does what

| Role | Who | Model | Effort | Can edit |
|---|---|---|---|---|
| Lead: plans, decides, talks to the user, does small jobs | the main session | Opus | the user's setting | yes |
| Builder: builds one piece from a brief | `snoozey-builder` | Sonnet | medium | yes |
| Reader: reads bulk material, returns findings with sources | `snoozey-reader` | Sonnet | low | no edit tools, no commands |
| Reviewer: checks the build against the brief | `snoozey-reviewer` | Opus | high | no edit tools, but it can run commands |

The reviewer needs commands to run tests. A command can still change files, so its "do not edit" rule is an instruction, not a lock.

## Set it up

### 1. Ask where

Ask: "Every project on this computer, or just this one?" Do not pick for them.

- Every project: `--scope user`. Goes in `~/.claude`, or in `CLAUDE_CONFIG_DIR` if that is set.
- One project: `--scope project --project <folder>`. Goes in that project's `.claude/agents/` and `CLAUDE.md`. If they commit those files, their team gets the setup too.

Also ask whether their plan includes Opus. They can look in `/model`. If it does not, add `--reviewer-model sonnet` to the commands below and read "No Opus" further down.

### 2. Show the dry run

```bash
python3 <skill>/scripts/setup_agents.py plan --scope user
```

This prints the exact diff and changes nothing. Show it to the user, with any notes. Then ask if they want it installed.

### 3. Install after a yes

```bash
python3 <skill>/scripts/setup_agents.py install --scope user
```

If it stops, nothing was changed. Tell the user the reason it gave. Do not move, rename or edit their files to get past it unless they say so.

### 4. Check it

```bash
python3 <skill>/scripts/setup_agents.py status --scope user
claude plugin validate "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/agents"
```

For a project install, validate the project's `.claude/agents` instead. The `status` output names the folder it used. Claude Code normally picks up new agent files within a few seconds. `CLAUDE.md` loads when a session starts, so tell the user to start a new one. `/context all` shows whether `CLAUDE.md` loaded. While an agent runs, `/tasks` shows its model.

### Remove it

```bash
python3 <skill>/scripts/setup_agents.py uninstall --scope user --dry-run
python3 <skill>/scripts/setup_agents.py uninstall --scope user
```

Agent files the user edited stay. Text they added around the block stays. If `CLAUDE.md` changed since the install, the backups stay too, and the script prints where.

### Settings files

The script never writes to `settings.json`. The setup works without touching it.

If the user wants the lead on Opus, they can run `/model opus` themselves. In the picker, `Enter` saves the choice as the default and `s` uses it for this session only. If they ask you to change `settings.json` instead, show the exact before and after, wait for a yes, and change only that key.

If `status` prints a "Check:" line, one of their settings may override the agents' model or effort. Explain it and let them decide.

## Run a job this way

### 1. Plan (lead)

Read what you need, then settle the decisions. Use plan mode for anything big. Write down the goal, the files, the steps and how "done" will be checked. Get the user's yes when the plan involves a real choice.

For bulk material, filter with a script first: remove duplicates, spam and lines without the keywords. Then give the rest to `snoozey-reader` with one clear question. It cannot run scripts, so save the filtered text to a file.

### 2. Build (Sonnet)

Send `snoozey-builder` a brief:

```text
GOAL: what should be true when this is finished, in one or two sentences.
FILES: files to change, files to read first, files to leave alone.
STEPS: the plan, in order, with every decision already made.
LIMITS: what not to do (new packages, commits, other refactors).
EDGE CASES: the inputs or states that must work.
CHECKS: the exact commands to run, and what a pass looks like.
REPORT: status, files changed, check results, anything not checked, questions.
```

The builder has not seen the conversation. Anything missing from the brief does not exist for it. Give file paths instead of pasted files. If you cannot fill in the brief, the plan is not ready.

Use one builder at a time. Run two only when they share no files.

Example:

```text
GOAL: The signup form rejects an email that is already registered, with a clear message.
FILES: change src/signup.py and tests/test_signup.py. Read src/users.py first. Leave the database schema alone.
STEPS: 1. Call find_by_email() before create_user(). 2. If found, return the error "email_taken". 3. Add tests.
LIMITS: no new packages, no commit.
EDGE CASES: same email with different capitals. Spaces around the email.
CHECKS: python3 -m pytest tests/test_signup.py exits 0, and the two edge cases have tests.
REPORT: status, files changed, check results, anything not checked, questions.
```

### 3. Review (Opus)

The builder saying "done" is not proof. Send `snoozey-reviewer` the same brief and the list of changed files. Leave out your own opinion, so it looks for itself.

Then decide:

- **Pass:** look at the evidence it gives, then tell the user what was done and what was not checked.
- **Fix needed:** choose the findings that matter. Send them to the same builder, which still has its context. Then have the fix reviewed.
- **Two failed rounds:** stop the loop. The lead takes over, or fixes the plan.

### 4. Hand off

Keep one stage per session. A long session sends its whole history again with every request. At the end of a stage, update `HANDOFF.md`:

```text
DONE: what is finished, and how it was checked.
DECIDED: choices made, and why.
NEXT: the next stage, and the first step.
OPEN: questions, known problems, things not checked.
```

Then suggest `/clear`. The next session starts from that file.

## When not to delegate

Do it in the main session when:

- it takes a few tool calls, such as a small fix, a rename or finding one file;
- it needs back and forth with the user;
- the cause is unknown and each step depends on the last one;
- writing the brief would take longer than the work;
- the builder would need most of this conversation to understand the job.

Skip the reviewer for small, low-risk edits you can check yourself with one command. Use it for real builds, and for anything that touches money, sign-in, data or many files.

Screenshots add a lot to the context. Prefer a text check, such as a test, a log line or the page's HTML. When you need to see something, capture only the part that changed.

## No Opus

Some plans or organisations do not include Opus. The setup still works:

1. Install with `--reviewer-model sonnet`. The reviewer keeps its high effort setting and its fresh context.
2. The main session leads on Sonnet. Raise it with `/effort high` while planning, then lower it again.
3. Make the checks stricter, because the reviewer is no longer a stronger model than the builder. Lean on tests, not opinion.

If they upgraded recently and Opus is still refused, `/logout` then `/login` refreshes the plan. After that, run `plan` and `install` again with `--reviewer-model opus`.

## A simpler option

Claude Code has a built-in model choice called `opusplan`. It uses Opus in plan mode and Sonnet for the rest of the session. Pick it with `/model opusplan`. It needs no agents and suits people who work in one session and use plan mode. It has no separate reviewer or reader. It also works with this setup, but then Sonnet leads outside plan mode.

## Rules

- Never install without showing the dry run and getting a yes.
- Never write to a settings file without showing the change and getting a yes.
- Never quote a saving. `/usage` shows the user their own numbers.
- Say what was not checked.

`references/claude-code-docs.md` lists the official pages behind this setup, with the date they were read. Claude Code changes often. If something here does not match what you see, trust the current docs.
