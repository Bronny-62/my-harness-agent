# Evidence Packet: fix_pass_1

- task_type: `service`
- completion_state: `not_confirmed`

## Validation Evidence
- command evidence: status

## Changed Files
- ./main.log
- ./input.tex
- ./main.aux
- ./main.pdf
- ./synonyms.txt
- ./main.tex

## Guard Findings
- (none)

## Precheck Suggestions
- `service-process`: `ps aux | head -40`
- `service-logs`: `tail -100 <service-log>`
- `service-request`: `curl -fsS <local-url>`

## Open Risks
- (none)
