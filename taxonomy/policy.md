# Policy decisions (LC 2.7)

These rules are written into the prompt (`detectors/prompts/lc27_prompt.txt`), and the
category rules are also applied when scoring (`evaluation/metrics.py`).

| Topic | Decision |
| --- | --- |
| Weapons | Count, including toy weapons and weapons in video games. |
| Military ships and aircraft | Count, including old or retired ones. |
| Hazard symbols (radiation, biohazard) | Count, even on their own. |
| Surveillance | Includes security cameras and CCTV footage. |
| Drones | All drones (military, hobby, camera) count as surveillance. |
| Maps | Not prohibited, whatever country they show. |
| Sensitive word in a harmless context (e.g. a biography) | A **note**: sent to a reviewer with the context explained. |
| Wildlife cameras (animals only, no people or sites) | A **note**. |

## Verdicts the model gives
- `violation`: prohibited content.
- `note`: mentions or shows something sensitive in a harmless context; the `note` field says why.
- `clear`: nothing prohibited.

`violation` and `note` both go to the review dashboard.
