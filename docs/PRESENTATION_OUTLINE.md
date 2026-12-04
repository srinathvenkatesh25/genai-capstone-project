# Checkpoint 4 presentation: 8 slides, ≤ 8 minutes

Timing budget: ≈ 55 s per slide (7 min 20 s total) with 40 s of slack. All numbers come from
`docs/FINAL_REPORT.md`; figures from `docs/figures/`. Speaker assignment: **[TODO: team]**.

---

### Slide 1: Title and question (0:00–0:40)
**On slide:** "Does deterministic optimisation and validation make LLM meal planning reliable?" Team names ·
Track B · one line: *ablation of our MealCart pipeline, 360 paired observations*.
**Speaker notes:** In Checkpoint 2, chat assistants made plausible meal plans but got the arithmetic and the
constraints wrong. In Checkpoint 3 we built MealCart, where the LLM proposes and software checks. Today we test
whether that split actually works, layer by layer.

### Slide 2: System and ablation design (0:40–1:40)
**On slide:** Figure 7 (pipeline + evaluation workflow). The four configurations: A raw LLM · B + optimiser ·
C + validation and repair · A_self "LLM does the arithmetic".
**Speaker notes:** One planner call per scenario feeds A, B and C, so differences come only from the layers.
We verified that C starts from exactly B's plan in 90 of 90 runs. A_self is the fair "LLM alone" control: the
same prompt, but the model is told to hit the targets itself. Shopping is never executed.

### Slide 3: Benchmark and method (1:40–2:35)
**On slide:** 30 synthetic scenarios: 24 feasible, 3 conflicting, 3 infeasible by design. 6 categories. 3
repetitions. `gemini-3.5-flash-lite`, free tier, no fallbacks. Independent scorer. Scenario-level statistics.
**Speaker notes:** The impossible ones are infeasible by design: at 4 kcal/g, protein alone exceeds the calorie
budget (a design argument, not a proof; report §5.3). Scoring is independent: our own arithmetic on a frozen USDA snapshot, and our own allergen list. We
chose flash-lite because the default model allows only 20 requests a day; the trade-off is on slide 7.

### Slide 4: Headline result: task success (2:35–3:35)
**On slide:** Figure 1. Primary (intention-to-treat): A 0/81 · B 12/81 (14.8%) · **C 71/81 (87.7%, 95% CI
78.7–93.2%)** · A_self 0/81. Impossible requests withheld: C 9/9, all others 0/9.
**Speaker notes:** No raw or self-computed plan satisfied every constraint. The optimiser alone reached 15%. The
full pipeline reached 88%, and it refused every impossible request instead of pretending to solve it. That
refusal is the behaviour Checkpoint 2 said was missing.

### Slide 5: What each layer fixes (3:35–4:35)
**On slide:** Figure 3 (effects with CIs) + Figure 5 (violations before and after repair).
- Optimiser: |calorie deviation| −10.8 points.
- Repair: +74.1 points of success.
- Variety errors 52 → 2; preparation-time errors 38 → 5.

**Speaker notes:** The optimiser solved the arithmetic: calorie misses fell from 71 to 11 runs. But most plans
also repeated meals or needed more cooking time than allowed, which no amount of portion scaling can fix.
Targeted repair hints fixed those: 87% of runs that needed repair were rescued.

### Slide 6: The surprising control and safety (4:35–5:30)
**On slide:** Figure 2. A_self 29.8% calorie deviation vs A 12.6%. Three unsafe plans (milk with a dairy allergy;
ghee in a vegan plan), all from configurations without validation; **C delivered none**. Checker agreement 359/360.
**Speaker notes:** Telling the model to "do the maths carefully" made things worse: it chose bigger portions of
dense dry foods. So "the LLM never does arithmetic" is now an evidence-based rule. Our independent checker
agreed with the production validator on 359 of 360 records. The second reviewer confirmed the disagreement's
code path but qualified its interpretation: ingredient-state ambiguity and a heuristic cooking-time floor
do not establish the recipe's actual duration (report Appendix B).

### Slide 7: Limitations, honestly (5:30–6:35)
**On slide:**
- **Missed the 95% target:** 87.7% (88.8% excluding one error).
- One provider "overloaded" error, kept and not re-run.
- Allergen gap (parmesan, mozzarella, soy sauce, hummus) never triggered, so it is unmeasured.
- Lightweight model; synthetic scenarios.
- Cost: C ≈ 2× latency (12.6 s) and tokens.

**Speaker notes:** The remaining failures are concentrated: preparation-time limits the model could not satisfy,
and one boundary scenario with 64% of calories from protein. We report the error as an error. The results
describe what the software layers add for this model, not for every model.

### Slide 8: Takeaways and next steps (6:35–7:20)
**On slide:** LLM proposes · software verifies · human approves, now measured. Next: time-aware repair hints,
escalating boundary requests to the user, a stronger allergen lexicon, replication with the production model, a
user study. Links: report, repo, reproduce command.
**Checkpoint 3 feedback, concise on-slide addition:** Household planning; conversational edits with
revalidation; explore an authorized browser extension. All remain future work.
**Speaker notes:** Neither generation nor optimisation alone was reliable; validation with repair made failures
visible and most plans correct, for about 6 seconds more. Everything is reproducible from the saved results with
one command, and every number in the report is machine-checked against the data.
**Feedback speaking cue (report §10):** Separate accounts do not yet support family plans; those need
per-person targets and shared portions. Meal swaps are supported, but chat refinement remains future work
and must rerun checks and approval. Kroger's API currently reduces browser setup; an extension would still
need an authorized retailer integration. These features were outside the ablation. Keep this within the
existing slide and speaking time. The supplied working PPTX's slide 8 and notes were checked for alignment;
Sneha owns the final deck, including the qualified-review wording update for slide 5's notes.

---
**Demo plan:** live local run or a recording (see `docs/DEPLOYMENT_AUDIT.md`). If live: plan a 3-day vegetarian
week, open Activity to show validation and repair messages, and stop at the approval gate.
