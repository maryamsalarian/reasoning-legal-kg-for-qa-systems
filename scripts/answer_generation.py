"""
Answer generation: the question-answering model answers every question of every case
from the case document, with or without the retrieved knowledge graph triples.

Conditions:
  baseline : case document + question
  one_hop  : case document + one_hop triples (top k) + question
  two_hop  : case document + two_hop triples (k, path partners next to their triple) + question

Folder layout (this script lives in scripts/):
    <project>/
        .env                                         deepinfra_api_key=<your key>
        cases/<case>.txt                             case document
        outputs/questions/<case>_<date>_<time>_questions.json
        outputs/subgraphs/<case>/<case>_k<k>_subgraph.json
        outputs/answers/<case>/                      results (created by this script)

Usage:
    python scripts/answer_generation.py                          # all cases, all conditions, 1 run
    python scripts/answer_generation.py --runs 3                 # runs 1-3 (existing runs are kept)
    python scripts/answer_generation.py --case 2025_BCSC_1326
    python scripts/answer_generation.py --conditions baseline one_hop
    python scripts/answer_generation.py --top-k 20               # reads the k20 subgraph file

Outputs, in outputs/answers/<case>/:
    <case>_baseline_run<n>_answers.json          baseline does not use triples, so no k
    <case>_k<k>_one_hop_run<n>_answers.json
    <case>_k<k>_two_hop_run<n>_answers.json
Each file holds the run settings, token and cost totals, and one record per question.

Repeated runs send identical requests; they exist because the model's answers can differ
between identical requests even at temperature 0. --runs N makes sure runs 1..N exist,
so raising N later only adds the new runs.

Each answer is saved as soon as it arrives, so an interrupted run resumes where it
stopped. Existing answers are never replaced unless --overwrite is given.

Requirements:
    pip install openai python-dotenv
"""

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent  # project folder: the parent of scripts/
ENV_FILE = ROOT / ".env"
CASES_DIR = ROOT / "cases"
QUESTIONS_DIR = ROOT / "outputs" / "questions"
SUBGRAPH_DIR = ROOT / "outputs" / "subgraphs"
OUTPUT_DIR = ROOT / "outputs" / "answers"

QUESTIONS_FILE_PATTERN = re.compile(
    r"^(?P<case>.+)_\d{4}-\d{2}-\d{2}_\d{4}_questions\.json$"
)

# ---------------------------------------------------------------------------
# Settings (all recorded in each output file)
# ---------------------------------------------------------------------------
SCRIPT_VERSION = "2.0.0"  # 2.0.0: full pipeline (baseline, one_hop, two_hop; all cases; repeated runs)
DEFAULT_TOP_K = 10
CONDITIONS = ("baseline", "one_hop", "two_hop")

PROVIDER = "DeepInfra"
API_BASE_URL = "https://api.deepinfra.com/v1/openai"
MODEL = "Qwen/Qwen3.5-9B"
API_KEY_NAME = "deepinfra_api_key"
TEMPERATURE = 0
MAX_TOKENS = 2048  # safety limit only; answers that hit it are flagged
ENABLE_THINKING = False  # Qwen3.5 thinks by default; switched off per request

# Prompt templates, unchanged from the test run. {document}, {triples} and {question}
# are filled per question. Triples are one per line; in two_hop each path partner is on
# the line right after the triple it completes, so a path is read as one unit.
KG_PROMPT = (
    "You are a legal analyst answering a question about a court case.\n"
    "Answer the question using only the case document and the knowledge graph triples below. "
    "Do not use outside knowledge.\n"
    "If they are not sufficient to answer the question, state that they are not sufficient.\n"
    "Give only the answer to the question.\n"
    "\n"
    "Case document:\n"
    "{document}\n"
    "\n"
    "Knowledge graph triples from the case, each written as (subject, relation, object), "
    "most relevant first:\n"
    "{triples}\n"
    "\n"
    "Question: {question}"
)
BASELINE_PROMPT = (
    "You are a legal analyst answering a question about a court case.\n"
    "Answer the question using only the case document below. Do not use outside knowledge.\n"
    "If it is not sufficient to answer the question, state that it is not sufficient.\n"
    "Give only the answer to the question.\n"
    "\n"
    "Case document:\n"
    "{document}\n"
    "\n"
    "Question: {question}"
)
DOCUMENT_PLACEHOLDER = "<case document: see run.document_file>"  # used in saved prompts


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


