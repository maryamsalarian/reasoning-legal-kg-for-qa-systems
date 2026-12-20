# Human evaluation analysis

Plan: Human evaluation and soundness: analysis plan (17 December 2026). 3 raters × 35 questions × 4 answers; 105 generated answers matched to automatic scores (run 1, k = 10).

## 1. Rater reliability

| Criterion    | Answers  | n   | Krippendorff's α [95% CI] |
| ------------ | -------- | --- | ------------------------- |
| correctness  | all      | 140 | -0.037 [-0.136, 0.063]    |
| correctness  | pgt      | 35  | -0.021 [-0.168, 0.119]    |
| correctness  | baseline | 35  | 0.059 [-0.143, 0.267]     |
| correctness  | one_hop  | 35  | -0.085 [-0.232, 0.066]    |
| correctness  | two_hop  | 35  | -0.144 [-0.268, -0.012]   |
| completeness | all      | 140 | 0.404 [0.280, 0.507]      |
| completeness | pgt      | 35  | 0.475 [0.251, 0.638]      |
| completeness | baseline | 35  | 0.280 [0.081, 0.456]      |
| completeness | one_hop  | 35  | 0.219 [-0.025, 0.411]     |
| completeness | two_hop  | 35  | 0.199 [-0.029, 0.385]     |

| Criterion    | ICC(2,1) | ICC(2,k) | κ R1-R2 | κ R1-R3 | κ R2-R3 | R1 vs others ρ | R2 vs others ρ | R3 vs others ρ | R1 mean | R2 mean | R3 mean |
| ------------ | -------- | -------- | ------- | ------- | ------- | -------------- | -------------- | -------------- | ------- | ------- | ------- |
| correctness  | 0.136    | 0.321    | 0.013   | 0.440   | 0.051   | 0.420          | 0.083          | 0.480          | 3.60    | 4.79    | 3.95    |
| completeness | 0.461    | 0.719    | 0.439   | 0.523   | 0.427   | 0.616          | 0.716          | 0.676          | 3.64    | 4.37    | 3.30    |

| Criterion    | Identical-text pairs | Same score | Within 1 | Mean by position 1/2/3/4  | Position p (Kruskal–Wallis) |
| ------------ | -------------------- | ---------- | -------- | ------------------------- | --------------------------- |
| correctness  | 84                   | 92%        | 100%     | 4.16 / 4.15 / 4.08 / 4.07 | 0.813                       |
| completeness | 84                   | 81%        | 100%     | 3.86 / 3.77 / 3.76 / 3.69 | 0.898                       |

| Correctness–completeness Spearman ρ | Share of answers with equal scores |
| ----------------------------------- | ---------------------------------- |
| 0.714                               | 65%                                |

## 2. Disagreement per answer

| Criterion    | Answers  | n   | Range 0 | Range 1 | Range ≥2 | Mean SD |
| ------------ | -------- | --- | ------- | ------- | -------- | ------- |
| correctness  | all      | 140 | 11%     | 37%     | 52%      | 0.80    |
| correctness  | pgt      | 35  | 9%      | 23%     | 69%      | 0.97    |
| correctness  | baseline | 35  | 20%     | 37%     | 43%      | 0.67    |
| correctness  | one_hop  | 35  | 11%     | 40%     | 49%      | 0.76    |
| correctness  | two_hop  | 35  | 3%      | 49%     | 49%      | 0.81    |
| completeness | all      | 140 | 18%     | 36%     | 46%      | 0.72    |
| completeness | pgt      | 35  | 20%     | 37%     | 43%      | 0.70    |
| completeness | baseline | 35  | 23%     | 43%     | 34%      | 0.64    |
| completeness | one_hop  | 35  | 14%     | 31%     | 54%      | 0.80    |
| completeness | two_hop  | 35  | 14%     | 34%     | 51%      | 0.75    |

## 3. PGT credibility verdict

| Rule                                     | Credible | Share [95% CI]       | General-audience | Legal-expert |
| ---------------------------------------- | -------- | -------------------- | ---------------- | ------------ |
| main (correctness ≥ 4, completeness ≥ 4) | 11/35    | 0.314 [0.185, 0.480] | 9/14             | 2/21         |
| lenient (completeness ≥ 3)               | 20/35    | 0.571 [0.409, 0.720] | 12/14            | 8/21         |

