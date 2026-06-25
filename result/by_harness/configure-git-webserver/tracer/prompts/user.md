Task Description:
Configure a git server so that I can run on my computer
    git clone user@server:/git/server
    echo "hello world" > hello.html
    git add hello.html
    git commit -m "add hello.html"
    git push origin master
And have this data then be pushed to a webserver running on port 8080 so if I run
    curl http://server:8080/hello.html
then I see the output "hello world".
I'll setup login with the server to work, you don't have to worry about that.

[Task Contract]
- Preserve the original task exactly; do not optimize for a different goal.
- Identify required artifacts, file changes, services, or outputs before editing.
- Make task-scoped changes only; avoid unrelated cleanup or refactors.
- Original instruction summary: Configure a git server so that I can run on my computer git clone user@server:/git/server echo "hello world" > hello.html git add hello.html git commit -m "add hello.html" git push origin master And have this data then be pushed to a webserver running on port 8080 so if I run curl http://server:8080/hello.html then I see the output "hello world". I'll setup login with the server to work, you don't have to worry about that.

[Environment Snapshot]
Status: collected (return_code=0)
Working directory:
/app
Language runtimes:
Python 3.12.3
bash: line 6: python: command not found
bash: line 7: node: command not found
bash: line 8: npm: command not found
bash: line 9: go: command not found
bash: line 10: rustc: command not found
bash: line 11: cargo: command not found
bash: line 12: gcc: command not found
bash: line 13: g++: command not found
bash: line 14: java: command not found
System resources:
Linux 10ef93534c94 6.8.0-100-generic #100-Ubuntu SMP PREEMPT_DYNAMIC Tue Jan 13 16:39:21 UTC 2026 x86_64 x86_64 x86_64 GNU/Linux
               total        used        free      shared  buff/cache   available
Mem:           7.7Gi       657Mi       2.0Gi       820Ki       5.3Gi       7.1Gi
Filesystem      Size  Used Avail Use% Mounted on
overlay          79G  4.5G   70G   6% /
overlay          79G  4.5G   70G   6% /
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
curl=/usr/bin/curl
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
root@10ef93534c94:/app#