def write_json(path: Path, data) -> None:
    """Write via a temporary file, so an interruption never leaves a half-written file."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def find_cases() -> dict[str, Path]:
    """{case name: questions file} for every questions file in outputs/questions/."""
    cases = {}
    for path in sorted(QUESTIONS_DIR.glob("*_questions.json")):
        match = QUESTIONS_FILE_PATTERN.match(path.name)
        if not match:
            print(
                f"  warning: {path.name} does not match <case>_<date>_<time>_questions.json; ignored"
            )
            continue
        case = match.group("case")
        if case in cases:
            sys.exit(
                f"Two questions files for case {case}: {cases[case].name} and {path.name}"
            )
        cases[case] = path
    return cases


def output_name(case: str, condition: str, top_k: int, run: int) -> str:
    if condition == "baseline":
        return f"{case}_baseline_run{run}_answers.json"
    return f"{case}_k{top_k}_{condition}_run{run}_answers.json"


# ---------------------------------------------------------------------------
# Model call
# ---------------------------------------------------------------------------
_client = None
USAGE_FIELDS = ("prompt_tokens", "completion_tokens", "cached_tokens", "estimated_cost")


def usage_record(usage) -> dict | None:
    """Token counts and cost of one call. cached_tokens and estimated_cost are None
    when the provider does not report them."""
    if usage is None:
        return None
    details = getattr(usage, "prompt_tokens_details", None)
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "cached_tokens": getattr(details, "cached_tokens", None) if details else None,
        "estimated_cost": getattr(usage, "estimated_cost", None),  # DeepInfra extension
    }


def usage_totals(answers) -> dict:
    """Sum each usage field over answers (None if never reported)."""
    totals = {}
    for field in USAGE_FIELDS:
        values = [
            a["usage"].get(field)
            for a in answers
            if a.get("usage") and a["usage"].get(field) is not None
        ]
        totals[field] = round(sum(values), 6) if values else None
    return totals


def call_model(prompt: str) -> dict:
    """Send one prompt as a single user message; return the answer and call details."""
    global _client
    if _client is None:
        from openai import OpenAI

        load_dotenv(ENV_FILE)
        key = os.getenv(API_KEY_NAME)
        if not key:
            sys.exit(f"No API key: add a line '{API_KEY_NAME}=...' to {ENV_FILE}")
        _client = OpenAI(api_key=key, base_url=API_BASE_URL, max_retries=5, timeout=300)

    resp = _client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        extra_body={"chat_template_kwargs": {"enable_thinking": ENABLE_THINKING}},
    )
    choice = resp.choices[0]
    answer = choice.message.content or ""
    reasoning = getattr(choice.message, "reasoning_content", None)
    return {
        "answer": answer.strip(),
        "finish_reason": choice.finish_reason,  # "length" = hit MAX_TOKENS
        "thinking_detected": "<think>" in answer or bool(reasoning),
        "usage": usage_record(resp.usage),
        "model_returned": resp.model,
    }


# ---------------------------------------------------------------------------
# Jobs: one per question
# ---------------------------------------------------------------------------
def build_jobs(
    condition: str, questions: list[dict], subgraph: list[dict] | None
) -> list[dict]:
    """
    One job per question: its ID, text and (for one_hop/two_hop) the triples in order.
    Question texts in the subgraph file are checked against the questions file, so every
    condition answers exactly the same questions.
    """
    if condition == "baseline":
        return [
            {"question_id": q["id"], "question": q["question"], "triples": None}
            for q in questions
        ]

    by_id = {rec["question_id"]: rec for rec in subgraph}
    jobs = []
    for q in questions:
        rec = by_id.get(q["id"])
        if rec is None or rec["question"] != q["question"]:
            sys.exit(
                f"Question {q['id']} is missing or different in the subgraph file; "
                "rerun subgraph retrieval for this case"
            )
        triples = rec[condition]
        if not triples:
            sys.exit(f"Question {q['id']} has no {condition} triples")
        jobs.append(
            {"question_id": q["id"], "question": q["question"], "triples": triples}
        )
    return jobs


# ---------------------------------------------------------------------------
# One condition, one run
# ---------------------------------------------------------------------------
def run_condition(
    case: str,
    condition: str,
    run_no: int,
    top_k: int,
    document: str,
    doc_path: Path,
    questions: list[dict],
    q_path: Path,
    subgraph: list[dict] | None,
    sg_path: Path | None,
    overwrite: bool,
) -> dict:
    """Answer every question for one condition and run, saving after each answer.
    Returns counts for the final summary."""
    out_dir = OUTPUT_DIR / case
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / output_name(case, condition, top_k, run_no)
    label = out_path.name.removesuffix("_answers.json")

    jobs = build_jobs(condition, questions, subgraph)
    template = BASELINE_PROMPT if condition == "baseline" else KG_PROMPT
    run = {
        "script_version": SCRIPT_VERSION,
        "case": case,
        "condition": condition,
        "run": run_no,
        "top_k": None if condition == "baseline" else top_k,
        "model": MODEL,
        "provider": PROVIDER,
        "base_url": API_BASE_URL,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
        "enable_thinking": ENABLE_THINKING,
        "message_format": "single user message",
        "prompt_template": template,
        "document_file": rel(doc_path),
        "document_sha256": sha256(doc_path),
        "questions_file": rel(q_path),
        "questions_sha256": sha256(q_path),
        "subgraph_file": rel(sg_path) if sg_path else None,
        "subgraph_sha256": sha256(sg_path) if sg_path else None,
        "triple_list": None if condition == "baseline" else condition,
    }

    # Resume: keep answers already saved with the same inputs and settings
    answers, started = {}, now()
    if out_path.exists() and not overwrite:
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        changed = [
            k for k in run if k != "script_version" and saved["run"].get(k) != run[k]
        ]
        if changed:
            sys.exit(
                f"{rel(out_path)} was made with different {changed}. "
                "Use --overwrite to start it again."
            )
        answers = {a["question_id"]: a for a in saved["answers"]}
        started = saved["run"].get("started", started)
    run["started"] = started

    todo = [j for j in jobs if j["question_id"] not in answers]
    counts = {"new": 0, "flagged": 0}
    if not todo:
        print(f"  {label}: all {len(jobs)} answered")
        return counts
    print(
        f"  {label}: {len(jobs)} questions, {len(answers)} already answered, {len(todo)} to do"
    )

    for n, job in enumerate(todo, start=1):
        triples = job["triples"] or []
        # str.format ignores unused fields, so the baseline template simply skips {triples}
        fill = {
            "question": job["question"],
            "triples": "\n".join(t["triple"] for t in triples),
        }
        result = call_model(template.format(document=document, **fill))

        answers[job["question_id"]] = {
            "question_id": job["question_id"],
            "question": job["question"],
            **result,
            "n_triples": len(triples),
            "triple_ids": [t["relation_id"] for t in triples],
            # The exact prompt sent, with the document replaced by a placeholder
            # (the document is identical for every question; see run.document_file)
            "prompt_without_document": template.format(
                document=DOCUMENT_PLACEHOLDER, **fill
            ),
            "answered_at": now(),
        }
        counts["new"] += 1
        if result["finish_reason"] == "length":
            print(f"    warning: {job['question_id']} hit the {MAX_TOKENS}-token limit")
            counts["flagged"] += 1
        if result["thinking_detected"]:
            print(f"    warning: {job['question_id']} contains thinking text")
            counts["flagged"] += 1

        # Save after every answer so nothing is lost if the run stops
        run["updated"] = now()
        run["totals"] = usage_totals(answers.values())
        write_json(
            out_path, {"run": run, "answers": [answers[k] for k in sorted(answers)]}
        )
        print(f"    {n}/{len(todo)} {job['question_id']}")
    return counts


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def parse_args():
    p = argparse.ArgumentParser(
        description="Answer generation (baseline, one_hop, two_hop) for every case."
    )
    p.add_argument("--case", help="run only this case, e.g. 2025_BCSC_1326")
    p.add_argument(
        "--conditions", nargs="+", default=list(CONDITIONS), choices=CONDITIONS
    )
    p.add_argument(
        "--runs",
        type=positive_int,
        default=1,
        help="make sure runs 1..N exist for every condition (default 1)",
    )
    p.add_argument(
        "--top-k",
        type=positive_int,
        default=DEFAULT_TOP_K,
        help=f"which subgraph file to read, <case>_k<k>_subgraph.json (default {DEFAULT_TOP_K})",
    )
    p.add_argument(
        "--overwrite",
        action="store_true",
        help="start the selected conditions and runs again from scratch",
    )
    return p.parse_args()


def main():
    args = parse_args()
    conditions = [c for c in CONDITIONS if c in args.conditions]  # fixed order
    kg_conditions = [c for c in conditions if c != "baseline"]

    cases = find_cases()
    if args.case:
        if args.case not in cases:
            sys.exit(f"No questions file for case {args.case} in {rel(QUESTIONS_DIR)}/")
        cases = {args.case: cases[args.case]}
    if not cases:
        sys.exit(f"No questions files found in {rel(QUESTIONS_DIR)}/")

    skipped = defaultdict(list)
    totals = {"new": 0, "flagged": 0}
    for case, q_path in cases.items():
        doc_path = CASES_DIR / f"{case}.txt"
        if not doc_path.exists():
            print(f"{case}: skipped, no case document at {rel(doc_path)}")
            skipped["no case document"].append(case)
            continue

        subgraph, sg_path = None, None
        case_conditions = conditions
        if kg_conditions:
            sg_path = SUBGRAPH_DIR / case / f"{case}_k{args.top_k}_subgraph.json"
            if sg_path.exists():
                subgraph = json.loads(sg_path.read_text(encoding="utf-8"))
            else:
                print(
                    f"{case}: no subgraph file at {rel(sg_path)}; "
                    f"{', '.join(kg_conditions)} skipped"
                )
                skipped[f"no k{args.top_k} subgraph file"].append(case)
                case_conditions = [c for c in conditions if c == "baseline"]
                sg_path = None
                if not case_conditions:
                    continue

        document = doc_path.read_text(encoding="utf-8").strip()
        questions = json.loads(q_path.read_text(encoding="utf-8"))
        print(f"{case}: {len(questions)} questions")
        for run_no in range(1, args.runs + 1):
            for condition in case_conditions:
                counts = run_condition(
                    case,
                    condition,
                    run_no,
                    args.top_k,
                    document,
                    doc_path,
                    questions,
                    q_path,
                    None if condition == "baseline" else subgraph,
                    None if condition == "baseline" else sg_path,
                    args.overwrite,
                )
                for key in totals:
                    totals[key] += counts[key]

    print(
        f"\n{len(cases)} cases: {totals['new']} new answers, {totals['flagged']} warnings"
    )
    for reason, names in skipped.items():
        print(f"  {reason}: {', '.join(names)}")


if __name__ == "__main__":
    main()