| Criterion    | Comparison      | Mean difference [95% CI] | Non-inferior (lower > −0.5) |
| ------------ | --------------- | ------------------------ | --------------------------- |
| correctness  | pgt vs baseline | -0.419 [-0.657, -0.181]  | no                          |
| correctness  | pgt vs one_hop  | -0.343 [-0.571, -0.124]  | no                          |
| correctness  | pgt vs two_hop  | -0.305 [-0.505, -0.114]  | no                          |
| completeness | pgt vs baseline | -1.086 [-1.486, -0.686]  | no                          |
| completeness | pgt vs one_hop  | -0.829 [-1.200, -0.457]  | no                          |
| completeness | pgt vs two_hop  | -0.857 [-1.238, -0.476]  | no                          |

| Condition                          | Result                                            | Met |
| ---------------------------------- | ------------------------------------------------- | --- |
| 1. Credible share ≥ 80%            | 31%                                               | no  |
| 2. Non-inferior to every condition | 0/6                                               | no  |
| 3. α on PGT ≥ 0.667                | correctness -0.021, completeness 0.475            | no  |
| Ratings split across 3/4           | correctness 24/35, completeness 14/35             |     |
| **Outcome**                        | **no verdict possible (rater agreement too low)** |     |

Questions with a non-credible PGT: 2025_BCSC_1326 009 (corr 3, comp 3); 2025_BCSC_1326 013 (corr 3, comp 2); 2025_BCSC_1326 017 (corr 3, comp 2); 2025_BCSC_1326 020 (corr 4, comp 2); 2026_BCSC_159 008 (corr 3, comp 3); 2026_BCSC_159 014 (corr 2, comp 2); 2026_BCSC_159 019 (corr 3, comp 2); 2026_BCSC_159 027 (corr 3, comp 3); 2026_BCSC_159 030 (corr 4, comp 3); 2026_BCSC_1794 005 (corr 3, comp 3); 2026_BCSC_1794 018 (corr 3, comp 2); 2026_BCSC_232 009 (corr 4, comp 3); 2026_BCSC_232 015 (corr 4, comp 3); 2026_BCSC_232 019 (corr 2, comp 2); 2026_BCSC_717 017 (corr 3, comp 2); 2026_BCSC_717 025 (corr 3, comp 2); case-law-BCCA-2010-bcca-457 012 (corr 3, comp 3); case-law-BCCA-2010-bcca-457 014 (corr 4, comp 3); case-law-BCCA-2010-bcca-457 046 (corr 4, comp 3); case-law-BCCA-2018-bcca-122 007 (corr 4, comp 3); case-law-BCCA-2018-bcca-122 020 (corr 5, comp 3); case-law-BCCA-2018-bcca-122 021 (corr 4, comp 3); case-law-BCCA-2018-bcca-122 022 (corr 4, comp 3); case-law-BCCA-2018-bcca-122 027 (corr 3, comp 2)

## 4. Human comparison of conditions

**correctness** (Holm family of 9)

| Comparison          | Group            | n   | Difference [95% CI]     | Wins / losses / ties | p     | Holm p | Significant |
| ------------------- | ---------------- | --- | ----------------------- | -------------------- | ----- | ------ | ----------- |
| one_hop vs baseline | overall          | 35  | -0.076 [-0.257, +0.124] | 7 / 14 / 14          | 0.559 | 1.0    | no          |
| one_hop vs baseline | general-audience | 14  | -0.024 [-0.357, +0.309] | 3 / 6 / 5            | 1.0   | 1.0    | no          |
| one_hop vs baseline | legal-expert     | 21  | -0.111 [-0.286, +0.079] | 4 / 8 / 9            | 0.474 | 1.0    | no          |
| two_hop vs baseline | overall          | 35  | -0.114 [-0.286, +0.057] | 8 / 14 / 13          | 0.331 | 1.0    | no          |
| two_hop vs baseline | general-audience | 14  | -0.024 [-0.238, +0.191] | 2 / 3 / 9            | 1.0   | 1.0    | no          |
| two_hop vs baseline | legal-expert     | 21  | -0.175 [-0.381, +0.032] | 6 / 11 / 4           | 0.285 | 1.0    | no          |
| two_hop vs one_hop  | overall          | 35  | -0.038 [-0.143, +0.067] | 7 / 11 / 17          | 0.638 | 1.0    | no          |
| two_hop vs one_hop  | general-audience | 14  | +0.000 [-0.143, +0.143] | 3 / 3 / 8            | 1.0   | 1.0    | no          |
| two_hop vs one_hop  | legal-expert     | 21  | -0.064 [-0.191, +0.064] | 4 / 8 / 9            | 0.593 | 1.0    | no          |

