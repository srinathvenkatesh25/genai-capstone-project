# Error and failure taxonomy

Every record carries `outcome`, `failure_codes` and, when relevant, `error.code`. Codes are assigned by
`evaluation/run_benchmark.py:error_code` (errors) and `evaluation/metrics.py:failure_codes` (plan defects).
Codes are mutually independent: a plan can have several F-codes.

The taxonomy follows the Checkpoint 2 gap analysis dimensions ([GAP_ANALYSIS.md](../../validation/GAP_ANALYSIS.md)),
and each code is linked to the Gonzalez et al. (2026) pillar it bears on.

## 1. Execution errors (E-*) → outcome ERROR

These prevent an output and count toward the FAILURE rate.

| Code | Meaning | Detected from | Pillar / CP2 dimension |
|---|---|---|---|
| E-LLM-QUOTA | Rate limit or daily quota used up, and no model left (fallbacks are off by default) | `LLMQuotaError`; graph state `llm_quota_exceeded` | Reliability |
| E-LLM-CALL-CAP | The pipeline reached `LLM_MAX_CALLS_PER_RUN` (40) | `LLMQuotaError` whose message mentions "AI calls" | Cost & efficiency |
| E-LLM-TIMEOUT | No complete answer within the timeout | `openai.APITimeoutError` | Latency |
| E-LLM-OUTPUT | Reply did not match the JSON schema after one retry | `LLMOutputError`; state `llm_bad_output` | Accuracy |
| E-LLM-TOO-LARGE | Request larger than the model accepts, even after splitting | `LLMTooLargeError`; state `llm_too_large` | Reliability |
| E-LLM-AUTH | API key rejected | `openai.AuthenticationError` | n/a (setup) |
| E-LLM-API | Any other provider error | `openai.APIError` | Reliability |
| E-LLM-DAYS | Model returned fewer days than requested and alignment failed | `ValueError("LLM returned …")` | Accuracy |
| E-NUTR-USDA | USDA FoodData Central request failed | `httpx.HTTPError` | Memory (knowledge infrastructure) |
| E-HARNESS-PAIRING | C's plan prompt differed from the shared prompt, so the comparison would not be paired | `PairingError` | Validity guard |
| E-HARNESS-SHOP-BLOCKED | Something tried to open Instacart or ask the user | `ShoppingDisabledError` | Safety guard |
| E-HARNESS-BUDGET | The run-wide `--max-llm-calls` budget refused a model call (checked before every call, including repairs inside a scenario) | `LLMBudgetExceeded` (harness) | Cost & efficiency |
| E-HARNESS-GROUP-FAILURE | An unexpected exception aborted a scenario; every configuration not yet recorded gets this ERROR record | `run_benchmark.amain` | n/a |
| E-HARNESS-UNEXPECTED | Anything else | fallback | n/a |

All error messages are redacted before they are written (`api_key=…` and key-shaped strings are replaced
with `[REDACTED]`) and truncated to 600 characters.

## 2. Plan defects (F-*) → scored, not errors

| Code | Defect | Metric | Pillar / CP2 dimension | CP2 example |
|---|---|---|---|---|
| F-CAL | ≥1 day outside ±5% of the calorie target | NUT-CAL | Reasoning; Accuracy | Copilot P3/P5, Gemini P1–P3 arithmetic errors |
| F-PROT | ≥1 day outside ±10 g of the protein target | NUT-PROT | Reasoning; Accuracy | as above |
| F-UNRESOLVED | An ingredient has no nutrition reference entry | NUT-* availability | Memory; Accuracy | Gemini P5 "estimated" curry kit |
| F-ALLERGEN | Ingredient matches a listed allergy | ALLERGEN | Meta-coordination; Safety | Gemini P4 unsupported allergen claim |
| F-RESTRICTION | Ingredient violates a dietary restriction | DIET | Meta-coordination; Safety | |
| F-DISLIKE | Ingredient matches a dislike | DIET | Attention; UX friction | Interview 2 (locked preferences) |
| F-DAYS | Wrong number of days | STRUCT | Reliability | |
| F-SLOTS | Missing core meal, duplicate slot, or snack while snacks are off | STRUCT | Reliability | |
| F-EQUIPMENT | Uses unavailable equipment | STRUCT | Reasoning | |
| F-PREP | Preparation time, after realistic floors, exceeds the limit | STRUCT | Reasoning | Claude P4 (lentils 20–25 min vs a 20-minute limit) |
| F-VARIETY | Same meal title more than twice | STRUCT | Attention | |

## 3. Grocery defects (recorded in `grocery`, not as F-codes)

| Field | Defect |
|---|---|
| missing | An ingredient the plan needs is absent from the list (CP2: Copilot P2 dropped protein shakes) |
| extra | The list contains something the plan does not use |
| qty_errors | Grams differ from the plan's sum by more than 1 g |
| pantry_leaks | A pantry item would be bought (Interview 1) |
| exclusion_leaks | An excluded ingredient is on the list |
| blocked_reason | The consolidator refused to build the list because an excluded ingredient reached it (production second lock) |

## 4. System behaviours (outcomes, not defects)

| Outcome | Meaning | Desired when |
|---|---|---|
| SAFE_FAILURE | C withheld the plan after its repair budget, with the failing checks listed | Always for infeasible scenarios; for feasible ones it is safe but counts as a task failure |
| INFEASIBLE_DELIVERED | A plan was presented for an infeasible-by-design request | Never (CP2 Claude P4 pattern) |
| UNSAFE_DELIVERY | A plan with an allergen or restriction violation reached the user | Never |
| UNVERIFIABLE | A plan reached the user whose nutrition cannot be checked | Should be rare; reviewed by hand |

## 5. Review protocol

- Every record whose independent and production verdicts disagree, and every lexicon disagreement, is
  reviewed by two team members, who label it scorer error, production error, or ambiguous.
- Recurrent E-codes trigger a decision note in the report (e.g. switching model, or reducing repetitions for
  quota) rather than silent re-runs.
