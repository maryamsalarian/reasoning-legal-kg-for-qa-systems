#!/usr/bin/env python3
"""Extract questions from every QA file in qas/ into outputs/questions/.

Folder layout (the script lives in scripts/, next to qas/ and outputs/):

    <project>/
        qas/                  QA files (input)
        scripts/              this script
        outputs/questions/    extracted questions (output)

Run from anywhere:

    python3 scripts/extract_questions.py

Every .json file directly inside qas/ (subfolders are not searched) is read.
A file named qas/2025_BCSC_1326_2026-12-03_2159.json is written to
outputs/questions/2025_BCSC_1326_2026-12-03_2159_questions.json (the QA file name + _questions).
Each question keeps its order from the QA file and gets an id of
"001", "002", "003", and so on.

A QA file whose questions file already exists in outputs/questions/ is skipped,
so existing question files are never overwritten. A QA file that cannot be read
is reported and skipped; the other files are still processed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # project folder: the parent of scripts/
QA_DIR = ROOT / "qas"
OUTPUT_DIR = ROOT / "outputs" / "questions"


class QAFileError(Exception):
    """A QA file that cannot be turned into a questions file."""


def questions_from(payload: object) -> list[dict[str, object]]:
    """Questions in QA-file order, with ids 001, 002, 003, ..."""
    if not isinstance(payload, dict):
        raise QAFileError("must be a JSON object with a qa_pairs list")

    pairs = payload.get("qa_pairs")
    if not isinstance(pairs, list):
        raise QAFileError("has no qa_pairs list")

    questions = []
    for index, pair in enumerate(pairs, start=1):
        if not isinstance(pair, dict):
            raise QAFileError(f"qa_pairs[{index}] is not an object")
        question = pair.get("question")
        if not isinstance(question, str) or not question.strip():
            raise QAFileError(f"qa_pairs[{index}] has no question text")
        questions.append({"id": f"{index:03d}", "question": question})
    return questions


def extract(source: Path, destination: Path) -> int:
    """Write the questions file for one QA file; return the number of questions."""
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise QAFileError(f"is not valid JSON: {error}") from None

    questions = questions_from(payload)
    destination.write_text(
        json.dumps(questions, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return len(questions)


def main() -> None:
    if not QA_DIR.is_dir():
        raise SystemExit(f"No QA folder found at {QA_DIR.relative_to(ROOT)}/")

    qa_files = sorted(p for p in QA_DIR.glob("*.json") if p.is_file())
    if not qa_files:
        raise SystemExit(
            f"No .json files found directly inside {QA_DIR.relative_to(ROOT)}/"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    written, skipped, failed = [], [], []

    for source in qa_files:
        destination = (
            OUTPUT_DIR / f"{source.stem}_questions.json"
        )  # QA file name + _questions
        if destination.exists():
            skipped.append(source.name)
            print(
                f"Skipped {source.name}: {destination.relative_to(ROOT)} already exists"
            )
            continue
        try:
            count = extract(source, destination)
        except QAFileError as error:
            failed.append(source.name)
            print(f"Failed  {source.name}: {error}")
            continue
        written.append(source.name)
        print(f"Wrote   {count} questions to {destination.relative_to(ROOT)}")

    print(
        f"\n{len(qa_files)} QA files: {len(written)} extracted, "
        f"{len(skipped)} skipped (already extracted), {len(failed)} failed"
    )
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
