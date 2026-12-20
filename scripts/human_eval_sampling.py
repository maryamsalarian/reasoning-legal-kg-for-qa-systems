"""
Sample questions for human evaluation: per case, 2 random general-audience and 3 random
legal-expert questions, each with the reference (pgt) answer and the three generated answers.

Folder layout (this script lives in scripts/):
    <project>/
        qas/<case>_<date>_<time>.json                       reference answers ("qa_pairs")
        outputs/questions/<case>_<date>_<time>_questions.json
        outputs/answers/<case>/<case>_baseline_run<n>_answers.json
        outputs/answers/<case>/<case>_k<k>_{one_hop,two_hop}_run<n>_answers.json
        outputs/human_eval/<case>_human_eval.json           results (created by this script)

Usage:
    python scripts/human_eval_sampling.py                 # run 1, k = 10, seed 0
    python scripts/human_eval_sampling.py --run 2 --top-k 20 --seed 1 --overwrite

Selection:
  - Only questions that match a question in the QA file and have an answer in all three
    conditions (for the chosen run and k) are eligible; the same set the evaluation uses.
  - Per case, 2 general-audience and 3 legal-expert questions are drawn at random.
  - The draw is reproducible: each case's random generator is seeded from --seed and the
    case name, so rerunning gives the same questions. The seed is recorded in each file.
  - An existing <case>_human_eval.json is skipped unless --overwrite is given.

Each file holds the case, the selection settings and source files, then the questions:
    question_id, difficulty, question, pgt_answer (citations removed), pgt_citations
    (the citations of the reference answer, in order), baseline_answer, one_hop_answer,
    two_hop_answer
"""

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths and settings
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
QA_DIR = ROOT / "qas"
QUESTIONS_DIR = ROOT / "outputs" / "questions"
ANSWERS_DIR = ROOT / "outputs" / "answers"
OUTPUT_DIR = ROOT / "outputs" / "human_eval"

SCRIPT_VERSION = "1.0.0"
QUESTIONS_FILE_PATTERN = re.compile(
    r"^(?P<case>.+)_\d{4}-\d{2}-\d{2}_\d{4}_questions\.json$"
)
CONDITIONS = ("baseline", "one_hop", "two_hop")
PER_DIFFICULTY = {"general-audience": 2, "legal-expert": 3}  # questions drawn per case
DEFAULT_TOP_K = 10

# Paragraph citations in reference answers, e.g. [16], [3, 4]; same pattern as the evaluation
CITATION_PATTERN = re.compile(r"\s*\[\s*\d+[^\]]*\]")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def clean_question(text: str) -> str:
    """Key for matching questions: whitespace collapsed, nothing else changed."""
    return " ".join(text.split())


def split_citations(answer: str) -> tuple[str, list[str]]:
    """Reference answer without its citations, and the citations in order of appearance."""
    citations = [c.strip() for c in CITATION_PATTERN.findall(answer)]
    text = re.sub(r"\s+([.,;:])", r"\1", CITATION_PATTERN.sub("", answer)).strip()
    return text, citations


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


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


def answer_path(case: str, condition: str, top_k: int, run: int) -> Path:
    name = (
        f"{case}_baseline_run{run}_answers.json"
        if condition == "baseline"
        else f"{case}_k{top_k}_{condition}_run{run}_answers.json"
    )
    return ANSWERS_DIR / case / name


def case_seed(seed: int, case: str) -> int:
    """A stable per-case seed (Python's hash() changes between sessions, so it is not used)."""
    return int(hashlib.sha256(f"{seed}:{case}".encode()).hexdigest()[:16], 16)


