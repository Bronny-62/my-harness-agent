[Review Issues To Fix]
- id: unintended-changed-files
  severity: medium
  evidence: changed_files list includes './main.tex', './synonyms.txt', and './core' which the task explicitly forbids editing (only input.tex may be modified). The completion subtrace claims 'main.tex and synonyms.txt were not edited', but they appear in changed_files.
  root_cause: Possibly pdflatex or filesystem tracking touched these files, or the diff detection is overly broad. The './core' file is unexplained.
  allowed_scope: minimal workspace changes required by the issue
  required_fix: Verify that main.tex and synonyms.txt are byte-identical to their original versions. If any changes were made, revert them. Investigate the './core' file and remove if it is an unintended artifact.
  verification: Run diff against original versions of main.tex and synonyms.txt, or use git status/diff if available. Confirm no content changes exist in these files.
- id: post-review-forbidden-file-write-scan
  severity: medium
  evidence: Post-review check found write-like commands touching forbidden files: main.tex, synonyms.txt.
  root_cause: post-review deterministic verification failed
  allowed_scope: Only files implicated by the failed post-review check.
  required_fix: Inspect the flagged write command and restore the forbidden file if it was modified.
  verification: Repeat the forbidden-file write scan and show no violating write commands remain.

Instructions:
- First confirm the current target state with a narrow command.
- Make only the minimal repair required by the listed issue ids.
- Run the specified validation or the closest narrow equivalent.
- Do not pursue unrelated improvements or task-specific shortcuts.
- Mark complete only after the verification evidence supports delivery.