**completeness** (Holm family of 9)

| Comparison          | Group            | n   | Difference [95% CI]     | Wins / losses / ties | p     | Holm p | Significant |
| ------------------- | ---------------- | --- | ----------------------- | -------------------- | ----- | ------ | ----------- |
| one_hop vs baseline | overall          | 35  | -0.257 [-0.505, -0.009] | 8 / 18 / 9           | 0.131 | 1.0    | no          |
| one_hop vs baseline | general-audience | 14  | -0.214 [-0.643, +0.238] | 3 / 8 / 3            | 0.568 | 1.0    | no          |
| one_hop vs baseline | legal-expert     | 21  | -0.286 [-0.540, -0.048] | 5 / 10 / 6           | 0.137 | 1.0    | no          |
| two_hop vs baseline | overall          | 35  | -0.229 [-0.476, +0.009] | 10 / 17 / 8          | 0.181 | 1.0    | no          |
| two_hop vs baseline | general-audience | 14  | -0.191 [-0.548, +0.167] | 3 / 5 / 6            | 0.577 | 1.0    | no          |
| two_hop vs baseline | legal-expert     | 21  | -0.254 [-0.508, +0.000] | 7 / 12 / 2           | 0.245 | 1.0    | no          |
| two_hop vs one_hop  | overall          | 35  | +0.029 [-0.124, +0.200] | 8 / 10 / 17          | 0.834 | 1.0    | no          |
| two_hop vs one_hop  | general-audience | 14  | +0.024 [-0.214, +0.262] | 4 / 4 / 6            | 1.0   | 1.0    | no          |
| two_hop vs one_hop  | legal-expert     | 21  | +0.032 [-0.143, +0.222] | 4 / 6 / 11           | 0.882 | 1.0    | no          |

**Ordinal logistic model (check)**

| Criterion    | Comparison          | Log-odds [95% CI]       | Odds ratio | p      | Questions used | Converged |
| ------------ | ------------------- | ----------------------- | ---------- | ------ | -------------- | --------- |
| correctness  | one_hop vs baseline | -0.403 [-0.996, +0.190] | 0.6683     | 0.183  | 35             | True      |
| correctness  | two_hop vs baseline | -0.540 [-1.135, +0.054] | 0.5826     | 0.0749 | 35             | True      |
| correctness  | two_hop vs one_hop  | -0.137 [-0.715, +0.441] | 0.8717     | 0.641  | 35             | True      |
| completeness | one_hop vs baseline | -0.685 [-1.256, -0.113] | 0.5043     | 0.0188 | 35             | True      |
| completeness | two_hop vs baseline | -0.694 [-1.266, -0.122] | 0.4996     | 0.0173 | 35             | True      |
| completeness | two_hop vs one_hop  | -0.009 [-0.556, +0.537] | 0.9906     | 0.973  | 35             | True      |

## 5. Agreement between human and automatic evaluation

**correctness** (105 generated answers; intervals re-draw questions)

| Metric                             | Pearson r                  | Spearman ρ                  | Kendall τ-b                 | Within-question pair agreement |
| ---------------------------------- | -------------------------- | --------------------------- | --------------------------- | ------------------------------ |
| bertscore_f1                       | -0.192 [-0.388, 0.004]     | -0.220 [-0.411, -0.017]     | -0.159 [-0.296, -0.022]     | 0.270 [0.154, 0.390]           |
| bertscore_precision                | -0.313 [-0.473, -0.151]    | -0.340 [-0.526, -0.131]     | -0.254 [-0.397, -0.111]     | 0.238 [0.133, 0.348]           |
| bertscore_recall                   | 0.089 [-0.166, 0.360]      | 0.108 [-0.118, 0.326]       | 0.073 [-0.094, 0.234]       | 0.484 [0.343, 0.625]           |
| f1                                 | -0.217 [-0.396, -0.035]    | -0.262 [-0.439, -0.081]     | -0.198 [-0.327, -0.073]     | 0.246 [0.129, 0.377]           |
| precision                          | -0.183 [-0.365, 0.020]     | -0.272 [-0.480, -0.027]     | -0.187 [-0.343, -0.006]     | 0.148 [0.068, 0.242]           |
| recall                             | 0.326 [0.061, 0.578]       | 0.396 [0.118, 0.605]        | 0.298 [0.083, 0.469]        | 0.557 [0.444, 0.667]           |
| embedding_similarity               | -0.044 [-0.292, 0.198]     | -0.191 [-0.419, 0.040]      | -0.134 [-0.307, 0.033]      | 0.352 [0.246, 0.462]           |
| human ceiling (rater vs other two) | 0.173 (lowest rater 0.001) | 0.203 (lowest rater -0.026) | 0.180 (lowest rater -0.023) | 0.633 (lowest rater 0.542)     |

