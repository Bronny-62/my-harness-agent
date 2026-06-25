Task Description:
Create a Python function called `async run_tasks(tasks: list[Callable[[], Awaitable[None]]], max_concurrent: int) -> None` where each task is an async job to be run and `max_concurrent` is the max number of tasks that can be run concurrently. Put the function in a file called `/app/run.py` so that it can be imported using `from run import run_tasks`.

Just use the system python to implement. Feel free to install packages if you need to. Sometimes I cancel runs via keyboard interrupt but I want the tasks' cleanup code to still run.

[Task Contract]
- Preserve the original task exactly; do not optimize for a different goal.
- Identify required artifacts, file changes, services, or outputs before editing.
- Make task-scoped changes only; avoid unrelated cleanup or refactors.
- Original instruction summary: Create a Python function called `async run_tasks(tasks: list[Callable[[], Awaitable[None]]], max_concurrent: int) -> None` where each task is an async job to be run and `max_concurrent` is the max number of tasks that can be run concurrently. Put the function in a file called `/app/run.py` so that it can be imported using `from run import run_tasks`. Just use the system python to implement. Feel free to install packages if you need to. Sometimes I cancel runs via keyboard interrupt but I want the tasks' cleanup code to still run.

[Environment Snapshot]
Status: collected (return_code=0)
Working directory:
/app
Language runtimes:
Python 3.13.7
Python 3.13.7
bash: line 7: node: command not found
bash: line 8: npm: command not found
bash: line 9: go: command not found
bash: line 10: rustc: command not found
bash: line 11: cargo: command not found
bash: line 12: gcc: command not found
bash: line 13: g++: command not found
bash: line 14: java: command not found
System resources:
Linux d4ffc3b8ce61 6.8.0-100-generic #100-Ubuntu SMP PREEMPT_DYNAMIC Tue Jan 13 16:39:21 UTC 2026 x86_64 GNU/Linux
bash: line 17: free: command not found
Filesystem      Size  Used Avail Use% Mounted on
overlay          79G  5.1G   70G   7% /
overlay          79G  5.1G   70G   7% /
Key tool availability:
harness-lsp=(missing)
rg=(missing)
git=(missing)
make=(missing)
cmake=(missing)
pytest=(missing)
pyright=(missing)
tsc=(missing)
jq=(missing)
sqlite3=(missing)
curl=(missing)
wget=(missing)
nc=(missing)
ss=(missing)
lsof=(missing)
tmux=/usr/bin/tmux
docker=(missing)

[Project Snapshot]
Status: collected (return_code=1)
Initial working directory:
/app
Project root:
/app
Build/test marker files:
(not available)
Initial workflow hints:
(not available)

[Code Intelligence Hints]
Status: collected (return_code=0)
Project root: /app
Detected stacks: unknown
Search workflow:
- `rg` is unavailable; fall back to `grep -R` and `find` with narrow paths.
LSP tool guidance:
- `harness-lsp` is available for complex code navigation when needed (status: ok).
Validation workflow:
- No standard project markers found; derive validation from task files and verifier clues.
- Gather task-matched artifact/state evidence plus the narrowest useful validation.

[Completion Policy]
Task type hint: service
Before declaring the task complete:
- Decide the acceptance evidence before editing: required artifact, state, service behavior, or repository change.
- Confirm the service starts or reloads without errors.
- Check the expected port/socket/process/log entry when applicable.
- Use a local request or health check that matches the task requirement.
- Confirm both artifact/state evidence and task-matched validation evidence.
Recovery policy:
- If a command fails, inspect stderr/logs and change strategy instead of repeating it.
- If the same command or error appears twice, summarize the stuck state and try a narrower diagnostic.
- Combine quick diagnostic commands with clear markers and enough wait time to avoid shell queueing ambiguity.
- Prefer non-interactive commands: disable pagers/editors with `PAGER=cat`, `GIT_PAGER=cat`, `git --no-pager`, `--no-color`, or bounded output.
- If a command opens a pager, prompt, or editor, exit it immediately and rerun a non-interactive equivalent.
- If output is huge, switch to targeted `rg`, `head`, `tail`, `wc`, or log filtering.
- If a service/background process is involved, verify process, port, and logs before completion.
- If validation is impossible, state exactly what was checked and why no stronger check is available.
Double confirmation discipline:
- First decide what evidence is required; then gather it.
- Only finish after the evidence supports the original task requirements.

Current terminal state:
Current Terminal Screen:
root@d4ffc3b8ce61:/app#
