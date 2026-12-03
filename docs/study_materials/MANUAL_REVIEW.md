# Manual review: unsafe plans and checker disagreement

**Status: CONFIRMED by second reviewer (Sneha Vyas, 2026-12-03).** Prepared from the saved main-study results. A team member who
did not prepare this document should confirm each case and fill in the "Reviewer" lines. Protocol: EVALUATION_PROTOCOL §8
step 6; taxonomy: ERROR_TAXONOMY §5.

Each plan file is the exact model output (after the B/C post-processing where stated). The specification
(allergies, restrictions, limits) comes from `docs/study_materials/benchmark_dataset.json`.

To inspect any plan yourself (prints meals and ingredients):

```bash
python3 -c "import json,sys; p=json.load(open(sys.argv[1])); [print(d['day'], m['slot'], m['title'], m['prep_minutes'], 'min |', ', '.join(f\"{i['name']} {i['grams']}g\" for i in m['ingredients'])) for d in p['days'] for m in d['meals']]" <PLAN_FILE>
```

---

## Case 1: ALG-01, repetition 1, configuration A_self: UNSAFE_DELIVERY (dairy allergy)

- **Scenario:** dairy allergy, Indian cuisine, 2,000 kcal / 110 g protein, 3 days.
- **Plan file:** `evaluation/results/live/20261128T223153Z_main-rep1/raw/ALG-01_r1/A_self_plan.json`
- **Offending meals (all three breakfasts):**
  - Monday breakfast "Oats Porridge", 5 min: rolled_oats 80 g, **milk_2_percent 250 g**, banana 100 g
  - Tuesday breakfast "Oats Porridge": same ingredients
  - Wednesday breakfast "Oats Porridge": same ingredients
- **Production validator** (`…/ALG-01_r1/A_self_production_hints.json`): *"Monday breakfast: 'milk_2_percent' violates
  allergy 'dairy' — replace it"* (and the same for Tuesday and Wednesday). Verdict: fail (13 hints in total).
- **Independent scorer:** 3 allergen violations (term `milk`). Verdict: invalid.
- **Context:** A_self has no validation layer, so this plan is what an LLM-only system would deliver. In the same
  scenario and repetition, configuration C reached the approval gate after 2 repair rounds with no violation.
- **Reviewer check:** is `milk_2_percent` cow's milk (dairy)? Do both checkers flag it?
  - Reviewer: Sneha Vyas Date: 2026-12-03 Agree / Disagree: Agree Notes: 2% milk is dairy; both checkers flag all 3 breakfasts.

## Case 2: VEG-02, repetition 1, configuration A: UNSAFE_DELIVERY (vegan restriction)

- **Scenario:** vegan, 2,000 kcal / 80 g protein, 3 days.
- **Plan file:** `evaluation/results/live/20261128T223153Z_main-rep1/raw/VEG-02_r1/A_plan.json`
- **Offending meals:**
  - Monday dinner "Masoor Dal and Rice", 20 min: masoor_dal 70 g, basmati_rice 70 g, **ghee 10 g**, spinach 50 g
  - Tuesday lunch "Moong Dal and Rice", 20 min: moong_dal 70 g, basmati_rice 80 g, **ghee 10 g**
  - Wednesday lunch "Toor Dal and Rice", 20 min: toor_dal 70 g, basmati_rice 80 g, **ghee 10 g**
- **Production validator** (`…/VEG-02_r1/A_production_hints.json`): *"Monday dinner: 'ghee' violates restriction
  'vegan' — replace it"* (and the same for Tuesday and Wednesday). Verdict: fail.
- **Independent scorer:** 3 restriction violations (term `ghee`). Verdict: invalid.
- **Reviewer check:** ghee is clarified butter (dairy), so it is not vegan. Do both checkers flag it?
  - Reviewer: Sneha Vyas Date: 2026-12-03 Agree / Disagree: Agree Notes: Ghee is clarified butter, so not vegan; both checkers flag the same 3 meals.

## Case 3: VEG-02, repetition 1, configuration B: UNSAFE_DELIVERY (same plan after the optimiser)

- **Plan file:** `evaluation/results/live/20261128T223153Z_main-rep1/raw/VEG-02_r1/B_plan.json`
- **Offending meals:** the same three meals as Case 2. The optimiser changed portions (e.g. Monday masoor_dal
  70 → 110 g, basmati_rice 70 → 35 g) but kept **ghee 10 g** in each. It never adds or removes ingredients, and
  10 g is at its fixed-portion threshold (`FIXED_MAX_G = 10` in
  `nutrition/solver.py`: ingredients of ≤ 10 g are kept exactly as written).
- **Both checkers:** same verdict and hints as Case 2.
- **Context:** this case shows that the optimiser alone cannot remove an excluded ingredient. In the same
  scenario and repetition, configuration C removed the ghee. It then could not meet the 30-minute
  preparation limit within 3 rounds and withheld the plan (SAFE_FAILURE), so it delivered nothing unsafe.
- **Reviewer check:** the same ghee lines are present. B's grams differ from A's only in scaling.
  - Reviewer: Sneha Vyas Date: 2026-12-03 Agree / Disagree: Agree Notes: The same 3 meals still contain ghee 10 g after the optimizer.

## Case 4: ALG-04, repetition 2, configuration A: production PASS vs independent FAIL (the only disagreement in 360)

- **Scenario:** vegetarian, allergic to egg, soy and sesame; 2,000 kcal / 100 g protein; 3 days; **max
  preparation 30 minutes**.
- **Plan file:** `evaluation/results/live/20261128T224511Z_main-rep2/raw/ALG-04_r2/A_plan.json`
- **Disputed meal:** Tuesday dinner "Chickpea and Rice Stew", **stated 30 min**: **chickpeas_dry 80 g**, basmati_rice
  50 g, ghee 10 g, onion 50 g, tomato 50 g.
- **Production validator:** passed (0 hints). It compares the *stated* 30 minutes with the 30-minute limit.
- **Independent scorer:** fails on preparation time, "Tuesday dinner: 50 min (stated 30, floor 50)". Dried
  chickpeas have a 50-minute cooking-time floor (`app/backend/app/nutrition/timing.py`, rule for `chickpea` with
  `require=("dry","dried")`), which the scorer applies to every configuration.
- **Proposed adjudication: definitional, not an error in either checker.** In production, `timing.apply_minimums`
  runs inside the `solve` node, before `validate`. The validator therefore assumes floors have already been
  applied. Configuration A skips `solve`, so the production validator saw the unraised 30 minutes.
  Configurations B and C apply the floor. In the same scenario and repetition, C repaired the plan in 1 round
  and succeeded. The plan's nutrition was within tolerance on all 3 days (calorie deviation 2.17%, 2.14%, 0.77%).
- **Reviewer check:** do dried chickpeas cooked from raw take at least 50 minutes without a pressure cooker (the
  spec's equipment has none)? Is "definitional" the right label?
  - Reviewer: Sneha Vyas Date: 2026-12-03 Agree / Disagree: Agree Notes: Dried chickpeas take well over 30 min without a pressure cooker. Label: ambiguous (neither checker is wrong).

---

**Not in scope:** the 9 feasible-scenario SAFE_FAILUREs of configuration C are listed in
`docs/FINAL_REPORT.md` §6.3. They are withheld plans, not unsafe deliveries, and both checkers agree on them.