**completeness** (105 generated answers; intervals re-draw questions)

| Metric                             | Pearson r                  | Spearman ρ                 | Kendall τ-b                | Within-question pair agreement |
| ---------------------------------- | -------------------------- | -------------------------- | -------------------------- | ------------------------------ |
| bertscore_f1                       | -0.247 [-0.493, 0.002]     | -0.335 [-0.536, -0.117]    | -0.239 [-0.383, -0.089]    | 0.310 [0.200, 0.412]           |
| bertscore_precision                | -0.446 [-0.612, -0.273]    | -0.528 [-0.662, -0.349]    | -0.379 [-0.496, -0.242]    | 0.254 [0.152, 0.357]           |
| bertscore_recall                   | 0.173 [-0.123, 0.444]      | 0.122 [-0.084, 0.333]      | 0.080 [-0.067, 0.234]      | 0.479 [0.361, 0.596]           |
| f1                                 | -0.265 [-0.530, -0.007]    | -0.363 [-0.571, -0.158]    | -0.276 [-0.439, -0.135]    | 0.268 [0.153, 0.387]           |
| precision                          | -0.368 [-0.586, -0.127]    | -0.503 [-0.684, -0.274]    | -0.372 [-0.526, -0.201]    | 0.169 [0.080, 0.265]           |
| recall                             | 0.424 [0.214, 0.610]       | 0.423 [0.208, 0.579]       | 0.307 [0.151, 0.428]       | 0.542 [0.447, 0.638]           |
| embedding_similarity               | -0.056 [-0.356, 0.225]     | -0.230 [-0.440, -0.019]    | -0.160 [-0.316, -0.010]    | 0.366 [0.273, 0.463]           |
| human ceiling (rater vs other two) | 0.553 (lowest rater 0.496) | 0.524 (lowest rater 0.514) | 0.455 (lowest rater 0.444) | 0.694 (lowest rater 0.672)     |

## 6. Sensitivity and confound checks

**t-test instead of permutation test: human tests**

| Criterion    | Comparison          | Group            | Permutation Holm p | t-test Holm p | Same call |
| ------------ | ------------------- | ---------------- | ------------------ | ------------- | --------- |
| correctness  | one_hop vs baseline | overall          | 1.0                | 1.0           | yes       |
| correctness  | one_hop vs baseline | general-audience | 1.0                | 1.0           | yes       |
| correctness  | one_hop vs baseline | legal-expert     | 1.0                | 1.0           | yes       |
| correctness  | two_hop vs baseline | overall          | 1.0                | 1.0           | yes       |
| correctness  | two_hop vs baseline | general-audience | 1.0                | 1.0           | yes       |
| correctness  | two_hop vs baseline | legal-expert     | 1.0                | 1.0           | yes       |
| correctness  | two_hop vs one_hop  | overall          | 1.0                | 1.0           | yes       |
| correctness  | two_hop vs one_hop  | general-audience | 1.0                | 1.0           | yes       |
| correctness  | two_hop vs one_hop  | legal-expert     | 1.0                | 1.0           | yes       |
| completeness | one_hop vs baseline | overall          | 1.0                | 0.994         | yes       |
| completeness | one_hop vs baseline | general-audience | 1.0                | 1.0           | yes       |
| completeness | one_hop vs baseline | legal-expert     | 1.0                | 0.994         | yes       |
| completeness | two_hop vs baseline | overall          | 1.0                | 1.0           | yes       |
| completeness | two_hop vs baseline | general-audience | 1.0                | 1.0           | yes       |
| completeness | two_hop vs baseline | legal-expert     | 1.0                | 1.0           | yes       |
| completeness | two_hop vs one_hop  | overall          | 1.0                | 1.0           | yes       |
| completeness | two_hop vs one_hop  | general-audience | 1.0                | 1.0           | yes       |
| completeness | two_hop vs one_hop  | legal-expert     | 1.0                | 1.0           | yes       |

**t-test instead of permutation test: automatic tests (BERTScore F1, all questions)**

