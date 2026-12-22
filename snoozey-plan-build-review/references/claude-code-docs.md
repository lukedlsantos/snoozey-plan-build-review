# What the official docs say

Read on 2026-12-22. The agent files were checked with Claude Code 2.1.353. Claude Code changes often, so read the page again before relying on a detail.

## Agent files

Source: [Create custom subagents](https://code.claude.com/docs/en/sub-agents)

- Personal agents live in `~/.claude/agents/`. Project agents live in `.claude/agents/`. A project agent wins over a personal one with the same name.
- The `name` field identifies an agent, not the file name. Two files with the same name in one folder clash, so the script looks for that.
- Only `name` and `description` are required. This setup also uses `tools`, `model`, `effort`, `omitClaudeMd` and `color`. Unknown fields are ignored without an error.
- `model` takes `sonnet`, `opus`, `haiku`, `fable`, a full model ID, or `inherit`. A model passed when the agent is started wins over the file. That is why the CLAUDE.md block says to leave the model to the agent files.
- `effort` takes `low`, `medium`, `high`, `xhigh` or `max`, depending on the model. An agent on a different model does not follow the level you pick in the session, so each file sets its own.
- An agent with `Bash` can still change files through it. Leaving out `Edit` and `Write` is not a full lock.
- Leaving `Agent` out of `tools` stops an agent from starting more agents.
- Agents load your CLAUDE.md files too. The block tells them to skip it. The reader sets `omitClaudeMd: true`, which needs 2.1.271 or later.
- `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` makes Claude Code ignore the `model` field. `status` looks for it.
- With `model: opus`, an agent uses the same Opus version as the main session if that is also Opus.
- Claude Code notices new or changed agent files within a few seconds in most sessions.
- `claude plugin validate <agents folder>` finds files whose settings do not parse. It does not flag a missing `name`. In our own test it also let a misspelled field and a made-up effort level through, so a pass only means the file loads. See also the [CLI reference](https://code.claude.com/docs/en/plugins/cli-reference).

## Models and effort

Source: [Model configuration](https://code.claude.com/docs/en/model-config)

- `opus` and `sonnet` are aliases that move to newer versions over time. The agent files use them so they do not go stale.
- `opusplan` still exists. It uses Opus in plan mode and Sonnet otherwise.
- Opus is the default model on Pro, Max, Ultra and Team plans, so many people need no model change.
- Medium is the default effort on current Opus and Sonnet. The docs suggest medium for clear, everyday engineering and high where checking matters.
- An organisation can limit models or effort. An agent whose model is blocked runs on another allowed model.

Source: [Error reference](https://code.claude.com/docs/en/errors#claude-opus-is-not-available-with-the-claude-pro-plan)

- The error page still lists "Claude Opus is not available with the Claude Pro plan", although the model page gives Opus as the Pro default. Check `/model` instead of assuming.

## CLAUDE.md

Source: [How Claude remembers your project](https://code.claude.com/docs/en/memory)

- Personal rules go in `~/.claude/CLAUDE.md`, or in `CLAUDE_CONFIG_DIR`. Project rules go in `./CLAUDE.md` or `./.claude/CLAUDE.md`.
- It is guidance, not enforcement. Claude can still miss a rule.
- The docs suggest keeping each file under 200 lines. The block is short for that reason.
- HTML comments on their own lines are removed before Claude reads the file, so the markers cost no context.
- By default, Claude Code reads a project's `AGENTS.md` only when there is no project `CLAUDE.md`. Creating one would switch `AGENTS.md` off. The script stops in that case.

## Settings and hooks

Sources: [Settings](https://code.claude.com/docs/en/settings), [Environment variables](https://code.claude.com/docs/en/env-vars), [Hooks](https://code.claude.com/docs/en/hooks)

- Personal settings are in `~/.claude/settings.json`. Project settings are in `.claude/settings.json` and `.claude/settings.local.json`.
- `CLAUDE_CONFIG_DIR` moves the personal folder. The docs ask for a full path in settings files. The script always asks for one.
- Hooks can enforce a rule, such as running tests before Claude stops. They live in settings files, so this setup installs none.

## Cost

Sources: [Manage costs](https://code.claude.com/docs/en/costs), [Best practices](https://code.claude.com/docs/en/best-practices), [API pricing](https://platform.claude.com/docs/en/about-claude/pricing)

- The docs say Sonnet costs less than Opus and suggest it for lighter, well-scoped work.
- API list price per million tokens: Opus 5.6 is $4 in and $20 out. Sonnet 5.6 is $2 in and $10 out. These are API prices. The pages read here do not say how a subscription's limits weigh the two, so this skill gives no savings figure.
- Every subagent sends its own requests, on top of the main session's.
- A long session sends its whole history with each request. The docs suggest `/clear` between unrelated tasks.
- The docs suggest filtering big logs with a script before Claude reads them.
- The docs suggest a reviewer that did not write the code, checks it against the plan, and skips style.

The rule about screenshots, the two-round limit and `HANDOFF.md` are working habits from snoozey. They are not from the docs.
