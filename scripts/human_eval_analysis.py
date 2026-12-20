"""
Analysis of the human evaluation, and soundness checks of the automatic evaluation.
Implements the analysis plan of 17 December 2026 ("Human evaluation and soundness: analysis plan").

Parts:
  1. Rater reliability and disagreement
  2. PGT credibility verdict
  3. Human comparison of conditions (two Holm families of 9: correctness, completeness)
  4. Agreement between human and automatic evaluation
  5. Sensitivity and confound checks (t-test, leave one case out, credible-PGT only,
     without KG-mentioning answers, answer length, rater-based checks if reliability is low)

Folder layout (this script lives in scripts/, next to evaluate_answers.py):
    <project>/
        outputs/human_eval_results/evaluation-sessions_<date>_<time>.xlsx   human ratings (newest is used)
        outputs/evaluation/<case>/<case>_k<k>_evaluation.csv           automatic scores per answer
        outputs/evaluation/all_cases/all_cases_k<k>_question_scores.csv
        outputs/human_eval_analysis/                                   results (created by this script)

Usage:
    python scripts/human_eval_analysis.py
    python scripts/human_eval_analysis.py --input path/to/ratings.xlsx --top-k 10 --run 1

Outputs (outputs/human_eval_analysis/), all with raters anonymized as R1-R3:
    ratings_long.csv              one row per rating (no names or emails)
    reliability.csv               alpha, ICC, kappa, rater means, consistency, position
    disagreement_per_answer.csv   range and SD of the 3 ratings per answer and criterion
    pgt_questions.csv             per-question PGT medians, credibility, cutoff splits
    pgt_verdict.json              the three verdict conditions and the outcome
    human_comparisons.csv         18 tests (+ t-test columns), intervals
    ordinal_model.csv             ordinal logistic model check
    human_auto_agreement.csv      correlations and within-question pair agreement, with the ceiling
    sensitivity_*.csv             one file per sensitivity check
    report_tables.md              all tables
    settings.json                 settings, inputs and their fingerprints

Requirements:
    pip install numpy scipy statsmodels openpyxl   (plus what evaluate_answers.py needs)
"""

import argparse
import csv
import hashlib
import json
import re
import sys
import warnings
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy import stats

# Same statistics as the automatic evaluation (permutation test, stratified bootstrap, Holm)
from evaluate_answers import PERMUTATIONS, bootstrap_ci, holm, permutation_p

# ---------------------------------------------------------------------------
# Paths and settings (all fixed in the analysis plan)
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
HUMAN_DIR = ROOT / "outputs" / "human_eval_results"
EVAL_DIR = ROOT / "outputs" / "evaluation"
OUTPUT_DIR = ROOT / "outputs" / "human_eval_analysis"

SCRIPT_VERSION = "1.0.0"
PLAN = "Human evaluation and soundness: analysis plan (17 December 2026)"

CRITERIA = ("correctness", "completeness")
GENERATED = ("baseline", "one_hop", "two_hop")
ALL_CONDITIONS = ("pgt",) + GENERATED
DIFFICULTIES = ("general-audience", "legal-expert")
GROUPS = ("overall",) + DIFFICULTIES
COMPARISONS = (("one_hop", "baseline"), ("two_hop", "baseline"), ("two_hop", "one_hop"))
METRICS = (
    "bertscore_f1",
    "bertscore_precision",
    "bertscore_recall",
    "f1",
    "precision",
    "recall",
    "embedding_similarity",
)

