# Evidence Packet: overfull-hbox

- task_type: `code`
- completion_state: `closed_loop`

## Validation Evidence
- command evidence: status
- observation evidence: success

## Changed Files
- ./main.log
- ./core
- ./input.tex
- ./main.aux
- ./main.pdf
- ./synonyms.txt
- ./main.tex

## Guard Findings
- `secret-access-signal` (high): 3 || NR==19 {print NR \":\" $0}' input.tex\n", "duration": 0.1}
{"keystrokes": "grep -n -E '^(curious|excursions|privileged|glimpses|creative|cooked|breakfast|muttered|Finnish|lonely|guide|pathfinder|wisdom|natures|unsought|riotous|responsiveness|temperament|veteran|bores|abnormal|mind|quick|quality|normal|politician|secret|griefs|wild|unknown|confidences|sleep|preoccupation|hostile|levity|sign|intimat

## Precheck Suggestions
- `code-state-check`: `<narrow compile/import/test command>`
- `missing-validation`: `<run task-relevant validation>`

## Open Risks
- guard:secret-access-signal:high