# ---------------------------------------------------------------------------
# One case
# ---------------------------------------------------------------------------
def sample_case(case: str, q_path: Path, args) -> str:
    out_path = OUTPUT_DIR / f"{case}_human_eval.json"
    if out_path.exists() and not args.overwrite:
        print(
            f"{case}: skipped, {rel(out_path)} exists (use --overwrite to replace it)"
        )
        return "skipped"

    qa_path = QA_DIR / (q_path.name.removesuffix("_questions.json") + ".json")
    if not qa_path.exists():
        print(f"{case}: skipped, no reference file {rel(qa_path)}")
        return "missing input"
    paths = {c: answer_path(case, c, args.top_k, args.run) for c in CONDITIONS}
    missing = [rel(p) for p in paths.values() if not p.exists()]
    if missing:
        print(f"{case}: skipped, missing {', '.join(missing)}")
        return "missing input"

    # References by question text (duplicated questions left out)
    pairs = json.loads(qa_path.read_text(encoding="utf-8"))["qa_pairs"]
    counts = Counter(clean_question(p["question"]) for p in pairs)
    refs = {
        clean_question(p["question"]): p
        for p in pairs
        if counts[clean_question(p["question"])] == 1
    }

    # Answers per condition, by question id
    answers = {
        c: {
            a["question_id"]: a
            for a in json.loads(p.read_text(encoding="utf-8"))["answers"]
        }
        for c, p in paths.items()
    }

    # Eligible: matched to a reference and answered in all three conditions
    questions = json.loads(q_path.read_text(encoding="utf-8"))
    eligible = [
        q
        for q in questions
        if clean_question(q["question"]) in refs
        and all(q["id"] in answers[c] for c in CONDITIONS)
    ]

    # Draw per difficulty, reproducibly
    rng = random.Random(case_seed(args.seed, case))
    chosen = []
    for difficulty, n in PER_DIFFICULTY.items():
        pool = [
            q
            for q in eligible
            if refs[clean_question(q["question"])].get("difficulty") == difficulty
        ]
        if len(pool) < n:
            print(
                f"  warning: {case} has only {len(pool)} eligible {difficulty} questions (wanted {n})"
            )
        chosen += rng.sample(pool, min(n, len(pool)))
    chosen.sort(key=lambda q: q["id"])

    items = []
    for q in chosen:
        ref = refs[clean_question(q["question"])]
        pgt, citations = split_citations(ref["answer"])
        items.append(
            {
                "question_id": q["id"],
                "difficulty": ref.get("difficulty"),
                "question": q["question"],
                "pgt_answer": pgt,
                "pgt_citations": citations,
                "baseline_answer": answers["baseline"][q["id"]]["answer"],
                "one_hop_answer": answers["one_hop"][q["id"]]["answer"],
                "two_hop_answer": answers["two_hop"][q["id"]]["answer"],
            }
        )

    record = {
        "case": case,
        "script_version": SCRIPT_VERSION,
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "selection": {
            "per_difficulty": PER_DIFFICULTY,
            "seed": args.seed,
            "case_seed": case_seed(args.seed, case),
            "eligible_questions": len(eligible),
            "rule": "random draw per difficulty among questions that match a QA-file question "
            "and have answers in all three conditions",
        },
        "run": args.run,
        "top_k": args.top_k,
        "sources": {
            "qa_file": {"file": rel(qa_path), "sha256": sha256(qa_path)},
            "questions_file": {"file": rel(q_path), "sha256": sha256(q_path)},
            **{
                f"{c}_answers": {"file": rel(p), "sha256": sha256(p)}
                for c, p in paths.items()
            },
        },
        "questions": items,
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"{case}: {len(items)} questions ({', '.join(q['question_id'] for q in items)}) "
        f"from {len(eligible)} eligible -> {rel(out_path)}"
    )
    return "done"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def main():
    p = argparse.ArgumentParser(
        description="Sample questions per case for human evaluation."
    )
    p.add_argument("--case", help="only this case")
    p.add_argument(
        "--run", type=positive_int, default=1, help="which run's answers (default 1)"
    )
    p.add_argument(
        "--top-k",
        type=positive_int,
        default=DEFAULT_TOP_K,
        help=f"which one_hop/two_hop answer files (default {DEFAULT_TOP_K})",
    )
    p.add_argument("--seed", type=int, default=0, help="random seed (default 0)")
    p.add_argument("--overwrite", action="store_true", help="replace existing files")
    args = p.parse_args()

    cases = find_cases()
    if args.case:
        if args.case not in cases:
            sys.exit(f"No questions file for case {args.case} in {rel(QUESTIONS_DIR)}/")
        cases = {args.case: cases[args.case]}
    if not cases:
        sys.exit(f"No questions files found in {rel(QUESTIONS_DIR)}/")

    status = Counter(sample_case(case, q_path, args) for case, q_path in cases.items())
    print(
        f"\n{len(cases)} cases: {status['done']} sampled, {status['skipped']} skipped (already done), "
        f"{status['missing input']} with missing inputs"
    )


if __name__ == "__main__":
    main()
