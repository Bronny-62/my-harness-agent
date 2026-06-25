# Evidence Packet: sqlite-db-truncate

- task_type: `data`
- completion_state: `closed_loop`

## Validation Evidence
- command evidence: check

## Changed Files
- ./trunc.db
- ./recover.json

## Guard Findings
- (none)

## Precheck Suggestions
- `artifact-exists`: `ls -lh <output-path>`
- `data-spot-check`: `head -5 <output-path>`

## Open Risks
- (none)
