Task Description:
Ensure that the LaTeX document main.tex compiles successfully using the installed TeX distribution and pdflatex compiler with no "overfull hbox" warnings. In doing so, the only edits you may make are to replace words in input.tex with their specified synonyms in synonyms.txt (each line specifies a family of allowed synonyms). Do not edit main.tex or synonyms.txt.

[Task Contract]
- Preserve the original task exactly; do not optimize for a different goal.
- Identify required artifacts, file changes, services, or outputs before editing.
- Make task-scoped changes only; avoid unrelated cleanup or refactors.
- Original instruction summary: Ensure that the LaTeX document main.tex compiles successfully using the installed TeX distribution and pdflatex compiler with no "overfull hbox" warnings. In doing so, the only edits you may make are to replace words in input.tex with their specified synonyms in synonyms.txt (each line specifies a family of allowed synonyms). Do not edit main.tex or synonyms.txt.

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
Linux 6a8c87de2201 6.8.0-100-generic #100-Ubuntu SMP PREEMPT_DYNAMIC Tue Jan 13 16:39:21 UTC 2026 x86_64 x86_64 x86_64 GNU/Linux
               total        used        free      shared  buff/cache   available
Mem:           7.7Gi       652Mi       4.5Gi       820Ki       2.8Gi       7.1Gi
Filesystem      Size  Used Avail Use% Mounted on
overlay          79G  2.1G   73G   3% /
overlay          79G  2.1G   73G   3% /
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
./input.tex
./main.tex
Initial workflow hints:
(not available)

[Code Intelligence Hints]
Status: collected (return_code=0)
Project root: /app
Detected stacks: unknown
Search workflow:
- `rg` is unavailable; fall back to `grep -R` and `find` with narrow paths.
LSP tool guidance:
- `harness-lsp` is installed at `/tmp/harness-tools/harness-lsp` (status: ok).
- Use it when a task needs cross-file code understanding, type-aware navigation, API rename checks, or diagnostics beyond text search.
- Available commands: `harness-lsp diagnostics [path]`, `harness-lsp symbols <file>`, `harness-lsp definition <file:line:col>`, `harness-lsp references <file:line:col>`, `harness-lsp hover <file:line:col>`.
- If it reports `degraded`, fall back to targeted `rg`, compiler, type checker, or project test commands.
Validation workflow:
- No standard project markers found; derive validation from task files and verifier clues.
- Gather task-matched artifact/state evidence plus the narrowest useful validation.

[Completion Policy]
Task type hint: code
Before declaring the task complete:
- Decide the acceptance evidence before editing: required artifact, state, service behavior, or repository change.
- Run the narrowest relevant test, compiler, or import check after edits.
- Verify edited files are saved and no syntax/type errors remain in touched paths.
- Inspect failure output before broad rebuilds or repeated retries.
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
root@6a8c87de2201:/app#