| Comparison          | Group            | Difference [95% CI]     | Permutation Holm p | t-test Holm p | Same call |
| ------------------- | ---------------- | ----------------------- | ------------------ | ------------- | --------- |
| one_hop vs baseline | overall          | +0.019 [+0.005, +0.034] | 0.0644             | 0.0676        | yes       |
| one_hop vs baseline | general-audience | +0.012 [-0.008, +0.033] | 0.996              | 0.973         | yes       |
| one_hop vs baseline | legal-expert     | +0.027 [+0.009, +0.045] | 0.0644             | 0.0655        | yes       |
| two_hop vs baseline | overall          | +0.025 [+0.011, +0.038] | 0.0099             | 0.00559       | yes       |
| two_hop vs baseline | general-audience | +0.020 [+0.000, +0.040] | 0.36               | 0.358         | yes       |
| two_hop vs baseline | legal-expert     | +0.030 [+0.014, +0.046] | 0.0099             | 0.0101        | yes       |
| two_hop vs one_hop  | overall          | +0.005 [-0.003, +0.014] | 0.996              | 0.973         | yes       |
| two_hop vs one_hop  | general-audience | +0.007 [-0.004, +0.021] | 0.996              | 0.973         | yes       |
| two_hop vs one_hop  | legal-expert     | +0.003 [-0.009, +0.014] | 0.996              | 0.973         | yes       |

**Leave one case out (automatic, BERTScore F1, Holm p of the 6 tests against baseline)**

| Left out                    | one_hop overall | one_hop general-audience | one_hop legal-expert | two_hop overall | two_hop general-audience | two_hop legal-expert |
| --------------------------- | --------------- | ------------------------ | -------------------- | --------------- | ------------------------ | -------------------- |
| 2025_BCSC_1326              | 0.0658          | 0.956                    | 0.0696               | 0.0126 \*       | 0.447                    | 0.0144 \*            |
| 2026_BCSC_159               | 0.208           | 1.0                      | 0.024 \*             | 0.024 \*        | 1.0                      | 0.0063 \*            |
| 2026_BCSC_1794              | 0.238           | 1.0                      | 0.108                | 0.0306 \*       | 1.0                      | 0.0306 \*            |
| 2026_BCSC_232               | 0.746           | 1.0                      | 0.583                | 0.137           | 0.977                    | 0.137                |
| 2026_BCSC_717               | 0.0266 \*       | 0.679                    | 0.03 \*              | 0.0018 \*       | 0.165                    | 0.0032 \*            |
| case-law-BCCA-2010-bcca-457 | 0.0064 \*       | 0.11                     | 0.11                 | 0.0018 \*       | 0.0522                   | 0.0462 \*            |
| case-law-BCCA-2018-bcca-122 | 0.201           | 1.0                      | 0.218                | 0.0216 \*       | 0.34                     | 0.0512               |

\* significant (Holm p < 0.05)

**Credible-PGT questions only: automatic KG effect (BERTScore F1) on the rated questions**

| Question set                    | n   | one_hop vs baseline     | two_hop vs baseline     | two_hop vs one_hop      |
| ------------------------------- | --- | ----------------------- | ----------------------- | ----------------------- |
| all questions (220)             | 220 | +0.019 [+0.005, +0.034] | +0.025 [+0.011, +0.038] | +0.005 [-0.003, +0.014] |
| rated questions (35)            | 35  | +0.002 [-0.027, +0.029] | +0.006 [-0.021, +0.032] | +0.004 [-0.011, +0.018] |
| credible PGT, main rule (11)    | 11  | -0.040 [-0.069, -0.022] | -0.029 [-0.060, -0.011] | +0.011 [+0.009, +0.012] |
| credible PGT, lenient rule (20) | 20  | -0.007 [-0.040, +0.023] | +0.005 [-0.031, +0.039] | +0.013 [+0.004, +0.024] |

**Credible-PGT questions only: human–automatic agreement (Spearman ρ, pair agreement)**

