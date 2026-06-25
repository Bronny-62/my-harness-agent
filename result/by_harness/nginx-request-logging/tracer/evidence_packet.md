# Evidence Packet: nginx-request-logging

- task_type: `service`
- completion_state: `validated_no_changed_files_detected`

## Validation Evidence
- command evidence: test
- command evidence: check
- command evidence: status
- command evidence: curl
- observation evidence: success

## Changed Files
- (none detected)

## Guard Findings
- (none)

## Precheck Suggestions
- `service-process`: `ps aux | head -40`
- `service-logs`: `tail -100 <service-log>`
- `service-request`: `curl -fsS <local-url>`

## Open Risks
- (none)
