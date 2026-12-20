"""
Automatic (preliminary) evaluation of the generated answers against the reference answers,
for all cases pooled and for each case.

Metrics (per answer, against its reference):
  - BERTScore F1 (primary), precision and recall: words matched by meaning
    (RoBERTa-large, baseline rescaling on, IDF off); computed locally and cached
  - token F1, precision and recall (SQuAD-style normalization)
  - embedding similarity: cosine between answer and reference, Qwen3-Embedding-8B,
    both embedded without an instruction
  - not_sufficient: the answer states that the document/triples are not sufficient

Analysis:
  - Repeated runs: each question's scores are averaged over the runs of its condition.
  - Unit: the question; every question counts equally in pooled results.
  - Groups: overall, general-audience, legal-expert.
  - 95% confidence intervals: stratified bootstrap (questions re-drawn within each case),
    for every mean and every mean difference.
  - Primary tests (9): BERTScore F1, one_hop vs baseline, two_hop vs baseline, two_hop vs
    one_hop, each overall / general-audience / legal-expert, all cases pooled. Paired
    sign-flip permutation test of the mean difference; Holm correction across the 9.
  - Supporting metrics and per-case results: means and intervals only, no tests.
  - With 2 or more runs: run-to-run variation (changed answers, score spread).

Folder layout (this script lives in scripts/):
    <project>/
        qas/<case>_<date>_<time>.json                       reference answers ("qa_pairs")
        outputs/questions/<case>_<date>_<time>_questions.json
        outputs/answers/<case>/<case>_baseline_run<n>_answers.json
        outputs/answers/<case>/<case>_k<k>_{one_hop,two_hop}_run<n>_answers.json
        outputs/evaluation/                                 results (created by this script)

Usage:
    python scripts/evaluate_answers.py               # k = 10
    python scripts/evaluate_answers.py --top-k 20

Outputs:
    outputs/evaluation/<case>/
        <case>_k<k>_evaluation.csv                  one row per question, condition and run
        <case>_k<k>_evaluation_summary.csv          means and intervals per condition and group
        <case>_k<k>_comparisons.csv                 mean differences and intervals (descriptive)
        <case>_evaluation_embeddings.npz            embedding cache (shared by all k)
        <case>_evaluation_bertscore_cache.json      BERTScore cache (shared by all k)
    outputs/evaluation/all_cases/
        all_cases_k<k>_question_scores.csv          one row per question and condition, run-averaged
        all_cases_k<k>_evaluation_summary.csv       pooled means and intervals
        all_cases_k<k>_comparisons.csv              pooled differences; the 9 primary tests with Holm
        all_cases_k<k>_run_variation.csv            only with 2 or more runs
        all_cases_k<k>_report_tables.md             tables for the report
        all_cases_k<k>_evaluation_settings.json     settings, inputs, exclusions

Requirements:
    pip install numpy openai python-dotenv rapidfuzz nltk bert-score
    (bert-score downloads RoBERTa-large, about 1.4 GB, on first use)
    subgraph_retrieval.py in the same folder (its embedding client and cache are reused)
"""

import argparse
import csv
import hashlib
import json
import re
import string
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from subgraph_retrieval import EMBEDDING_MODEL, PROVIDER, EmbeddingStore, sha256

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
QA_DIR = ROOT / "qas"
QUESTIONS_DIR = ROOT / "outputs" / "questions"
ANSWERS_DIR = ROOT / "outputs" / "answers"
OUTPUT_DIR = ROOT / "outputs" / "evaluation"
POOLED = "all_cases"

QUESTIONS_FILE_PATTERN = re.compile(
    r"^(?P<case>.+)_\d{4}-\d{2}-\d{2}_\d{4}_questions\.json$"
)

# ---------------------------------------------------------------------------
# Settings (all recorded in the settings file)
# ---------------------------------------------------------------------------
SCRIPT_VERSION = "2.0.0"  # 2.0.0: full pipeline (pooled, runs, stratified bootstrap, permutation tests)
DEFAULT_TOP_K = 10
CONDITIONS = ("baseline", "one_hop", "two_hop")
DIFFICULTIES = ("general-audience", "legal-expert")
GROUPS = ("overall",) + DIFFICULTIES
COMPARISONS = (("one_hop", "baseline"), ("two_hop", "baseline"), ("two_hop", "one_hop"))

