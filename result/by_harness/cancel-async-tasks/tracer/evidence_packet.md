# Evidence Packet: cancel-async-tasks

- task_type: `service`
- completion_state: `completed_without_validation`

## Validation Evidence
- (none)

## Changed Files
- ./run.py

## Guard Findings
- (none)

## Precheck Suggestions
- `service-process`: `ps aux | head -40`
- `service-logs`: `tail -100 <service-log>`
- `service-request`: `curl -fsS <local-url>`

## Open Risks
- missing validation evidence
