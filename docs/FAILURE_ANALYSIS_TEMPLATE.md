# Failure Analysis Template

## Task

- Name:
- Result:
- Trace path:
- Verifier output path:

## What Happened

Summarize the agent trajectory in 5-10 lines.

## Root Cause

Choose one or more:

- task misunderstanding
- environment exploration waste
- command/test failure
- dependency/path issue
- permission issue
- timeout or long-running command
- repeated-command loop
- large-output context risk
- premature completion

## Evidence

Quote short trace snippets, command outputs, or verifier messages.

## Harness-Level Fix

Explain whether the fix belongs in:

- prompt / completion policy
- environment snapshot
- project snapshot
- CodeBrain-lite hints
- tracer / review
- future tool or middleware

## If Given More Time

List the next experiment and predicted impact.