| Question set               | Criterion    | Metric              | Spearman ρ [95% CI]     | Pair agreement [95% CI] |
| -------------------------- | ------------ | ------------------- | ----------------------- | ----------------------- |
| all rated                  | correctness  | bertscore_f1        | -0.220 [-0.411, -0.017] | 0.270 [0.154, 0.390]    |
| all rated                  | correctness  | bertscore_precision | -0.340 [-0.526, -0.131] | 0.238 [0.133, 0.348]    |
| all rated                  | correctness  | bertscore_recall    | 0.108 [-0.118, 0.326]   | 0.484 [0.343, 0.625]    |
| all rated                  | completeness | bertscore_f1        | -0.335 [-0.536, -0.117] | 0.310 [0.200, 0.412]    |
| all rated                  | completeness | bertscore_precision | -0.528 [-0.662, -0.349] | 0.254 [0.152, 0.357]    |
| all rated                  | completeness | bertscore_recall    | 0.122 [-0.084, 0.333]   | 0.479 [0.361, 0.596]    |
| credible PGT, main rule    | correctness  | bertscore_f1        | -0.448 [-0.728, -0.186] | 0.364 [0.111, 0.556]    |
| credible PGT, main rule    | correctness  | bertscore_precision | -0.585 [-0.812, -0.213] | 0.364 [0.111, 0.556]    |
| credible PGT, main rule    | correctness  | bertscore_recall    | -0.091 [-0.378, 0.331]  | 0.818 [0.692, 1.000]    |
| credible PGT, main rule    | completeness | bertscore_f1        | -0.118 [-0.600, 0.370]  | 0.406 [0.231, 0.533]    |
| credible PGT, main rule    | completeness | bertscore_precision | -0.302 [-0.735, 0.249]  | 0.344 [0.111, 0.533]    |
| credible PGT, main rule    | completeness | bertscore_recall    | 0.169 [-0.321, 0.612]   | 0.719 [0.615, 0.846]    |
| credible PGT, lenient rule | correctness  | bertscore_f1        | -0.307 [-0.538, -0.104] | 0.231 [0.056, 0.391]    |
| credible PGT, lenient rule | correctness  | bertscore_precision | -0.502 [-0.657, -0.293] | 0.154 [0.036, 0.280]    |
| credible PGT, lenient rule | correctness  | bertscore_recall    | 0.234 [-0.123, 0.520]   | 0.538 [0.360, 0.720]    |
| credible PGT, lenient rule | completeness | bertscore_f1        | -0.291 [-0.623, 0.051]  | 0.378 [0.241, 0.513]    |
| credible PGT, lenient rule | completeness | bertscore_precision | -0.516 [-0.736, -0.202] | 0.270 [0.132, 0.415]    |
| credible PGT, lenient rule | completeness | bertscore_recall    | 0.275 [-0.049, 0.554]   | 0.568 [0.441, 0.700]    |

**Without questions whose answers mention the knowledge graph (3 questions)**

| Criterion    | Comparison          | Group            | n   | Difference [95% CI]     | Holm p | Significant | Main result significant |
| ------------ | ------------------- | ---------------- | --- | ----------------------- | ------ | ----------- | ----------------------- |
| correctness  | one_hop vs baseline | overall          | 32  | -0.104 [-0.281, +0.094] | 1.0    | no          | no                      |
| correctness  | one_hop vs baseline | general-audience | 13  | -0.128 [-0.436, +0.179] | 1.0    | no          | no                      |
| correctness  | one_hop vs baseline | legal-expert     | 19  | -0.088 [-0.281, +0.123] | 1.0    | no          | no                      |
| correctness  | two_hop vs baseline | overall          | 32  | -0.125 [-0.302, +0.052] | 1.0    | no          | no                      |
| correctness  | two_hop vs baseline | general-audience | 13  | -0.103 [-0.308, +0.103] | 1.0    | no          | no                      |
| correctness  | two_hop vs baseline | legal-expert     | 19  | -0.140 [-0.368, +0.088] | 1.0    | no          | no                      |
| correctness  | two_hop vs one_hop  | overall          | 32  | -0.021 [-0.125, +0.094] | 1.0    | no          | no                      |
| correctness  | two_hop vs one_hop  | general-audience | 13  | +0.026 [-0.103, +0.154] | 1.0    | no          | no                      |
| correctness  | two_hop vs one_hop  | legal-expert     | 19  | -0.053 [-0.175, +0.088] | 1.0    | no          | no                      |
| completeness | one_hop vs baseline | overall          | 32  | -0.333 [-0.573, -0.104] | 0.389  | no          | no                      |
| completeness | one_hop vs baseline | general-audience | 13  | -0.410 [-0.769, -0.051] | 1.0    | no          | no                      |
| completeness | one_hop vs baseline | legal-expert     | 19  | -0.281 [-0.544, -0.018] | 1.0    | no          | no                      |
| completeness | two_hop vs baseline | overall          | 32  | -0.281 [-0.552, -0.021] | 0.954  | no          | no                      |
| completeness | two_hop vs baseline | general-audience | 13  | -0.308 [-0.641, +0.026] | 1.0    | no          | no                      |
| completeness | two_hop vs baseline | legal-expert     | 19  | -0.263 [-0.526, +0.018] | 1.0    | no          | no                      |
| completeness | two_hop vs one_hop  | overall          | 32  | +0.052 [-0.094, +0.219] | 1.0    | no          | no                      |
| completeness | two_hop vs one_hop  | general-audience | 13  | +0.103 [-0.103, +0.308] | 1.0    | no          | no                      |
| completeness | two_hop vs one_hop  | legal-expert     | 19  | +0.018 [-0.158, +0.210] | 1.0    | no          | no                      |

