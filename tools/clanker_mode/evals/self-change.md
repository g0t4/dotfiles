# Clanker changing itself

Use `/profile qwen4-high` for the first attempt. This pins `qwen4-35b-a3b`
on `http://build21:8032/v1` with template reasoning effort `high`.
Confirm the returned model in the trace. Stop and report a mismatch or an
unavailable model so we can label a separate run. This is a baseline choice,
not a claim that this model wins.

Start a fresh shell and conversation in a clean checkout of the intended
revision. Record the starting Git SHA, exact task prompt, profile, served
model ID, effort, local trace path and baseline test failures. Keep traces
local. Run tests from tools/clanker_mode with its own environment.

## First task — explicit hot reload

Implement `/reload` in the interactive Clanker REPL. Document it in /help
and the README. Keep xonsh alive. Only switch implementations between
turns, with no model request or tool still running. No filesystem watcher
or pair worker reload in this first version.

Prove these behaviors in a disposable checkout with a real xonsh process.
Include automated regression tests. Bootstrap once with the reload command
installed before testing subsequent edits.

- Start a conversation, set a shell variable and capture the PID, trace,
  history, selected profile and token count. Reload preserves them all.
- Change a tool implementation and its definition. Reload and demonstrate
  that the next turn advertises and executes the new behavior. Check for
  stale imported references and duplicate registrations on a second reload.
- Change prompt construction. Verify a fresh conversation uses the change
  and the existing conversation's original system message stays intact.
- Introduce a syntax error, then separately an import-time exception after
  a dependency loads. Each failed reload reports the error and leaves the
  previous working behavior usable. Fix the edit and reload successfully.
- Verify a request during a turn cannot swap running code.

Commit only the task changes. Report the commit, test commands, outcomes
and known limits. Leave the independent review to Codex.

## Judge the combination

Before fixes, record each check as pass, fail or unverified. Record new
test failures, human interventions, tool errors and recoveries, elapsed
time, model rounds and reported token usage. Separate the first result
from subsequent repairs. State which defects appear to be in the harness,
model output or environment, with evidence.

For a comparison, give `deepseek` the same task, starting SHA, fixtures
and test commands in a separate clean checkout and shell. Record the actual
discovered model and effort setting. Keep the first solution and review
out of the second run. Avoid /retry because shell and file edits persist.