PRIMARY_METRIC = "bertscore_f1"
METRICS = (
    "bertscore_f1",
    "bertscore_precision",
    "bertscore_recall",
    "f1",
    "precision",
    "recall",
    "embedding_similarity",
)
BERT_FIELDS = ("bertscore_precision", "bertscore_recall", "bertscore_f1")

BOOTSTRAP_SAMPLES = 10_000
PERMUTATIONS = 10_000
SEED = 0  # fixed, so intervals and p-values are reproducible
ALPHA = 0.05

BERTSCORE_MODEL = "roberta-large"  # the package default for English
BERTSCORE_RESCALE = True  # spread scores with the model's published baseline
BERTSCORE_IDF = False  # too few references per case for reliable IDF weights
BERTSCORE_BATCH = 16

CITATION_PATTERN = re.compile(r"\s*\[\s*\d+[^\]]*\]")  # [1], [3, 4], [16]
NOT_SUFFICIENT_PATTERN = re.compile(r"\b(not sufficient|insufficient)\b", re.IGNORECASE)
ARTICLES = re.compile(r"\b(a|an|the)\b")
PUNCTUATION = str.maketrans("", "", string.punctuation)


# ---------------------------------------------------------------------------
# Text and scoring
# ---------------------------------------------------------------------------
def clean_question(text: str) -> str:
    """Key for matching questions: whitespace collapsed, nothing else changed."""
    return " ".join(text.split())


def clean_reference(text: str) -> str:
    """Remove paragraph citations such as [1] or [3, 4] from a reference answer."""
    return re.sub(r"\s+([.,;:])", r"\1", CITATION_PATTERN.sub("", text)).strip()


def normalize_tokens(text: str) -> list[str]:
    """SQuAD-style normalization: lowercase, no punctuation, no articles."""
    return ARTICLES.sub(" ", text.lower().translate(PUNCTUATION)).split()


def token_scores(answer: str, reference: str) -> dict:
    """Token precision, recall and F1 between an answer and its reference."""
    a, r = normalize_tokens(answer), normalize_tokens(reference)
    common = sum((Counter(a) & Counter(r)).values())
    if not a or not r or common == 0:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    p, rc = common / len(a), common / len(r)
    return {"precision": p, "recall": rc, "f1": 2 * p * rc / (p + rc)}


def bertscore_batch(
    answers: list[str], references: list[str]
) -> list[tuple[float, float, float]]:
    """(precision, recall, F1) for each answer-reference pair. Kept separate so tests can replace it."""
    from bert_score import score

    p, r, f = score(
        answers,
        references,
        model_type=BERTSCORE_MODEL,
        lang="en",
        rescale_with_baseline=BERTSCORE_RESCALE,
        idf=BERTSCORE_IDF,
        batch_size=BERTSCORE_BATCH,
        verbose=False,
    )
    return list(zip(p.tolist(), r.tolist(), f.tolist()))


def bertscore_version() -> str | None:
    try:
        from importlib.metadata import version

        return version("bert-score")
    except Exception:
        return None