**Answer length**

| Analysis                                               | Condition           | n   | Value [95% CI]             |
| ------------------------------------------------------ | ------------------- | --- | -------------------------- |
| mean words                                             | baseline            | 220 | 74.709 [66.741, 82.659]    |
| mean words                                             | one_hop             | 220 | 60.495 [54.018, 67.136]    |
| mean words                                             | two_hop             | 220 | 57.941 [51.709, 64.200]    |
| difference in words                                    | one_hop vs baseline | 220 | -14.214 [-18.618, -9.873]  |
| difference in words                                    | two_hop vs baseline | 220 | -16.768 [-21.169, -12.586] |
| difference in words                                    | two_hop vs one_hop  | 220 | -2.555 [-4.964, -0.314]    |
| spearman(words, bertscore_precision)                   | all generated       | 660 | -0.812                     |
| spearman(words, bertscore_recall)                      | all generated       | 660 | 0.159                      |
| spearman(words, bertscore_f1)                          | all generated       | 660 | -0.511                     |
| spearman(words, human correctness)                     | rated generated     | 105 | 0.430                      |
| spearman(words, human completeness)                    | rated generated     | 105 | 0.615                      |
| bertscore_precision effect, unadjusted                 | one_hop vs baseline | 220 | 0.047                      |
| bertscore_precision effect at equal length (intercept) | one_hop vs baseline | 220 | +0.005 [-0.012, +0.022]    |
| bertscore_precision change per extra word (slope)      | one_hop vs baseline | 220 | -0.003 [-0.004, -0.002]    |
| bertscore_f1 effect, unadjusted                        | one_hop vs baseline | 220 | 0.019                      |
| bertscore_f1 effect at equal length (intercept)        | one_hop vs baseline | 220 | +0.000 [-0.013, +0.013]    |
| bertscore_f1 change per extra word (slope)             | one_hop vs baseline | 220 | -0.001 [-0.002, -0.001]    |
| bertscore_precision effect, unadjusted                 | two_hop vs baseline | 220 | 0.055                      |
| bertscore_precision effect at equal length (intercept) | two_hop vs baseline | 220 | +0.010 [-0.007, +0.027]    |
| bertscore_precision change per extra word (slope)      | two_hop vs baseline | 220 | -0.003 [-0.003, -0.002]    |
| bertscore_f1 effect, unadjusted                        | two_hop vs baseline | 220 | 0.024                      |
| bertscore_f1 effect at equal length (intercept)        | two_hop vs baseline | 220 | +0.004 [-0.009, +0.017]    |
| bertscore_f1 change per extra word (slope)             | two_hop vs baseline | 220 | -0.001 [-0.002, -0.001]    |

**Rater-based checks**