ALPHA = 0.05  # significance level
ALPHA_MIN = 0.667  # Krippendorff's minimum for tentative conclusions
CREDIBLE_CORRECTNESS = 4  # median rating needed per question
CREDIBLE_COMPLETENESS = 4
LENIENT_COMPLETENESS = 3  # sensitivity rule
CREDIBLE_SHARE = 0.80
NI_MARGIN = 0.5  # non-inferiority margin, scale points
CUT_LOW, CUT_HIGH = 3, 4  # the line where "real problems" begins
SEED = 0
CORR_BOOTSTRAP = 2000  # resamples for alpha and correlation intervals
KG_MENTION = re.compile(r"knowledge graph|\btriples?\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def r4(x):
    return (
        None
        if x is None or (isinstance(x, float) and np.isnan(x))
        else round(float(x), 4)
    )


def sig3(x):
    return None if x is None or np.isnan(x) else float(f"{x:.3g}")


def norm_text(t: str) -> str:
    return " ".join((t or "").split())


def in_group(difficulty: str, group: str) -> bool:
    return group == "overall" or difficulty == group


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(
                {k: (r4(v) if isinstance(v, float) else v) for k, v in r.items()}
            )


def md_table(header, rows) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += [
        "| " + " | ".join("–" if c is None else str(c) for c in row) + " |"
        for row in rows
    ]
    return "\n".join(out)


def fmt_ci(mean, lo, hi, signed=True) -> str:
    if mean is None:
        return "–"
    f = "{:+.3f}" if signed else "{:.3f}"
    clean = lambda v: round(float(v), 3) + 0.0  # no "-0.000"
    return f"{f.format(clean(mean))} [{f.format(clean(lo))}, {f.format(clean(hi))}]"


def p_text(p) -> str:
    if p is None:
        return "–"
    return f"≤ {1 / (PERMUTATIONS + 1):.4f}" if p < 1.5 / (PERMUTATIONS + 1) else str(p)


# ---------------------------------------------------------------------------
# Reliability statistics
# ---------------------------------------------------------------------------
def kripp_alpha_ordinal(units: list[list[int]]) -> float:
    """Krippendorff's alpha with the ordinal metric. units = ratings of each rated item."""
    values = sorted({v for u in units for v in u})
    if len(values) < 2:
        return float("nan")
    idx = {v: i for i, v in enumerate(values)}
    k = len(values)
    o = np.zeros((k, k))
    for u in units:
        m = len(u)
        if m < 2:
            continue
        counts = np.zeros(k)
        for v in u:
            counts[idx[v]] += 1
        o += (np.outer(counts, counts) - np.diag(counts)) / (m - 1)
    n_c = o.sum(axis=1)
    n = n_c.sum()
    delta = np.zeros((k, k))
    for c in range(k):
        for d in range(k):
            lo, hi = min(c, d), max(c, d)
            delta[c, d] = (n_c[lo : hi + 1].sum() - (n_c[c] + n_c[d]) / 2) ** 2
    d_obs = (o * delta).sum() / n
    d_exp = (np.outer(n_c, n_c) * delta).sum() / (n * (n - 1))
    return float(1 - d_obs / d_exp) if d_exp > 0 else float("nan")


def alpha_with_ci(units_by_question: dict, strata: dict) -> tuple[float, float, float]:
    """Alpha and a 95% bootstrap interval re-drawing questions within each case."""
    qs = list(units_by_question)
    point = kripp_alpha_ordinal([u for q in qs for u in units_by_question[q]])
    rng = np.random.default_rng(SEED)
    by_case = defaultdict(list)
    for q in qs:
        by_case[strata[q]].append(q)
    boots = []
    for _ in range(CORR_BOOTSTRAP):
        sample = [
            q
            for c, lst in by_case.items()
            for q in rng.choice(len(lst), len(lst)).tolist()
            for q in [lst[q]]
        ]
        a = kripp_alpha_ordinal([u for q in sample for u in units_by_question[q]])
        if not np.isnan(a):
            boots.append(a)
    lo, hi = np.percentile(boots, [2.5, 97.5]) if boots else (np.nan, np.nan)
    return point, float(lo), float(hi)


def icc2(matrix: np.ndarray) -> tuple[float, float]:
    """ICC(2,1) and ICC(2,k): two-way random effects, absolute agreement. matrix = items x raters."""
    n, k = matrix.shape
    grand = matrix.mean()
    row_m, col_m = matrix.mean(axis=1), matrix.mean(axis=0)
    msr = k * ((row_m - grand) ** 2).sum() / (n - 1)
    msc = n * ((col_m - grand) ** 2).sum() / (k - 1)
    sse = ((matrix - row_m[:, None] - col_m[None, :] + grand) ** 2).sum()
    mse = sse / ((n - 1) * (k - 1))
    single = (msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n)
    average = (msr - mse) / (msr + (msc - mse) / n)
    return float(single), float(average)


def weighted_kappa(a: list[int], b: list[int], categories=(1, 2, 3, 4, 5)) -> float:
    """Cohen's kappa with quadratic weights."""
    k = len(categories)
    idx = {c: i for i, c in enumerate(categories)}
    obs = np.zeros((k, k))
    for x, y in zip(a, b):
        obs[idx[x], idx[y]] += 1
    obs /= obs.sum()
    exp = np.outer(obs.sum(axis=1), obs.sum(axis=0))
    w = np.array([[(i - j) ** 2 for j in range(k)] for i in range(k)]) / (k - 1) ** 2
    denom = (w * exp).sum()
    return float(1 - (w * obs).sum() / denom) if denom > 0 else float("nan")


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return float(centre - half), float(centre + half)


# ---------------------------------------------------------------------------
# Agreement statistics
# ---------------------------------------------------------------------------
def pair_agreement(
    metric: np.ndarray, human: np.ndarray, questions: np.ndarray
) -> float:
    """Share of within-question answer pairs, scored differently by humans, that the metric
    orders the same way (a metric tie counts as half)."""
    agree = total = 0.0
    for q in np.unique(questions):
        idx = np.where(questions == q)[0]
        for i, j in combinations(idx, 2):
            dh = human[i] - human[j]
            if abs(dh) < 1e-9:
                continue
            dm = metric[i] - metric[j]
            total += 1
            agree += 1.0 if dm * dh > 0 else (0.5 if abs(dm) < 1e-12 else 0.0)
    return agree / total if total else float("nan")


def corr_set(x: np.ndarray, y: np.ndarray, q: np.ndarray) -> dict:
    return {
        "pearson": stats.pearsonr(x, y)[0],
        "spearman": stats.spearmanr(x, y)[0],
        "kendall": stats.kendalltau(x, y)[0],
        "pair_agreement": pair_agreement(x, y, q),
    }


def corr_with_ci(x, y, q, case_of_q) -> dict:
    """Correlations and pair agreement with 95% intervals; questions re-drawn within each case."""
    x, y, q = np.asarray(x, float), np.asarray(y, float), np.asarray(q)
    point = corr_set(x, y, q)
    uq = list(dict.fromkeys(q.tolist()))
    by_case = defaultdict(list)
    for qq in uq:
        by_case[case_of_q[qq]].append(qq)
    rows_of = {qq: np.where(q == qq)[0] for qq in uq}
    rng = np.random.default_rng(SEED)
    boots = defaultdict(list)
    for _ in range(CORR_BOOTSTRAP):
        idx, labels = [], []
        for lst in by_case.values():
            for n, pick in enumerate(rng.choice(len(lst), len(lst))):
                rows = rows_of[lst[pick]]
                idx.extend(rows)
                labels.extend(
                    [f"{lst[pick]}#{n}"] * len(rows)
                )  # a re-drawn question counts as new
        idx = np.array(idx)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for k, v in corr_set(x[idx], y[idx], np.array(labels)).items():
                if not np.isnan(v):
                    boots[k].append(v)
    out = {}
    for k, v in point.items():
        lo, hi = np.percentile(boots[k], [2.5, 97.5]) if boots[k] else (np.nan, np.nan)
        out[k], out[f"{k}_ci_low"], out[f"{k}_ci_high"] = v, lo, hi
    return out


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
def find_input(arg: str | None) -> Path:
    if arg:
        path = Path(arg)
        if not path.exists():
            sys.exit(f"Not found: {path}")
        return path
    files = sorted(HUMAN_DIR.glob("evaluation-sessions_*.xlsx"))
    if not files:
        sys.exit(f"No evaluation-sessions_*.xlsx in {rel(HUMAN_DIR)}/; use --input")
    return files[-1]


def load_ratings(path: Path) -> list[dict]:
    """One row per rating: case, question, difficulty, rater (R1-R3), condition, position, text,
    correctness, completeness. Names and emails are dropped here."""
    import openpyxl

    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    records = [dict(zip(header, r)) for r in rows[1:] if any(v is not None for v in r)]

    first_seen = {}
    for r in records:
        name = r["evaluator_name"]
        first_seen[name] = min(
            first_seen.get(name, str(r["submitted_at"])), str(r["submitted_at"])
        )
    rater_id = {
        name: f"R{i}"
        for i, name in enumerate(sorted(first_seen, key=first_seen.get), start=1)
    }

    out = []
    for r in records:
        qid = str(r["external_question_id"]).zfill(3)
        for i in range(1, 5):
            cond = r.get(f"answer_{i}_condition")
            if not cond:
                continue
            out.append(
                {
                    "case": r["case"],
                    "question_id": qid,
                    "difficulty": r["difficulty"],
                    "rater": rater_id[r["evaluator_name"]],
                    "condition": cond,
                    "position": i,
                    "text": r[f"answer_{i}_text"] or "",
                    "correctness": int(r[f"answer_{i}_correctness"]),
                    "completeness": int(r[f"answer_{i}_completeness"]),
                }
            )
    return out


def check_design(ratings: list[dict]) -> list[str]:
    """Every question rated once by every rater, with all four conditions."""
    problems = []
    raters = sorted({r["rater"] for r in ratings})
    by_q = defaultdict(list)
    for r in ratings:
        by_q[(r["case"], r["question_id"])].append(r)
    for q, rs in by_q.items():
        for rater in raters:
            conds = sorted(x["condition"] for x in rs if x["rater"] == rater)
            if conds != sorted(ALL_CONDITIONS):
                problems.append(f"{q} {rater}: conditions {conds}")
    return problems


def load_auto(top_k: int, run: int) -> dict:
    """Automatic scores per answer: (case, question, condition) -> row."""
    auto = {}
    for path in sorted(EVAL_DIR.glob(f"*/*_k{top_k}_evaluation.csv")):
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if int(r["run"]) == run:
                    auto[(r["case"], r["question_id"], r["condition"])] = r
    return auto


def load_question_scores(top_k: int) -> list[dict]:
    path = EVAL_DIR / "all_cases" / f"all_cases_k{top_k}_question_scores.csv"
    if not path.exists():
        sys.exit(f"Not found: {rel(path)} (run evaluate_answers.py first)")
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------------
# Part 1: reliability and disagreement
# ---------------------------------------------------------------------------
def reliability(ratings, raters, case_of_q):
    rows = []
    items = defaultdict(dict)  # (q, condition) -> rater -> rating row
    for r in ratings:
        items[((r["case"], r["question_id"]), r["condition"])][r["rater"]] = r

    for crit in CRITERIA:
        for subset in ("all",) + ALL_CONDITIONS:
            units = defaultdict(list)
            for (q, cond), by_rater in items.items():
                if subset in ("all", cond):
                    units[q].append([by_rater[x][crit] for x in raters])
            a, lo, hi = alpha_with_ci(units, case_of_q)
            rows.append(
                {
                    "measure": "krippendorff_alpha_ordinal",
                    "criterion": crit,
                    "subset": subset,
                    "value": a,
                    "ci_low": lo,
                    "ci_high": hi,
                    "n_items": sum(len(v) for v in units.values()),
                }
            )

        matrix = np.array(
            [[by_rater[x][crit] for x in raters] for by_rater in items.values()], float
        )
        single, average = icc2(matrix)
        rows.append(
            {
                "measure": "icc_2_1",
                "criterion": crit,
                "subset": "all",
                "value": single,
                "n_items": len(matrix),
            }
        )
        rows.append(
            {
                "measure": "icc_2_k",
                "criterion": crit,
                "subset": "all",
                "value": average,
                "n_items": len(matrix),
            }
        )

        for a_, b_ in combinations(range(len(raters)), 2):
            rows.append(
                {
                    "measure": "weighted_kappa_quadratic",
                    "criterion": crit,
                    "subset": f"{raters[a_]}-{raters[b_]}",
                    "value": weighted_kappa(
                        matrix[:, a_].astype(int).tolist(),
                        matrix[:, b_].astype(int).tolist(),
                    ),
                    "n_items": len(matrix),
                }
            )
        for i, rater in enumerate(raters):
            others = np.delete(matrix, i, axis=1).mean(axis=1)
            rows.append(
                {
                    "measure": "rater_vs_others_spearman",
                    "criterion": crit,
                    "subset": rater,
                    "value": stats.spearmanr(matrix[:, i], others)[0],
                    "n_items": len(matrix),
                }
            )
            rows.append(
                {
                    "measure": "rater_mean",
                    "criterion": crit,
                    "subset": rater,
                    "value": matrix[:, i].mean(),
                    "n_items": len(matrix),
                }
            )

        # Same-text consistency: one rater, one question, two identical answer texts
        exact = within1 = pairs = 0
        per_rq = defaultdict(list)
        for r in ratings:
            per_rq[(r["rater"], r["case"], r["question_id"])].append(r)
        for rs in per_rq.values():
            for x, y in combinations(rs, 2):
                if norm_text(x["text"]) == norm_text(y["text"]):
                    pairs += 1
                    exact += x[crit] == y[crit]
                    within1 += abs(x[crit] - y[crit]) <= 1
        rows.append(
            {
                "measure": "same_text_exact_share",
                "criterion": crit,
                "subset": "identical answer pairs",
                "value": exact / pairs if pairs else None,
                "n_items": pairs,
            }
        )
        rows.append(
            {
                "measure": "same_text_within1_share",
                "criterion": crit,
                "subset": "identical answer pairs",
                "value": within1 / pairs if pairs else None,
                "n_items": pairs,
            }
        )

        by_pos = defaultdict(list)
        for r in ratings:
            by_pos[r["position"]].append(r[crit])
        for pos in sorted(by_pos):
            rows.append(
                {
                    "measure": "mean_by_position",
                    "criterion": crit,
                    "subset": f"position {pos}",
                    "value": float(np.mean(by_pos[pos])),
                    "n_items": len(by_pos[pos]),
                }
            )
        rows.append(
            {
                "measure": "position_kruskal_p",
                "criterion": crit,
                "subset": "positions 1-4",
                "value": stats.kruskal(*by_pos.values()).pvalue,
                "n_items": len(ratings),
            }
        )

    rows.append(
        {
            "measure": "correctness_completeness_spearman",
            "criterion": "both",
            "subset": "all ratings",
            "value": stats.spearmanr(
                [r["correctness"] for r in ratings],
                [r["completeness"] for r in ratings],
            )[0],
            "n_items": len(ratings),
        }
    )
    rows.append(
        {
            "measure": "correctness_equals_completeness_share",
            "criterion": "both",
            "subset": "all ratings",
            "value": float(
                np.mean([r["correctness"] == r["completeness"] for r in ratings])
            ),
            "n_items": len(ratings),
        }
    )
    return rows


def disagreement(ratings, raters):
    items = defaultdict(dict)
    meta = {}
    for r in ratings:
        key = (r["case"], r["question_id"], r["condition"])
        items[key][r["rater"]] = r
        meta[key] = r["difficulty"]
    out = []
    for (case, qid, cond), by_rater in sorted(items.items()):
        for crit in CRITERIA:
            v = [by_rater[x][crit] for x in raters]
            out.append(
                {
                    "case": case,
                    "question_id": qid,
                    "difficulty": meta[(case, qid, cond)],
                    "condition": cond,
                    "criterion": crit,
                    **{x: by_rater[x][crit] for x in raters},
                    "range": max(v) - min(v),
                    "sd": float(np.std(v, ddof=1)),
                    "median": float(np.median(v)),
                    "mean": float(np.mean(v)),
                    "splits_cutoff": min(v) <= CUT_LOW and max(v) >= CUT_HIGH,
                }
            )
    return out


def disagreement_summary(dis):
    out = []
    for crit in CRITERIA:
        for cond in ("all",) + ALL_CONDITIONS:
            for group in GROUPS:
                rs = [
                    d
                    for d in dis
                    if d["criterion"] == crit
                    and cond in ("all", d["condition"])
                    and in_group(d["difficulty"], group)
                ]
                if not rs:
                    continue
                n = len(rs)
                out.append(
                    {
                        "criterion": crit,
                        "condition": cond,
                        "group": group,
                        "n_answers": n,
                        "range_0": sum(d["range"] == 0 for d in rs) / n,
                        "range_1": sum(d["range"] == 1 for d in rs) / n,
                        "range_2_plus": sum(d["range"] >= 2 for d in rs) / n,
                        "mean_sd": float(np.mean([d["sd"] for d in rs])),
                    }
                )
    return out


# ---------------------------------------------------------------------------
# Question-level means
# ---------------------------------------------------------------------------
def question_means(ratings, raters_keep=None):
    """(case, q) -> {difficulty, condition -> {criterion -> mean over raters}}."""
    acc = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    diff = {}
    for r in ratings:
        if raters_keep and r["rater"] not in raters_keep:
            continue
        q = (r["case"], r["question_id"])
        diff[q] = r["difficulty"]
        for crit in CRITERIA:
            acc[q][r["condition"]][crit].append(r[crit])
    return {
        q: {
            "difficulty": diff[q],
            **{
                c: {crit: float(np.mean(v)) for crit, v in d.items()}
                for c, d in conds.items()
            },
        }
        for q, conds in acc.items()
    }


# ---------------------------------------------------------------------------
# Part 2: PGT verdict
# ---------------------------------------------------------------------------
def pgt_analysis(dis, qmeans, alpha_rows):
    med = defaultdict(dict)
    split = defaultdict(dict)
    for d in dis:
        if d["condition"] == "pgt":
            q = (d["case"], d["question_id"])
            med[q][d["criterion"]] = d["median"]
            split[q][d["criterion"]] = d["splits_cutoff"]
            med[q]["difficulty"] = d["difficulty"]

    questions = []
    for q in sorted(med):
        m = med[q]
        questions.append(
            {
                "case": q[0],
                "question_id": q[1],
                "difficulty": m["difficulty"],
                "median_correctness": m["correctness"],
                "median_completeness": m["completeness"],
                "credible": m["correctness"] >= CREDIBLE_CORRECTNESS
                and m["completeness"] >= CREDIBLE_COMPLETENESS,
                "credible_lenient": m["correctness"] >= CREDIBLE_CORRECTNESS
                and m["completeness"] >= LENIENT_COMPLETENESS,
                "split_correctness": split[q]["correctness"],
                "split_completeness": split[q]["completeness"],
            }
        )

    n = len(questions)
    verdict = {
        "rules": {
            "credible_question": f"median correctness >= {CREDIBLE_CORRECTNESS} and median "
            f"completeness >= {CREDIBLE_COMPLETENESS}",
            "credible_share": CREDIBLE_SHARE,
            "non_inferiority_margin": NI_MARGIN,
            "alpha_minimum": ALPHA_MIN,
        }
    }
    for rule in ("credible", "credible_lenient"):
        k = sum(q[rule] for q in questions)
        lo, hi = wilson(k, n)
        verdict[f"share_{rule}"] = {
            "credible": k,
            "questions": n,
            "share": r4(k / n),
            "ci_low": r4(lo),
            "ci_high": r4(hi),
            "by_difficulty": {
                g: f"{sum(q[rule] for q in questions if q['difficulty'] == g)}/"
                f"{sum(q['difficulty'] == g for q in questions)}"
                for g in DIFFICULTIES
            },
        }
    verdict["splits_across_cutoff"] = {
        c: f"{sum(q[f'split_{c}'] for q in questions)}/{n}" for c in CRITERIA
    }

    # Non-inferiority: PGT minus each generated condition, per question
    ni = []
    for crit in CRITERIA:
        for cond in GENERATED:
            qs = sorted(qmeans)
            diffs = np.array(
                [qmeans[q]["pgt"][crit] - qmeans[q][cond][crit] for q in qs]
            )
            strata = np.array([q[0] for q in qs])
            lo, hi = bootstrap_ci(diffs, strata)
            ni.append(
                {
                    "criterion": crit,
                    "comparison": f"pgt vs {cond}",
                    "n": len(qs),
                    "mean_diff": r4(diffs.mean()),
                    "ci_low": r4(lo),
                    "ci_high": r4(hi),
                    "non_inferior": lo > -NI_MARGIN,
                }
            )
    verdict["non_inferiority"] = ni

    alphas = {
        r["criterion"]: r
        for r in alpha_rows
        if r["measure"] == "krippendorff_alpha_ordinal" and r["subset"] == "pgt"
    }
    verdict["alpha_pgt"] = {
        c: {
            "alpha": r4(alphas[c]["value"]),
            "ci_low": r4(alphas[c]["ci_low"]),
            "ci_high": r4(alphas[c]["ci_high"]),
        }
        for c in CRITERIA
    }

    c1 = verdict["share_credible"]["share"] >= CREDIBLE_SHARE
    c2 = all(x["non_inferior"] for x in ni)
    c3 = all(alphas[c]["value"] >= ALPHA_MIN for c in CRITERIA)
    verdict["conditions_met"] = {
        "1_credible_share": c1,
        "2_non_inferior": c2,
        "3_rater_agreement": c3,
    }
    verdict["outcome"] = (
        "no verdict possible (rater agreement too low)"
        if not c3
        else "credible" if c1 and c2 else "partly credible"
    )
    return questions, verdict


# ---------------------------------------------------------------------------
# Part 3: human comparison of conditions
# ---------------------------------------------------------------------------
def human_comparisons(qmeans, exclude=frozenset(), scope="main"):
    out = []
    for crit in CRITERIA:
        family = []
        for x, y in COMPARISONS:
            for group in GROUPS:
                qs = sorted(
                    q
                    for q in qmeans
                    if q not in exclude and in_group(qmeans[q]["difficulty"], group)
                )
                if len(qs) < 2:
                    continue
                diffs = np.array([qmeans[q][x][crit] - qmeans[q][y][crit] for q in qs])
                strata = np.array([q[0] for q in qs])
                lo, hi = bootstrap_ci(diffs, strata)
                t_p = (
                    stats.ttest_rel(
                        [qmeans[q][x][crit] for q in qs],
                        [qmeans[q][y][crit] for q in qs],
                    ).pvalue
                    if np.any(diffs != 0)
                    else 1.0
                )
                family.append(
                    {
                        "scope": scope,
                        "criterion": crit,
                        "comparison": f"{x} vs {y}",
                        "group": group,
                        "n": len(qs),
                        "mean_diff": r4(diffs.mean()),
                        "ci_low": r4(lo),
                        "ci_high": r4(hi),
                        "x_better": int((diffs > 0).sum()),
                        "y_better": int((diffs < 0).sum()),
                        "ties": int((diffs == 0).sum()),
                        "permutation_p": permutation_p(diffs),
                        "ttest_p": float(t_p),
                    }
                )
        for key, adj_key, sig_key in (
            ("permutation_p", "holm_p", "significant"),
            ("ttest_p", "ttest_holm_p", "ttest_significant"),
        ):
            adjusted = holm([r[key] for r in family])
            for r, a in zip(family, adjusted):
                r[adj_key], r[sig_key] = sig3(a), a < ALPHA
        for r in family:
            r["permutation_p"], r["ttest_p"] = sig3(r["permutation_p"]), sig3(
                r["ttest_p"]
            )
        out += family
    return out


def ordinal_model(ratings):
    """Ordinal logistic model of generated-answer ratings with condition, rater and question
    as fixed effects. Questions whose ratings are all equal carry no information and are left out.
    """
    from statsmodels.miscmodels.ordinal_model import OrderedModel

    out = []
    for crit in CRITERIA:
        rs = [r for r in ratings if r["condition"] in GENERATED]
        by_q = defaultdict(set)
        for r in rs:
            by_q[(r["case"], r["question_id"])].add(r[crit])
        informative = sorted(q for q, v in by_q.items() if len(v) > 1)
        rs = [r for r in rs if (r["case"], r["question_id"]) in informative]
        raters = sorted({r["rater"] for r in rs})
        cols = (
            ["one_hop", "two_hop"]
            + raters[1:]
            + [f"q{i}" for i in range(1, len(informative))]
        )
        X = np.zeros((len(rs), len(cols)))
        for i, r in enumerate(rs):
            if r["condition"] != "baseline":
                X[i, cols.index(r["condition"])] = 1
            if r["rater"] != raters[0]:
                X[i, cols.index(r["rater"])] = 1
            qi = informative.index((r["case"], r["question_id"]))
            if qi > 0:
                X[i, cols.index(f"q{qi}")] = 1
        y = np.array([r[crit] for r in rs])
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                res = OrderedModel(y, X, distr="logit").fit(
                    method="bfgs", maxiter=5000, disp=False
                )
            params, cov = np.asarray(res.params), np.asarray(res.cov_params())
            converged = bool(res.mle_retvals.get("converged", True))
            for name, vec in (
                ("one_hop vs baseline", [1, 0]),
                ("two_hop vs baseline", [0, 1]),
                ("two_hop vs one_hop", [-1, 1]),
            ):
                w = np.zeros(len(params))
                w[0], w[1] = vec
                est = float(w @ params)
                se = float(np.sqrt(w @ cov @ w))
                p = 2 * stats.norm.sf(abs(est / se)) if se > 0 else np.nan
                out.append(
                    {
                        "criterion": crit,
                        "comparison": name,
                        "log_odds": r4(est),
                        "ci_low": r4(est - 1.96 * se),
                        "ci_high": r4(est + 1.96 * se),
                        "odds_ratio": r4(np.exp(est)),
                        "p": sig3(p),
                        "converged": converged,
                        "questions_used": len(informative),
                        "ratings_used": len(rs),
                    }
                )
        except Exception as e:  # report, do not stop the analysis
            out.append(
                {"criterion": crit, "comparison": "model failed", "error": str(e)[:200]}
            )
    return out


# ---------------------------------------------------------------------------
# Part 4: human vs automatic agreement
# ---------------------------------------------------------------------------
def agreement_table(
    answers, raters, case_of_q, metrics=METRICS, scope="main", with_ceiling=True
):
    """answers: list of dicts with case, question_id, condition, rater scores, metrics."""
    out = []
    q = np.array([f"{a['case']}|{a['question_id']}" for a in answers])
    cq = {f"{a['case']}|{a['question_id']}": a["case"] for a in answers}
    for crit in CRITERIA:
        human = np.array([np.mean([a[f"{r}_{crit}"] for r in raters]) for a in answers])
        for m in metrics:
            x = np.array([a[m] for a in answers], float)
            res = corr_with_ci(x, human, q, cq)
            out.append(
                {
                    "scope": scope,
                    "criterion": crit,
                    "measure": m,
                    "n_answers": len(answers),
                    **res,
                }
            )
        if with_ceiling:
            per_rater = []
            for i, r in enumerate(raters):
                own = np.array([a[f"{r}_{crit}"] for a in answers], float)
                others = np.array(
                    [
                        np.mean([a[f"{o}_{crit}"] for o in raters if o != r])
                        for a in answers
                    ]
                )
                per_rater.append(corr_set(own, others, q))
            ceiling = {
                k: float(np.mean([p[k] for p in per_rater])) for k in per_rater[0]
            }
            out.append(
                {
                    "scope": scope,
                    "criterion": crit,
                    "measure": "human ceiling (rater vs other two)",
                    "n_answers": len(answers),
                    **ceiling,
                    **{
                        f"{k}_min": float(min(p[k] for p in per_rater))
                        for k in per_rater[0]
                    },
                }
            )
    return out


# ---------------------------------------------------------------------------
# Part 5: sensitivity
# ---------------------------------------------------------------------------
def auto_tests(
    qscores, exclude_case=None, questions=None, metric="bertscore_f1", tests=True
):
    """The 9 automatic tests (permutation + Holm, t-test + Holm), optionally without one case or
    restricted to a set of (case, question) pairs."""
    by = {(r["case"], r["question_id"], r["condition"]): r for r in qscores}
    diff = {(r["case"], r["question_id"]): r["difficulty"] for r in qscores}
    out = []
    for x, y in COMPARISONS:
        for group in GROUPS:
            qs = sorted(
                k
                for k in diff
                if k[0] != exclude_case
                and in_group(diff[k], group)
                and (questions is None or k in questions)
                and (k[0], k[1], x) in by
                and (k[0], k[1], y) in by
            )
            if len(qs) < 2:
                continue
            a = np.array([float(by[(c, q, x)][metric]) for c, q in qs])
            b = np.array([float(by[(c, q, y)][metric]) for c, q in qs])
            d = a - b
            lo, hi = bootstrap_ci(d, np.array([c for c, _ in qs]))
            row = {
                "comparison": f"{x} vs {y}",
                "group": group,
                "n": len(qs),
                "mean_diff": r4(d.mean()),
                "ci_low": r4(lo),
                "ci_high": r4(hi),
            }
            if tests:
                row["permutation_p"] = permutation_p(d)
                row["ttest_p"] = (
                    float(stats.ttest_rel(a, b).pvalue) if np.any(d != 0) else 1.0
                )
            out.append(row)
    if tests:
        for key, adj, sig in (
            ("permutation_p", "holm_p", "significant"),
            ("ttest_p", "ttest_holm_p", "ttest_significant"),
        ):
            for r, p in zip(out, holm([r[key] for r in out])):
                r[adj], r[sig] = sig3(p), p < ALPHA
        for r in out:
            r["permutation_p"], r["ttest_p"] = sig3(r["permutation_p"]), sig3(
                r["ttest_p"]
            )
    return out


def length_analysis(auto_all, human_answers, raters):
    """Answer length per condition, its relation to the metrics and human scores, and the KG
    effect on BERTScore adjusted for the change in length."""
    words = defaultdict(dict)
    metric = defaultdict(dict)
    diff = {}
    for (case, q, cond), r in auto_all.items():
        words[(case, q)][cond] = len(r["answer"].split())
        metric[(case, q)][cond] = r
        diff[(case, q)] = r["difficulty"]
    qs = sorted(k for k in words if all(c in words[k] for c in GENERATED))
    strata = np.array([k[0] for k in qs])

    rows = []
    for cond in GENERATED:
        v = np.array([words[k][cond] for k in qs], float)
        lo, hi = bootstrap_ci(v, strata)
        rows.append(
            {
                "analysis": "mean words",
                "condition": cond,
                "n": len(qs),
                "value": v.mean(),
                "ci_low": lo,
                "ci_high": hi,
            }
        )
    for x, y in COMPARISONS:
        d = np.array([words[k][x] - words[k][y] for k in qs], float)
        lo, hi = bootstrap_ci(d, strata)
        rows.append(
            {
                "analysis": "difference in words",
                "condition": f"{x} vs {y}",
                "n": len(qs),
                "value": d.mean(),
                "ci_low": lo,
                "ci_high": hi,
            }
        )

    # Length vs metrics, all generated answers of all questions (Spearman)
    L = np.array([words[k][c] for k in qs for c in GENERATED], float)
    for m in ("bertscore_precision", "bertscore_recall", "bertscore_f1"):
        v = np.array([float(metric[k][c][m]) for k in qs for c in GENERATED])
        rows.append(
            {
                "analysis": f"spearman(words, {m})",
                "condition": "all generated",
                "n": len(L),
                "value": stats.spearmanr(L, v)[0],
            }
        )
    # Length vs human scores, rated answers
    Lh = np.array([len(a["text"].split()) for a in human_answers], float)
    for crit in CRITERIA:
        h = np.array(
            [np.mean([a[f"{r}_{crit}"] for r in raters]) for a in human_answers]
        )
        rows.append(
            {
                "analysis": f"spearman(words, human {crit})",
                "condition": "rated generated",
                "n": len(Lh),
                "value": stats.spearmanr(Lh, h)[0],
            }
        )

    # Length-adjusted effect: per-question metric difference = a + b * word difference;
    # a = the effect at equal length; 95% interval by bootstrap re-drawing questions within cases
    rng = np.random.default_rng(SEED)
    by_case = defaultdict(list)
    for i, k in enumerate(qs):
        by_case[k[0]].append(i)
    for x, y in (("one_hop", "baseline"), ("two_hop", "baseline")):
        dl = np.array([words[k][x] - words[k][y] for k in qs], float)
        for m in ("bertscore_precision", "bertscore_f1"):
            dm = np.array([float(metric[k][x][m]) - float(metric[k][y][m]) for k in qs])
            fit = lambda idx: np.polyfit(dl[idx], dm[idx], 1)  # [slope, intercept]
            slope, intercept = fit(np.arange(len(qs)))
            boots = []
            for _ in range(CORR_BOOTSTRAP):
                idx = np.concatenate([rng.choice(v, len(v)) for v in by_case.values()])
                if np.ptp(dl[idx]) > 0:
                    boots.append(fit(idx))
            boots = np.array(boots)
            rows.append(
                {
                    "analysis": f"{m} effect, unadjusted",
                    "condition": f"{x} vs {y}",
                    "n": len(qs),
                    "value": dm.mean(),
                    "ci_low": None,
                    "ci_high": None,
                }
            )
            rows.append(
                {
                    "analysis": f"{m} effect at equal length (intercept)",
                    "condition": f"{x} vs {y}",
                    "n": len(qs),
                    "value": intercept,
                    "ci_low": np.percentile(boots[:, 1], 2.5),
                    "ci_high": np.percentile(boots[:, 1], 97.5),
                }
            )
            rows.append(
                {
                    "analysis": f"{m} change per extra word (slope)",
                    "condition": f"{x} vs {y}",
                    "n": len(qs),
                    "value": slope,
                    "ci_low": np.percentile(boots[:, 0], 2.5),
                    "ci_high": np.percentile(boots[:, 0], 97.5),
                }
            )
    return rows


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def report(rel_rows, dis_sum, pgt_q, verdict, comps, ordm, agree, sens, design) -> str:
    P = [f"# Human evaluation analysis", f"Plan: {PLAN}. {design}"]

    get = lambda measure, crit, subset: next(
        (
            r
            for r in rel_rows
            if r["measure"] == measure
            and r["criterion"] == crit
            and r["subset"] == subset
        ),
        None,
    )
    P.append("## 1. Rater reliability")
    rows = []
    for crit in CRITERIA:
        for subset in ("all",) + ALL_CONDITIONS:
            r = get("krippendorff_alpha_ordinal", crit, subset)
            rows.append(
                [
                    crit,
                    subset,
                    r["n_items"],
                    fmt_ci(r["value"], r["ci_low"], r["ci_high"], signed=False),
                ]
            )
    P.append(md_table(["Criterion", "Answers", "n", "Krippendorff's α [95% CI]"], rows))
    rows = []
    for crit in CRITERIA:
        rows.append(
            [
                crit,
                f"{get('icc_2_1', crit, 'all')['value']:.3f}",
                f"{get('icc_2_k', crit, 'all')['value']:.3f}",
            ]
            + [
                f"{r['value']:.3f}"
                for r in rel_rows
                if r["measure"] == "weighted_kappa_quadratic" and r["criterion"] == crit
            ]
            + [
                f"{r['value']:.3f}"
                for r in rel_rows
                if r["measure"] == "rater_vs_others_spearman" and r["criterion"] == crit
            ]
            + [
                f"{r['value']:.2f}"
                for r in rel_rows
                if r["measure"] == "rater_mean" and r["criterion"] == crit
            ]
        )
    raters = [
        r["subset"]
        for r in rel_rows
        if r["measure"] == "rater_mean" and r["criterion"] == CRITERIA[0]
    ]
    kap = [
        r["subset"]
        for r in rel_rows
        if r["measure"] == "weighted_kappa_quadratic" and r["criterion"] == CRITERIA[0]
    ]
    P.append(
        md_table(
            ["Criterion", "ICC(2,1)", "ICC(2,k)"]
            + [f"κ {k}" for k in kap]
            + [f"{r} vs others ρ" for r in raters]
            + [f"{r} mean" for r in raters],
            rows,
        )
    )
    rows = []
    for crit in CRITERIA:
        ex, w1 = get("same_text_exact_share", crit, "identical answer pairs"), get(
            "same_text_within1_share", crit, "identical answer pairs"
        )
        pos = [
            f"{r['value']:.2f}"
            for r in rel_rows
            if r["measure"] == "mean_by_position" and r["criterion"] == crit
        ]
        kp = get("position_kruskal_p", crit, "positions 1-4")
        rows.append(
            [
                crit,
                ex["n_items"],
                f"{ex['value']:.0%}" if ex["value"] is not None else "–",
                f"{w1['value']:.0%}" if w1["value"] is not None else "–",
                " / ".join(pos),
                sig3(kp["value"]),
            ]
        )
    P.append(
        md_table(
            [
                "Criterion",
                "Identical-text pairs",
                "Same score",
                "Within 1",
                "Mean by position 1/2/3/4",
                "Position p (Kruskal–Wallis)",
            ],
            rows,
        )
    )
    cc = get("correctness_completeness_spearman", "both", "all ratings")["value"]
    ce = get("correctness_equals_completeness_share", "both", "all ratings")["value"]
    P.append(
        md_table(
            [
                "Correctness–completeness Spearman ρ",
                "Share of answers with equal scores",
            ],
            [[f"{cc:.3f}", f"{ce:.0%}"]],
        )
    )

    P.append("## 2. Disagreement per answer")
    P.append(
        md_table(
            ["Criterion", "Answers", "n", "Range 0", "Range 1", "Range ≥2", "Mean SD"],
            [
                [
                    d["criterion"],
                    d["condition"],
                    d["n_answers"],
                    f"{d['range_0']:.0%}",
                    f"{d['range_1']:.0%}",
                    f"{d['range_2_plus']:.0%}",
                    f"{d['mean_sd']:.2f}",
                ]
                for d in dis_sum
                if d["group"] == "overall"
            ],
        )
    )

    P.append("## 3. PGT credibility verdict")
    s, sl = verdict["share_credible"], verdict["share_credible_lenient"]
    P.append(
        md_table(
            ["Rule", "Credible", "Share [95% CI]", "General-audience", "Legal-expert"],
            [
                [
                    "main (correctness ≥ 4, completeness ≥ 4)",
                    f"{s['credible']}/{s['questions']}",
                    fmt_ci(s["share"], s["ci_low"], s["ci_high"], signed=False),
                    s["by_difficulty"]["general-audience"],
                    s["by_difficulty"]["legal-expert"],
                ],
                [
                    "lenient (completeness ≥ 3)",
                    f"{sl['credible']}/{sl['questions']}",
                    fmt_ci(sl["share"], sl["ci_low"], sl["ci_high"], signed=False),
                    sl["by_difficulty"]["general-audience"],
                    sl["by_difficulty"]["legal-expert"],
                ],
            ],
        )
    )
    P.append(
        md_table(
            [
                "Criterion",
                "Comparison",
                "Mean difference [95% CI]",
                f"Non-inferior (lower > −{NI_MARGIN})",
            ],
            [
                [
                    r["criterion"],
                    r["comparison"],
                    fmt_ci(r["mean_diff"], r["ci_low"], r["ci_high"]),
                    "yes" if r["non_inferior"] else "no",
                ]
                for r in verdict["non_inferiority"]
            ],
        )
    )
    a = verdict["alpha_pgt"]
    P.append(
        md_table(
            ["Condition", "Result", "Met"],
            [
                [
                    "1. Credible share ≥ 80%",
                    f"{s['share']:.0%}",
                    "yes" if verdict["conditions_met"]["1_credible_share"] else "no",
                ],
                [
                    "2. Non-inferior to every condition",
                    f"{sum(r['non_inferior'] for r in verdict['non_inferiority'])}/6",
                    "yes" if verdict["conditions_met"]["2_non_inferior"] else "no",
                ],
                [
                    "3. α on PGT ≥ 0.667",
                    ", ".join(f"{c} {a[c]['alpha']:.3f}" for c in CRITERIA),
                    "yes" if verdict["conditions_met"]["3_rater_agreement"] else "no",
                ],
                [
                    "Ratings split across 3/4",
                    ", ".join(
                        f"{c} {v}" for c, v in verdict["splits_across_cutoff"].items()
                    ),
                    "",
                ],
                ["**Outcome**", f"**{verdict['outcome']}**", ""],
            ],
        )
    )
    weak = [
        f"{q['case']} {q['question_id']} (corr {q['median_correctness']:.0f}, comp {q['median_completeness']:.0f})"
        for q in pgt_q
        if not q["credible"]
    ]
    P.append(
        "Questions with a non-credible PGT: " + ("; ".join(weak) if weak else "none")
    )

    P.append("## 4. Human comparison of conditions")
    for crit in CRITERIA:
        P.append(f"**{crit}** (Holm family of 9)")
        P.append(
            md_table(
                [
                    "Comparison",
                    "Group",
                    "n",
                    "Difference [95% CI]",
                    "Wins / losses / ties",
                    "p",
                    "Holm p",
                    "Significant",
                ],
                [
                    [
                        r["comparison"],
                        r["group"],
                        r["n"],
                        fmt_ci(r["mean_diff"], r["ci_low"], r["ci_high"]),
                        f"{r['x_better']} / {r['y_better']} / {r['ties']}",
                        p_text(r["permutation_p"]),
                        r["holm_p"],
                        "yes" if r["significant"] else "no",
                    ]
                    for r in comps
                    if r["scope"] == "main" and r["criterion"] == crit
                ],
            )
        )
    P.append("**Ordinal logistic model (check)**")
    P.append(
        md_table(
            [
                "Criterion",
                "Comparison",
                "Log-odds [95% CI]",
                "Odds ratio",
                "p",
                "Questions used",
                "Converged",
            ],
            [
                [
                    r["criterion"],
                    r["comparison"],
                    fmt_ci(r.get("log_odds"), r.get("ci_low"), r.get("ci_high")),
                    r.get("odds_ratio"),
                    r.get("p"),
                    r.get("questions_used"),
                    r.get("converged"),
                ]
                for r in ordm
            ],
        )
    )

    P.append("## 5. Agreement between human and automatic evaluation")
    for crit in CRITERIA:
        n_ans = next(
            r["n_answers"]
            for r in agree
            if r["scope"] == "main" and r["criterion"] == crit
        )
        P.append(f"**{crit}** ({n_ans} generated answers; intervals re-draw questions)")
        P.append(
            md_table(
                [
                    "Metric",
                    "Pearson r",
                    "Spearman ρ",
                    "Kendall τ-b",
                    "Within-question pair agreement",
                ],
                [
                    [r["measure"]]
                    + [
                        (
                            fmt_ci(
                                r[k],
                                r.get(f"{k}_ci_low"),
                                r.get(f"{k}_ci_high"),
                                signed=False,
                            )
                            if f"{k}_ci_low" in r
                            else f"{r[k]:.3f} (lowest rater {r[f'{k}_min']:.3f})"
                        )
                        for k in ("pearson", "spearman", "kendall", "pair_agreement")
                    ]
                    for r in agree
                    if r["scope"] == "main" and r["criterion"] == crit
                ],
            )
        )

    P.append("## 6. Sensitivity and confound checks")
    P.append("**t-test instead of permutation test: human tests**")
    P.append(
        md_table(
            [
                "Criterion",
                "Comparison",
                "Group",
                "Permutation Holm p",
                "t-test Holm p",
                "Same call",
            ],
            [
                [
                    r["criterion"],
                    r["comparison"],
                    r["group"],
                    r["holm_p"],
                    r["ttest_holm_p"],
                    "yes" if r["significant"] == r["ttest_significant"] else "**no**",
                ]
                for r in comps
                if r["scope"] == "main"
            ],
        )
    )
    P.append(
        "**t-test instead of permutation test: automatic tests (BERTScore F1, all questions)**"
    )
    P.append(
        md_table(
            [
                "Comparison",
                "Group",
                "Difference [95% CI]",
                "Permutation Holm p",
                "t-test Holm p",
                "Same call",
            ],
            [
                [
                    r["comparison"],
                    r["group"],
                    fmt_ci(r["mean_diff"], r["ci_low"], r["ci_high"]),
                    r["holm_p"],
                    r["ttest_holm_p"],
                    "yes" if r["significant"] == r["ttest_significant"] else "**no**",
                ]
                for r in sens["auto_ttest"]
            ],
        )
    )

    P.append(
        "**Leave one case out (automatic, BERTScore F1, Holm p of the 6 tests against baseline)**"
    )
    keys = [
        (x, g) for x in ("one_hop vs baseline", "two_hop vs baseline") for g in GROUPS
    ]
    loco = defaultdict(dict)
    for r in sens["loco"]:
        loco[r["left_out"]][(r["comparison"], r["group"])] = r
    P.append(
        md_table(
            ["Left out"] + [f"{x.split()[0]} {g}" for x, g in keys],
            [
                [case]
                + [
                    (
                        f"{d[k]['holm_p']}{' *' if d[k]['significant'] else ''}"
                        if k in d
                        else "–"
                    )
                    for k in keys
                ]
                for case, d in loco.items()
            ],
        )
    )
    P.append("\\* significant (Holm p < 0.05)")

    P.append(
        "**Credible-PGT questions only: automatic KG effect (BERTScore F1) on the rated questions**"
    )
    P.append(
        md_table(
            [
                "Question set",
                "n",
                "one_hop vs baseline",
                "two_hop vs baseline",
                "two_hop vs one_hop",
            ],
            [
                [label, rows[0]["n"]]
                + [fmt_ci(r["mean_diff"], r["ci_low"], r["ci_high"]) for r in rows]
                for label, rows in sens["credible_effect"].items()
            ],
        )
    )
    P.append(
        "**Credible-PGT questions only: human–automatic agreement (Spearman ρ, pair agreement)**"
    )
    P.append(
        md_table(
            [
                "Question set",
                "Criterion",
                "Metric",
                "Spearman ρ [95% CI]",
                "Pair agreement [95% CI]",
            ],
            [
                [
                    r["scope"],
                    r["criterion"],
                    r["measure"],
                    fmt_ci(
                        r["spearman"],
                        r["spearman_ci_low"],
                        r["spearman_ci_high"],
                        signed=False,
                    ),
                    fmt_ci(
                        r["pair_agreement"],
                        r["pair_agreement_ci_low"],
                        r["pair_agreement_ci_high"],
                        signed=False,
                    ),
                ]
                for r in sens["credible_agreement"]
            ],
        )
    )

    P.append(
        f"**Without questions whose answers mention the knowledge graph ({sens['kg_mention_questions']})**"
    )
    P.append(
        md_table(
            [
                "Criterion",
                "Comparison",
                "Group",
                "n",
                "Difference [95% CI]",
                "Holm p",
                "Significant",
                "Main result significant",
            ],
            [
                [
                    r["criterion"],
                    r["comparison"],
                    r["group"],
                    r["n"],
                    fmt_ci(r["mean_diff"], r["ci_low"], r["ci_high"]),
                    r["holm_p"],
                    "yes" if r["significant"] else "no",
                    (
                        "yes"
                        if next(
                            m
                            for m in comps
                            if m["scope"] == "main"
                            and m["criterion"] == r["criterion"]
                            and m["comparison"] == r["comparison"]
                            and m["group"] == r["group"]
                        )["significant"]
                        else "no"
                    ),
                ]
                for r in sens["no_kg_mention"]
            ],
        )
    )

    P.append("**Answer length**")
    P.append(
        md_table(
            ["Analysis", "Condition", "n", "Value [95% CI]"],
            [
                [
                    r["analysis"],
                    r["condition"],
                    r["n"],
                    (
                        fmt_ci(
                            r["value"],
                            r["ci_low"],
                            r["ci_high"],
                            signed=(
                                "difference" in r["analysis"]
                                or "effect" in r["analysis"]
                                or "slope" in r["analysis"]
                            ),
                        )
                        if r.get("ci_low") is not None
                        else f"{r['value']:.3f}"
                    ),
                ]
                for r in sens["length"]
            ],
        )
    )

    P.append("**Rater-based checks**")
    if sens["rater_checks"]:
        P.append(
            md_table(
                [
                    "Check",
                    "Criterion",
                    "Comparison",
                    "Group",
                    "n",
                    "Difference [95% CI]",
                    "Holm p",
                    "Significant",
                ],
                [
                    [
                        r["scope"],
                        r["criterion"],
                        r["comparison"],
                        r["group"],
                        r["n"],
                        fmt_ci(r["mean_diff"], r["ci_low"], r["ci_high"]),
                        r["holm_p"],
                        "yes" if r["significant"] else "no",
                    ]
                    for r in sens["rater_checks"]
                ],
            )
        )
    P.append(sens["rater_checks_note"])
    return "\n\n".join(P) + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def positive_int(v: str) -> int:
    n = int(v)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def main():
    p = argparse.ArgumentParser(
        description="Human evaluation analysis and soundness checks."
    )
    p.add_argument(
        "--input",
        help="ratings workbook (default: newest outputs/human_eval_results/evaluation-sessions_*.xlsx)",
    )
    p.add_argument("--top-k", type=positive_int, default=10)
    p.add_argument(
        "--run",
        type=positive_int,
        default=1,
        help="generation run the rated answers came from",
    )
    args = p.parse_args()

    xlsx = find_input(args.input)
    ratings = load_ratings(xlsx)
    raters = sorted({r["rater"] for r in ratings})
    problems = check_design(ratings)
    if problems:
        sys.exit(
            "The ratings do not follow the design (every rater, every question, four answers):\n  "
            + "\n  ".join(problems[:20])
        )
    case_of_q = {(r["case"], r["question_id"]): r["case"] for r in ratings}
    n_q = len(case_of_q)
    print(
        f"{rel(xlsx)}: {len(ratings)} ratings, {len(raters)} raters, {n_q} questions, "
        f"{len(set(case_of_q.values()))} cases"
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(OUTPUT_DIR / "ratings_long.csv", ratings)

    # Part 1
    rel_rows = reliability(ratings, raters, case_of_q)
    dis = disagreement(ratings, raters)
    dis_sum = disagreement_summary(dis)
    write_csv(OUTPUT_DIR / "reliability.csv", rel_rows)
    write_csv(OUTPUT_DIR / "disagreement_per_answer.csv", dis)
    write_csv(OUTPUT_DIR / "disagreement_summary.csv", dis_sum)
    alpha_all = {
        r["criterion"]: r["value"]
        for r in rel_rows
        if r["measure"] == "krippendorff_alpha_ordinal" and r["subset"] == "all"
    }
    print(
        "  alpha (all answers): "
        + ", ".join(f"{c} {alpha_all[c]:.3f}" for c in CRITERIA)
    )

    # Part 2
    qmeans = question_means(ratings)
    pgt_q, verdict = pgt_analysis(dis, qmeans, rel_rows)
    write_csv(OUTPUT_DIR / "pgt_questions.csv", pgt_q)
    (OUTPUT_DIR / "pgt_verdict.json").write_text(
        json.dumps(verdict, indent=2), encoding="utf-8"
    )
    print(f"  PGT: {verdict['outcome']}")

    # Part 3
    comps = human_comparisons(qmeans)
    ordm = ordinal_model(ratings)
    write_csv(OUTPUT_DIR / "ordinal_model.csv", ordm)

    # Part 4: rated generated answers matched to their automatic scores
    auto = load_auto(args.top_k, args.run)
    per_answer = defaultdict(dict)
    for r in ratings:
        if r["condition"] in GENERATED:
            key = (r["case"], r["question_id"], r["condition"])
            per_answer[key].update(
                {
                    "case": r["case"],
                    "question_id": r["question_id"],
                    "condition": r["condition"],
                    "difficulty": r["difficulty"],
                    "text": r["text"],
                    f"{r['rater']}_correctness": r["correctness"],
                    f"{r['rater']}_completeness": r["completeness"],
                }
            )
    answers, mismatched, missing = [], [], []
    for key, a in sorted(per_answer.items()):
        row = auto.get(key)
        if row is None:
            missing.append(key)
        elif norm_text(row["answer"]) != norm_text(a["text"]):
            mismatched.append(key)
        else:
            answers.append({**a, **{m: float(row[m]) for m in METRICS}})
    if missing or mismatched:
        print(
            f"  warning: {len(missing)} rated answers without automatic scores, "
            f"{len(mismatched)} with different text; left out of the agreement analysis"
        )
    agree = agreement_table(answers, raters, case_of_q)
    write_csv(OUTPUT_DIR / "human_auto_agreement.csv", agree)

    # Part 5: sensitivity
    sens = {}
    qscores = load_question_scores(args.top_k)
    sens["auto_ttest"] = auto_tests(qscores)
    write_csv(OUTPUT_DIR / "sensitivity_auto_ttest.csv", sens["auto_ttest"])

    sens["loco"] = [
        {"left_out": c, **r}
        for c in sorted({r["case"] for r in qscores})
        for r in auto_tests(qscores, exclude_case=c)
    ]
    write_csv(OUTPUT_DIR / "sensitivity_leave_one_case_out.csv", sens["loco"])

    rated = set(qmeans)
    credible = {(q["case"], q["question_id"]) for q in pgt_q if q["credible"]}
    lenient = {(q["case"], q["question_id"]) for q in pgt_q if q["credible_lenient"]}
    sens["credible_effect"] = {}
    n_all = len({(r["case"], r["question_id"]) for r in qscores})
    for label, qset in (
        (f"all questions ({n_all})", None),
        (f"rated questions ({len(rated)})", rated),
        (f"credible PGT, main rule ({len(credible)})", credible),
        (f"credible PGT, lenient rule ({len(lenient)})", lenient),
    ):
        rows = [
            r
            for r in auto_tests(qscores, questions=qset, tests=False)
            if r["group"] == "overall"
        ]
        if len(rows) == len(COMPARISONS):
            sens["credible_effect"][label] = rows
    write_csv(
        OUTPUT_DIR / "sensitivity_credible_pgt_effect.csv",
        [
            {"question_set": k, **r}
            for k, rows in sens["credible_effect"].items()
            for r in rows
        ],
    )
    key_metrics = ("bertscore_f1", "bertscore_precision", "bertscore_recall")
    sens["credible_agreement"] = []
    for label, qset in (
        ("all rated", rated),
        ("credible PGT, main rule", credible),
        ("credible PGT, lenient rule", lenient),
    ):
        sub = [a for a in answers if (a["case"], a["question_id"]) in qset]
        if len({(a["case"], a["question_id"]) for a in sub}) >= 5:
            sens["credible_agreement"] += agreement_table(
                sub, raters, case_of_q, key_metrics, label, with_ceiling=False
            )
    write_csv(
        OUTPUT_DIR / "sensitivity_credible_pgt_agreement.csv",
        sens["credible_agreement"],
    )

    kg_q = sorted(
        {
            (r["case"], r["question_id"])
            for r in ratings
            if r["condition"] in GENERATED and KG_MENTION.search(r["text"])
        }
    )
    sens["kg_mention_questions"] = f"{len(kg_q)} questions"
    sens["no_kg_mention"] = human_comparisons(
        qmeans, exclude=frozenset(kg_q), scope="without KG-mentioning questions"
    )
    write_csv(OUTPUT_DIR / "sensitivity_without_kg_mentions.csv", sens["no_kg_mention"])

    auto_all = {k: v for k, v in auto.items() if k[2] in GENERATED}
    sens["length"] = length_analysis(auto_all, answers, raters)
    write_csv(OUTPUT_DIR / "sensitivity_answer_length.csv", sens["length"])

    # Rater-based checks, only for a criterion whose alpha is below the minimum
    sens["rater_checks"], notes = [], []
    for crit in CRITERIA:
        if alpha_all[crit] >= ALPHA_MIN:
            notes.append(
                f"{crit}: not triggered (α = {alpha_all[crit]:.3f} ≥ {ALPHA_MIN})"
            )
            continue
        high = frozenset(
            (d["case"], d["question_id"])
            for d in dis
            if d["criterion"] == crit
            and d["condition"] in GENERATED
            and d["range"] >= 2
        )
        sens["rater_checks"] += [
            r
            for r in human_comparisons(
                qmeans, exclude=high, scope="without range ≥ 2 questions"
            )
            if r["criterion"] == crit
        ]
        loo = {
            r["subset"]: r["value"]
            for r in rel_rows
            if r["measure"] == "rater_vs_others_spearman" and r["criterion"] == crit
        }
        worst = min(loo, key=loo.get)
        sens["rater_checks"] += [
            r
            for r in human_comparisons(
                question_means(ratings, set(raters) - {worst}), scope=f"without {worst}"
            )
            if r["criterion"] == crit
        ]
        notes.append(
            f"{crit}: triggered (α = {alpha_all[crit]:.3f} < {ALPHA_MIN}); "
            f"{len(high)} high-disagreement questions; least in line: {worst}"
        )
    sens["rater_checks_note"] = "Triggered only when α < 0.667: " + "; ".join(notes)
    write_csv(OUTPUT_DIR / "sensitivity_rater_checks.csv", sens["rater_checks"])

    write_csv(OUTPUT_DIR / "human_comparisons.csv", comps)
    design = (
        f"{len(raters)} raters × {n_q} questions × 4 answers; {len(answers)} generated answers "
        f"matched to automatic scores (run {args.run}, k = {args.top_k})."
    )
    (OUTPUT_DIR / "report_tables.md").write_text(
        report(rel_rows, dis_sum, pgt_q, verdict, comps, ordm, agree, sens, design),
        encoding="utf-8",
    )

    settings = {
        "script_version": SCRIPT_VERSION,
        "plan": PLAN,
        "run_date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ratings_file": rel(xlsx),
        "ratings_sha256": sha256(xlsx),
        "raters": f"{len(raters)}, anonymized R1-R{len(raters)} in order of first submission",
        "questions": n_q,
        "top_k": args.top_k,
        "run": args.run,
        "answers_matched_to_automatic_scores": len(answers),
        "answers_without_automatic_scores": [list(k) for k in missing],
        "answers_with_different_text": [list(k) for k in mismatched],
        "kg_mentioning_questions": [list(k) for k in kg_q],
        "thresholds": {
            "alpha": ALPHA,
            "alpha_minimum": ALPHA_MIN,
            "credible": f"median correctness >= {CREDIBLE_CORRECTNESS}, completeness >= {CREDIBLE_COMPLETENESS}",
            "lenient": f"completeness >= {LENIENT_COMPLETENESS}",
            "credible_share": CREDIBLE_SHARE,
            "non_inferiority_margin": NI_MARGIN,
            "cutoff_split": f"{CUT_LOW}/{CUT_HIGH}",
        },
        "statistics": {
            "permutation_test": f"two-sided sign-flip, {PERMUTATIONS:,} permutations, seed {SEED}",
            "bootstrap_differences": "stratified by case (evaluate_answers.bootstrap_ci)",
            "bootstrap_alpha_and_correlations": f"{CORR_BOOTSTRAP:,} resamples of questions within cases",
            "holm_families": "correctness (9), completeness (9); automatic (9)",
            "ordinal_model": "cumulative logit, fixed effects for condition, rater, question; "
            "questions with all-equal ratings left out",
        },
        "kg_mention_pattern": KG_MENTION.pattern,
    }
    (OUTPUT_DIR / "settings.json").write_text(
        json.dumps(settings, indent=2), encoding="utf-8"
    )
    print(
        f"Results in {rel(OUTPUT_DIR)}/; tables in {rel(OUTPUT_DIR / 'report_tables.md')}"
    )


if __name__ == "__main__":
    main()