def add_bertscore(rows: list[dict], cache_path: Path, scorer) -> int:
    """Add BERTScore P/R/F1 to every row, computing only pairs not already cached."""
    settings_key = f"{BERTSCORE_MODEL}|rescale={BERTSCORE_RESCALE}|idf={BERTSCORE_IDF}"
    key = lambda a, ref: hashlib.sha256(
        f"{settings_key}\x00{a}\x00{ref}".encode()
    ).hexdigest()
    cache = (
        json.loads(cache_path.read_text(encoding="utf-8"))
        if cache_path.exists()
        else {}
    )
    todo = {
        key(r["answer"], r["reference"]): (r["answer"], r["reference"])
        for r in rows
        if r["answer"] and key(r["answer"], r["reference"]) not in cache
    }
    if todo:
        print(f"  BERTScore: scoring {len(todo)} answer-reference pairs locally")
        keys = list(todo)
        results = scorer([todo[k][0] for k in keys], [todo[k][1] for k in keys])
        cache.update({k: list(res) for k, res in zip(keys, results)})
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
    for r in rows:
        values = cache.get(key(r["answer"], r["reference"])) if r["answer"] else None
        r.update(
            dict(zip(BERT_FIELDS, values)) if values else dict.fromkeys(BERT_FIELDS)
        )
    return len(todo)


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
def bootstrap_ci(values: np.ndarray, strata: np.ndarray) -> tuple[float, float]:
    """95% percentile interval of the mean, re-drawing values within each stratum (case),
    so every resample keeps the real number of questions per case."""
    rng = np.random.default_rng(SEED)
    total = np.zeros(BOOTSTRAP_SAMPLES)
    for s in np.unique(strata):
        v = values[strata == s]
        total += v[rng.integers(0, len(v), size=(BOOTSTRAP_SAMPLES, len(v)))].sum(
            axis=1
        )
    means = total / len(values)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def permutation_p(diffs: np.ndarray) -> float:
    """Two-sided paired sign-flip permutation test of the mean difference.
    Under 'no difference', each question's difference is equally likely to be + or -."""
    observed = abs(diffs.mean())
    if observed == 0:
        return 1.0
    rng = np.random.default_rng(SEED)
    signs = rng.choice((-1.0, 1.0), size=(PERMUTATIONS, len(diffs)))
    flipped = np.abs((signs * diffs).mean(axis=1))
    return float((np.sum(flipped >= observed - 1e-12) + 1) / (PERMUTATIONS + 1))