| Check                       | Criterion    | Comparison          | Group            | n   | Difference [95% CI]     | Holm p | Significant |
| --------------------------- | ------------ | ------------------- | ---------------- | --- | ----------------------- | ------ | ----------- |
| without range ≥ 2 questions | correctness  | one_hop vs baseline | overall          | 11  | -0.091 [-0.151, -0.030] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | one_hop vs baseline | general-audience | 5   | +0.000 [+0.000, +0.000] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | one_hop vs baseline | legal-expert     | 6   | -0.167 [-0.167, -0.167] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | two_hop vs baseline | overall          | 11  | -0.182 [-0.273, -0.091] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | two_hop vs baseline | general-audience | 5   | -0.133 [-0.133, -0.133] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | two_hop vs baseline | legal-expert     | 6   | -0.222 [-0.278, -0.167] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | two_hop vs one_hop  | overall          | 11  | -0.091 [-0.151, -0.030] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | two_hop vs one_hop  | general-audience | 5   | -0.133 [-0.133, -0.133] | 1.0    | no          |
| without range ≥ 2 questions | correctness  | two_hop vs one_hop  | legal-expert     | 6   | -0.056 [-0.111, +0.000] | 1.0    | no          |
| without R2                  | correctness  | one_hop vs baseline | overall          | 35  | -0.114 [-0.329, +0.129] | 1.0    | no          |
| without R2                  | correctness  | one_hop vs baseline | general-audience | 14  | -0.036 [-0.393, +0.321] | 1.0    | no          |
| without R2                  | correctness  | one_hop vs baseline | legal-expert     | 21  | -0.167 [-0.429, +0.095] | 1.0    | no          |
| without R2                  | correctness  | two_hop vs baseline | overall          | 35  | -0.143 [-0.357, +0.086] | 1.0    | no          |
| without R2                  | correctness  | two_hop vs baseline | general-audience | 14  | -0.036 [-0.250, +0.179] | 1.0    | no          |
| without R2                  | correctness  | two_hop vs baseline | legal-expert     | 21  | -0.214 [-0.524, +0.095] | 1.0    | no          |
| without R2                  | correctness  | two_hop vs one_hop  | overall          | 35  | -0.029 [-0.171, +0.129] | 1.0    | no          |
| without R2                  | correctness  | two_hop vs one_hop  | general-audience | 14  | +0.000 [-0.214, +0.214] | 1.0    | no          |
| without R2                  | correctness  | two_hop vs one_hop  | legal-expert     | 21  | -0.048 [-0.238, +0.143] | 1.0    | no          |
| without range ≥ 2 questions | completeness | one_hop vs baseline | overall          | 10  | +0.000 [-0.233, +0.267] | 1.0    | no          |
| without range ≥ 2 questions | completeness | one_hop vs baseline | general-audience | 2   | +0.000 [+0.000, +0.000] | 1.0    | no          |
| without range ≥ 2 questions | completeness | one_hop vs baseline | legal-expert     | 8   | +0.000 [-0.292, +0.333] | 1.0    | no          |
| without range ≥ 2 questions | completeness | two_hop vs baseline | overall          | 10  | -0.033 [-0.333, +0.233] | 1.0    | no          |
| without range ≥ 2 questions | completeness | two_hop vs baseline | general-audience | 2   | +0.000 [+0.000, +0.000] | 1.0    | no          |
| without range ≥ 2 questions | completeness | two_hop vs baseline | legal-expert     | 8   | -0.042 [-0.375, +0.292] | 1.0    | no          |
| without range ≥ 2 questions | completeness | two_hop vs one_hop  | overall          | 10  | -0.033 [-0.267, +0.300] | 1.0    | no          |
| without range ≥ 2 questions | completeness | two_hop vs one_hop  | general-audience | 2   | +0.000 [+0.000, +0.000] | 1.0    | no          |
| without range ≥ 2 questions | completeness | two_hop vs one_hop  | legal-expert     | 8   | -0.042 [-0.250, +0.375] | 1.0    | no          |
| without R1                  | completeness | one_hop vs baseline | overall          | 35  | -0.300 [-0.557, -0.043] | 0.88   | no          |
| without R1                  | completeness | one_hop vs baseline | general-audience | 14  | -0.321 [-0.786, +0.143] | 1.0    | no          |
| without R1                  | completeness | one_hop vs baseline | legal-expert     | 21  | -0.286 [-0.548, -0.024] | 0.986  | no          |
| without R1                  | completeness | two_hop vs baseline | overall          | 35  | -0.300 [-0.557, -0.043] | 0.88   | no          |
| without R1                  | completeness | two_hop vs baseline | general-audience | 14  | -0.214 [-0.571, +0.143] | 1.0    | no          |
| without R1                  | completeness | two_hop vs baseline | legal-expert     | 21  | -0.357 [-0.619, -0.095] | 0.88   | no          |
| without R1                  | completeness | two_hop vs one_hop  | overall          | 35  | +0.000 [-0.171, +0.171] | 1.0    | no          |
| without R1                  | completeness | two_hop vs one_hop  | general-audience | 14  | +0.107 [-0.071, +0.286] | 1.0    | no          |
| without R1                  | completeness | two_hop vs one_hop  | legal-expert     | 21  | -0.071 [-0.262, +0.143] | 1.0    | no          |

Triggered only when α < 0.667: correctness: triggered (α = -0.037 < 0.667); 24 high-disagreement questions; least in line: R2; completeness: triggered (α = 0.404 < 0.667); 25 high-disagreement questions; least in line: R1