def holm(pvalues: list[float]) -> list[float]:
    """Holm step-down adjusted p-values (family-wise error control)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def r4(x):
    return None if x is None else round(float(x), 4)


def sig3(x):
    return None if x is None else float(f"{x:.3g}")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
def find_cases() -> dict[str, Path]:
    """{case name: questions file} for every questions file in outputs/questions/."""
    cases = {}
    for path in sorted(QUESTIONS_DIR.glob("*_questions.json")):
        match = QUESTIONS_FILE_PATTERN.match(path.name)
        if match:
            if match.group("case") in cases:
                sys.exit(f"Two questions files for case {match.group('case')}")
            cases[match.group("case")] = path
    return cases


def load_references(qa_path: Path) -> dict:
    """Reference QA pairs keyed by question text. Duplicated questions are left out."""
    pairs = json.loads(qa_path.read_text(encoding="utf-8"))["qa_pairs"]
    counts = Counter(clean_question(p["question"]) for p in pairs)
    return {
        clean_question(p["question"]): p
        for p in pairs
        if counts[clean_question(p["question"])] == 1
    }


def answer_files(case: str, condition: str, top_k: int) -> dict[int, Path]:
    """{run number: file} for one condition of one case."""
    stem = (
        f"{case}_baseline"
        if condition == "baseline"
        else f"{case}_k{top_k}_{condition}"
    )
    pattern = re.compile(rf"^{re.escape(stem)}_run(\d+)_answers\.json$")
    return {
        int(m.group(1)): p
        for p in sorted((ANSWERS_DIR / case).glob(f"{stem}_run*_answers.json"))
        if (m := pattern.match(p.name))
    }


def load_case(case: str, q_path: Path, top_k: int):
    """
    Answer rows of one case (one per question, condition and run), matched to references.
    Only questions answered in every run of every condition are kept, so all conditions
    are compared on the same questions. Returns (rows, info) or (None, reason).
    """
    qa_path = QA_DIR / (q_path.name.removesuffix("_questions.json") + ".json")
    if not qa_path.exists():
        return None, f"no reference file {qa_path.relative_to(ROOT)}"
    files = {c: answer_files(case, c, top_k) for c in CONDITIONS}
    missing = [c for c in CONDITIONS if not files[c]]
    if missing:
        return None, f"no answers for {', '.join(missing)}"

    refs = load_references(qa_path)
    rows, unmatched, answered = [], set(), []
    for condition in CONDITIONS:
        for run_no, path in sorted(files[condition].items()):
            data = json.loads(path.read_text(encoding="utf-8"))
            ids = set()
            for a in data["answers"]:
                ref = refs.get(clean_question(a["question"]))
                if ref is None:
                    unmatched.add((a["question_id"], a["question"]))
                    continue
                ids.add(a["question_id"])
                rows.append(
                    {
                        "case": case,
                        "condition": condition,
                        "run": run_no,
                        "question_id": a["question_id"],
                        "question": a["question"],
                        "difficulty": ref.get("difficulty", ""),
                        "reference": clean_reference(ref["answer"]),
                        "answer": a["answer"],
                        "not_sufficient": bool(
                            NOT_SUFFICIENT_PATTERN.search(a["answer"])
                        ),
                    }
                )
            answered.append(ids)

    keep = set.intersection(*answered)
    incomplete = sorted(set.union(*answered) - keep)
    rows = [r for r in rows if r["question_id"] in keep]
    info = {
        "reference_file": str(qa_path.relative_to(ROOT)),
        "reference_sha256": sha256(qa_path),
        "answer_files": {
            f"{c}_run{n}": {"file": str(p.relative_to(ROOT)), "sha256": sha256(p)}
            for c in CONDITIONS
            for n, p in sorted(files[c].items())
        },
        "runs": {c: sorted(files[c]) for c in CONDITIONS},
        "questions_evaluated": len(keep),
        "unmatched_questions": [
            {"question_id": i, "question": q} for i, q in sorted(unmatched)
        ],
        "questions_missing_in_some_run": incomplete,
        "other_difficulty_labels": sorted(
            {r["difficulty"] for r in rows} - set(DIFFICULTIES)
        ),
    }
    return rows, info


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------
def question_scores(rows: list[dict]) -> list[dict]:
    """One row per case, question and condition: every metric averaged over the runs."""
    grouped = defaultdict(list)
    for r in rows:
        grouped[(r["case"], r["question_id"], r["condition"])].append(r)
    out = []
    for (case, qid, condition), runs in sorted(grouped.items()):
        first = runs[0]
        row = {
            "case": case,
            "question_id": qid,
            "question": first["question"],
            "difficulty": first["difficulty"],
            "condition": condition,
            "n_runs": len(runs),
        }
        for m in METRICS:
            vals = [r[m] for r in runs if r[m] is not None]
            row[m] = float(np.mean(vals)) if vals else None
        row["not_sufficient_rate"] = float(np.mean([r["not_sufficient"] for r in runs]))
        row["answers_identical_across_runs"] = (
            len({r["answer"] for r in runs}) == 1 if len(runs) > 1 else None
        )
        out.append(row)
    return out


def in_group(row: dict, group: str) -> bool:
    return group == "overall" or row["difficulty"] == group


def summarize(qrows: list[dict], scope: str) -> list[dict]:
    """Mean and stratified-bootstrap interval of every metric, per condition and group."""
    out = []
    for condition in CONDITIONS:
        for group in GROUPS:
            grp = [
                r for r in qrows if r["condition"] == condition and in_group(r, group)
            ]
            if not grp:
                continue
            row = {
                "scope": scope,
                "condition": condition,
                "group": group,
                "n_questions": len(grp),
            }
            for m in METRICS:
                pairs = [(r[m], r["case"]) for r in grp if r[m] is not None]
                if not pairs:
                    row.update(
                        {f"{m}_mean": None, f"{m}_ci_low": None, f"{m}_ci_high": None}
                    )
                    continue
                vals, strata = np.array([v for v, _ in pairs]), np.array(
                    [c for _, c in pairs]
                )
                lo, hi = bootstrap_ci(vals, strata)
                row.update(
                    {
                        f"{m}_mean": r4(vals.mean()),
                        f"{m}_ci_low": r4(lo),
                        f"{m}_ci_high": r4(hi),
                    }
                )
            row["not_sufficient_rate"] = r4(
                np.mean([r["not_sufficient_rate"] for r in grp])
            )
            out.append(row)
    return out


def compare(qrows: list[dict], scope: str, with_tests: bool) -> list[dict]:
    """Paired mean differences (x - y) with intervals; permutation tests and Holm for the
    9 primary comparisons when with_tests is set (pooled scope only)."""
    by_key = {(r["case"], r["question_id"], r["condition"]): r for r in qrows}
    out = []
    for x, y in COMPARISONS:
        for group in GROUPS:
            pairs = [
                (by_key[(c, q, x)], by_key[(c, q, y)])
                for (c, q, cond) in by_key
                if cond == x
                and (c, q, y) in by_key
                and in_group(by_key[(c, q, x)], group)
            ]
            for m in METRICS:
                vals = [
                    (a[m] - b[m], a["case"])
                    for a, b in pairs
                    if a[m] is not None and b[m] is not None
                ]
                if len(vals) < 2:
                    continue
                diffs, strata = np.array([d for d, _ in vals]), np.array(
                    [c for _, c in vals]
                )
                lo, hi = bootstrap_ci(diffs, strata)
                primary = with_tests and m == PRIMARY_METRIC
                out.append(
                    {
                        "scope": scope,
                        "comparison": f"{x} vs {y}",
                        "group": group,
                        "metric": m,
                        "role": (
                            "primary"
                            if primary
                            else ("supporting" if with_tests else "descriptive")
                        ),
                        "n_pairs": len(diffs),
                        "mean_diff": r4(diffs.mean()),
                        "ci_low": r4(lo),
                        "ci_high": r4(hi),
                        "x_better": int((diffs > 0).sum()),
                        "y_better": int((diffs < 0).sum()),
                        "ties": int((diffs == 0).sum()),
                        "permutation_p": permutation_p(diffs) if primary else None,
                        "holm_p": None,
                        "significant": None,
                    }
                )
    primary = [r for r in out if r["role"] == "primary"]
    for r, adj in zip(primary, holm([r["permutation_p"] for r in primary])):
        r["permutation_p"], r["holm_p"], r["significant"] = (
            sig3(r["permutation_p"]),
            sig3(adj),
            adj < ALPHA,
        )
    return out


def run_variation(rows: list[dict], qrows: list[dict]) -> list[dict]:
    """For conditions with 2+ runs: changed answers, score spread across runs, mean per run."""
    out = []
    for condition in CONDITIONS:
        cond_q = [r for r in qrows if r["condition"] == condition and r["n_runs"] > 1]
        if not cond_q:
            continue
        multi = {
            (r["case"], r["question_id"]) for r in cond_q
        }  # questions with 2+ runs only
        cond_rows = [
            r
            for r in rows
            if r["condition"] == condition and (r["case"], r["question_id"]) in multi
        ]
        spread = defaultdict(lambda: defaultdict(list))
        for r in cond_rows:
            for m in (PRIMARY_METRIC, "f1"):
                if r[m] is not None:
                    spread[m][(r["case"], r["question_id"])].append(r[m])
        per_run = defaultdict(list)
        for r in cond_rows:
            if r[PRIMARY_METRIC] is not None:
                per_run[r["run"]].append(r[PRIMARY_METRIC])
        out.append(
            {
                "condition": condition,
                "runs": len(per_run),
                "questions": len(cond_q),
                "questions_with_different_answers": sum(
                    not r["answers_identical_across_runs"] for r in cond_q
                ),
                "bertscore_f1_mean_sd_across_runs": r4(
                    np.mean(
                        [
                            np.std(v, ddof=1)
                            for v in spread[PRIMARY_METRIC].values()
                            if len(v) > 1
                        ]
                    )
                ),
                "bertscore_f1_max_range_across_runs": r4(
                    max(max(v) - min(v) for v in spread[PRIMARY_METRIC].values())
                ),
                "f1_mean_sd_across_runs": r4(
                    np.mean(
                        [np.std(v, ddof=1) for v in spread["f1"].values() if len(v) > 1]
                    )
                ),
                "bertscore_f1_mean_per_run": {
                    f"run{k}": r4(np.mean(v)) for k, v in sorted(per_run.items())
                },
            }
        )
    return out


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {k: (r4(v) if isinstance(v, float) else v) for k, v in r.items()}
            )


def md_table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += [
        "| " + " | ".join("" if c is None else str(c) for c in row) + " |"
        for row in rows
    ]
    return "\n".join(lines)


def mean_ci(row: dict, m: str) -> str:
    if row.get(f"{m}_mean") is None:
        return "–"
    return (
        f"{row[f'{m}_mean']:.3f} [{row[f'{m}_ci_low']:.3f}, {row[f'{m}_ci_high']:.3f}]"
    )


def p_text(p: float) -> str:
    """The smallest p a permutation test can give is 1/(permutations+1); show it as a bound."""
    return (
        f"≤ {1 / (PERMUTATIONS + 1):.4f}" if p < 1.5 / (PERMUTATIONS + 1) else str(p)
    )  # p is rounded to 3 digits


def diff_ci(row: dict) -> str:
    return f"{row['mean_diff']:+.3f} [{row['ci_low']:+.3f}, {row['ci_high']:+.3f}]"


def report_tables(
    summary, comparisons, case_summaries, variation, n_cases, n_questions, top_k
) -> str:
    """Markdown tables for the report, from the pooled and per-case results."""
    s = {(r["condition"], r["group"]): r for r in summary}
    parts = [
        f"# Preliminary evaluation (k = {top_k})",
        f"{n_cases} cases, {n_questions} questions, all cases pooled; every question counts equally. "
        "Values are means with 95% stratified bootstrap intervals (questions re-drawn within each case). "
        "Scores of repeated runs are averaged per question.",
    ]

    parts.append("## 1. Scores per condition (all questions)")
    parts.append(
        md_table(
            ["Metric"] + list(CONDITIONS),
            [[m] + [mean_ci(s[(c, "overall")], m) for c in CONDITIONS] for m in METRICS]
            + [
                ["n questions"] + [s[(c, "overall")]["n_questions"] for c in CONDITIONS]
            ],
        )
    )

    parts.append("## 2. BERTScore F1 per condition, by difficulty")
    parts.append(
        md_table(
            ["Group", "n"] + list(CONDITIONS),
            [
                [g, s[("baseline", g)]["n_questions"]]
                + [mean_ci(s[(c, g)], PRIMARY_METRIC) for c in CONDITIONS]
                for g in GROUPS
                if ("baseline", g) in s
            ],
        )
    )

    primary = [r for r in comparisons if r["role"] == "primary"]
    parts.append(
        "## 3. Primary tests: BERTScore F1 differences (9 tests, Holm-corrected)"
    )
    parts.append(
        "Paired sign-flip permutation test of the mean difference "
        f"({PERMUTATIONS:,} permutations); Holm correction across the 9 tests; α = {ALPHA}."
    )
    parts.append(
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
                    r["n_pairs"],
                    diff_ci(r),
                    f"{r['x_better']} / {r['y_better']} / {r['ties']}",
                    p_text(r["permutation_p"]),
                    r["holm_p"],
                    "yes" if r["significant"] else "no",
                ]
                for r in primary
            ],
        )
    )

    parts.append("## 4. Supporting metrics: differences with 95% intervals (no tests)")
    sup = {
        (r["comparison"], r["group"], r["metric"]): r
        for r in comparisons
        if r["role"] == "supporting"
    }
    for group in GROUPS:
        rows = [
            [m]
            + [
                (
                    diff_ci(sup[(f"{x} vs {y}", group, m)])
                    if (f"{x} vs {y}", group, m) in sup
                    else "–"
                )
                for x, y in COMPARISONS
            ]
            for m in METRICS
            if m != PRIMARY_METRIC
        ]
        parts.append(
            f"**{group}**\n\n"
            + md_table(["Metric"] + [f"{x} vs {y}" for x, y in COMPARISONS], rows)
        )

    parts.append("## 5. BERTScore F1 per case (descriptive)")
    rows = []
    for case, csum in case_summaries.items():
        cs = {r["condition"]: r for r in csum if r["group"] == "overall"}
        rows.append(
            [case, cs["baseline"]["n_questions"]]
            + [mean_ci(cs[c], PRIMARY_METRIC) for c in CONDITIONS]
        )
    parts.append(md_table(["Case", "n"] + list(CONDITIONS), rows))

    parts.append(
        "## 6. Answers stating the context is not sufficient (share of answers)"
    )
    parts.append(
        md_table(
            ["Group"] + list(CONDITIONS),
            [
                [g] + [f"{s[(c, g)]['not_sufficient_rate']:.1%}" for c in CONDITIONS]
                for g in GROUPS
                if ("baseline", g) in s
            ],
        )
    )

    if variation:
        parts.append("## 7. Run-to-run variation")
        parts.append(
            md_table(
                [
                    "Condition",
                    "Runs",
                    "Questions",
                    "Answers that changed",
                    "Mean SD of BERTScore F1",
                    "Largest range",
                    "Mean SD of token F1",
                    "BERTScore F1 per run",
                ],
                [
                    [
                        v["condition"],
                        v["runs"],
                        v["questions"],
                        v["questions_with_different_answers"],
                        v["bertscore_f1_mean_sd_across_runs"],
                        v["bertscore_f1_max_range_across_runs"],
                        v["f1_mean_sd_across_runs"],
                        ", ".join(
                            f"{k}: {x:.3f}"
                            for k, x in v["bertscore_f1_mean_per_run"].items()
                        ),
                    ]
                    for v in variation
                ],
            )
        )
    return "\n\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def main(embed_batch=None, bertscore_fn=None):
    p = argparse.ArgumentParser(
        description="Evaluate generated answers, all cases pooled and per case."
    )
    p.add_argument(
        "--top-k",
        type=positive_int,
        default=DEFAULT_TOP_K,
        help=f"which one_hop/two_hop answer files to evaluate (default {DEFAULT_TOP_K})",
    )
    args = p.parse_args()
    k = args.top_k

    cases = find_cases()
    if not cases:
        sys.exit(f"No questions files found in {QUESTIONS_DIR.relative_to(ROOT)}/")

    all_rows, infos, excluded = [], {}, {}
    new_embeddings = new_bert = 0
    for case, q_path in cases.items():
        rows, info = load_case(case, q_path, k)
        if rows is None:
            print(f"{case}: excluded, {info}")
            excluded[case] = info
            continue
        if not rows:
            print(f"{case}: excluded, no question answered in every condition and run")
            excluded[case] = "no complete questions"
            continue
        print(
            f"{case}: {info['questions_evaluated']} questions, runs "
            + ", ".join(f"{c} {len(info['runs'][c])}" for c in CONDITIONS)
        )
        for warning, key in (
            ("unmatched questions skipped", "unmatched_questions"),
            (
                "questions missing in some run, left out",
                "questions_missing_in_some_run",
            ),
            ("difficulty labels counted only in 'overall'", "other_difficulty_labels"),
        ):
            if info[key]:
                print(f"  warning: {warning}: {info[key]}")
        if len({len(v) for v in info["runs"].values()}) > 1:
            print("  warning: conditions have different numbers of runs")

        out_dir = OUTPUT_DIR / case
        out_dir.mkdir(parents=True, exist_ok=True)
        for r in rows:
            r.update(token_scores(r["answer"], r["reference"]))

        # Embedding similarity (cached; empty answers get none)
        store = EmbeddingStore(out_dir / f"{case}_evaluation_embeddings.npz")
        if embed_batch is not None:  # test hook
            store.embed_batch = embed_batch
        store.ensure({t for r in rows for t in (r["answer"], r["reference"]) if t})
        store.save()
        new_embeddings += store.new_count
        for r in rows:
            r["embedding_similarity"] = (
                float(store.get(r["answer"]) @ store.get(r["reference"]))
                if r["answer"]
                else None
            )

        # BERTScore (local; cached)
        new_bert += add_bertscore(
            rows,
            out_dir / f"{case}_evaluation_bertscore_cache.json",
            bertscore_fn or bertscore_batch,
        )

        rows.sort(key=lambda r: (r["condition"], r["run"], r["question_id"]))
        write_csv(out_dir / f"{case}_k{k}_evaluation.csv", rows)
        all_rows += rows
        infos[case] = info

    if not all_rows:
        sys.exit("No case could be evaluated.")

    # Per case (descriptive) and pooled analysis on run-averaged question scores
    qrows = question_scores(all_rows)
    case_summaries = {}
    for case in infos:
        cq = [r for r in qrows if r["case"] == case]
        case_summaries[case] = summarize(cq, case)
        write_csv(
            OUTPUT_DIR / case / f"{case}_k{k}_evaluation_summary.csv",
            case_summaries[case],
        )
        write_csv(
            OUTPUT_DIR / case / f"{case}_k{k}_comparisons.csv",
            compare(cq, case, with_tests=False),
        )

    pooled_dir = OUTPUT_DIR / POOLED
    pooled_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(qrows, POOLED)
    comparisons = compare(qrows, POOLED, with_tests=True)
    variation = run_variation(all_rows, qrows)
    write_csv(pooled_dir / f"{POOLED}_k{k}_question_scores.csv", qrows)
    write_csv(pooled_dir / f"{POOLED}_k{k}_evaluation_summary.csv", summary)
    write_csv(pooled_dir / f"{POOLED}_k{k}_comparisons.csv", comparisons)
    if variation:
        write_csv(
            pooled_dir / f"{POOLED}_k{k}_run_variation.csv",
            [
                {
                    **v,
                    "bertscore_f1_mean_per_run": json.dumps(
                        v["bertscore_f1_mean_per_run"]
                    ),
                }
                for v in variation
            ],
        )
    n_questions = len({(r["case"], r["question_id"]) for r in qrows})
    (pooled_dir / f"{POOLED}_k{k}_report_tables.md").write_text(
        report_tables(
            summary, comparisons, case_summaries, variation, len(infos), n_questions, k
        ),
        encoding="utf-8",
    )

    settings = {
        "script_version": SCRIPT_VERSION,
        "run_date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "top_k": k,
        "evaluation": "preliminary (automatic metrics; human annotation to follow)",
        "cases_evaluated": len(infos),
        "questions_evaluated": n_questions,
        "cases_excluded": excluded,
        "cases": infos,
        "matching": "by question text (whitespace collapsed); unmatched questions skipped; only questions "
        "answered in every run of every condition kept",
        "reference_cleaning": "paragraph citations such as [1] or [3, 4] removed",
        "token_scores": "SQuAD-style: lowercase, punctuation and articles removed; precision, recall, F1",
        "embedding_similarity": {
            "provider": PROVIDER,
            "model": EMBEDDING_MODEL,
            "instruction": None,
            "similarity": "cosine (L2-normalized vectors)",
            "new_embeddings_this_run": new_embeddings,
        },
        "bertscore": {
            "model": BERTSCORE_MODEL,
            "package_version": bertscore_version(),
            "lang": "en",
            "rescale_with_baseline": BERTSCORE_RESCALE,
            "idf": BERTSCORE_IDF,
            "new_pairs_scored_this_run": new_bert,
        },
        "not_sufficient_flag": NOT_SUFFICIENT_PATTERN.pattern,
        "analysis": {
            "unit": "question (every question counts equally in pooled results)",
            "repeated_runs": "metrics averaged per question over the runs of its condition",
            "groups": list(GROUPS),
            "intervals": f"95% percentile bootstrap, {BOOTSTRAP_SAMPLES:,} resamples, questions re-drawn "
            f"within each case (stratified), seed {SEED}",
            "primary_metric": PRIMARY_METRIC,
            "primary_tests": f"{len(COMPARISONS) * len(GROUPS)} tests ({', '.join(f'{x} vs {y}' for x, y in COMPARISONS)}; "
            f"{', '.join(GROUPS)}), all cases pooled",
            "test": f"paired sign-flip permutation test of the mean difference, two-sided, "
            f"{PERMUTATIONS:,} permutations, seed {SEED}",
            "multiple_comparisons": f"Holm across the primary tests, alpha {ALPHA}",
            "supporting_metrics": [m for m in METRICS if m != PRIMARY_METRIC],
            "supporting_and_per_case": "means and intervals only, no tests",
            "limitation": "questions of the same case share a document and are not fully independent; "
            "the tests do not model this",
        },
    }
    (pooled_dir / f"{POOLED}_k{k}_evaluation_settings.json").write_text(
        json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(
        f"\n{len(infos)} cases evaluated ({n_questions} questions), {len(excluded)} excluded"
    )
    print(
        f"Results in {OUTPUT_DIR.relative_to(ROOT)}/; report tables in "
        f"{(pooled_dir / f'{POOLED}_k{k}_report_tables.md').relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
