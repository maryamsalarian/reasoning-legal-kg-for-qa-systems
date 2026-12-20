"""
Sub-graph retrieval for legal question answering over per-case IRAC knowledge graphs.

For every question of a case, this script:
  1. links the question to KG nodes (mention detection, candidate generation,
     disambiguation, fallback),
  2. ranks the one-hop triples around the linked nodes by embedding similarity to the
     question and keeps the top k                                   -> condition one_hop
  3. completes two-hop reasoning paths along the IRAC flow (Figure 2) on top of the
     one-hop ranking, still k triples in total                       -> condition two_hop
  4. saves everything, question by question, for all later steps.

Folder layout (this script lives in scripts/):
    <project>/
        .env                              deepinfra_api_key=<your key>
        scripts/subgraph_retrieval.py
        outputs/questions/<case>_<date>_<time>_questions.json
        outputs/kgs/<case>.json
        outputs/subgraphs/<case>/         results (created by this script)

Usage:
    python scripts/subgraph_retrieval.py                       # every case with questions and a KG
    python scripts/subgraph_retrieval.py --case 2026_BCSC_159  # one case
    python scripts/subgraph_retrieval.py --top-k 20            # another k (k is in every file name)

Outputs per case, in outputs/subgraphs/<case>/:
    <case>_k<k>_subgraph.json        one object per question: linking, full candidate
                                     ranking, one_hop list, two_hop list
    <case>_k<k>_run_settings.json    settings, inputs and summary of the run
    <case>_embeddings.npz            embedding cache (shared by all k; reruns make no API calls)
A case whose subgraph file for the chosen k already exists is skipped (use --overwrite).

Requirements:
    pip install openai python-dotenv numpy rapidfuzz nltk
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

import numpy as np
from dotenv import load_dotenv
from rapidfuzz import fuzz, process

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent  # project folder: the parent of scripts/
ENV_FILE = ROOT / ".env"
QUESTIONS_DIR = ROOT / "outputs" / "questions"
KG_DIR = ROOT / "outputs" / "kgs"
OUTPUT_DIR = ROOT / "outputs" / "subgraphs"

# Question files are named <case>_<YYYY-MM-DD>_<HHMM>_questions.json
QUESTIONS_FILE_PATTERN = re.compile(
    r"^(?P<case>.+)_\d{4}-\d{2}-\d{2}_\d{4}_questions\.json$"
)

# ---------------------------------------------------------------------------
# Settings (all recorded in the run settings file)
# ---------------------------------------------------------------------------
SCRIPT_VERSION = (
    "2.0.0"  # 2.0.0: full pipeline (one_hop and two_hop, all cases, configurable k)
)
DEFAULT_TOP_K = 10

PROVIDER = "DeepInfra"
API_BASE_URL = "https://api.deepinfra.com/v1/openai"
EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-8B"
API_KEY_NAME = "deepinfra_api_key"  # variable name in the .env file
EMBED_BATCH_SIZE = 32  # texts per API request

# Query instruction, in the format given on the model card.
# Only queries (questions) carry it; triples and node descriptions do not.
INSTRUCTION = (
    "Given a question about a court case, retrieve knowledge graph "
    "triples from that case that answer the question"
)
QUERY_TEMPLATE = "Instruct: {instruction}\nQuery:{question}"

FUZZY_THRESHOLD = 85  # rapidfuzz partial_ratio, for n-grams of 2+ words
GAP_FACTOR = 2.0  # largest gap must be >= 2 x average gap to cut

# Two-hop: the four Figure 2 paths, each a pair of stored triples sharing a middle node.
# Source = CitedCase (precedent), Statute or Regulation (legislation). DERIVES_FROM and
# ARISES_FROM are stored as inverse predicates and are read in reverse for traversal only.
#     P1  Source -> Rule -> Conclusion   (Rule, DERIVES_FROM, Source) + (Rule, LEADS_TO, Conclusion)
#     P2  Source -> Rule -> Fact         (Rule, DERIVES_FROM, Source) + (Rule, APPLIED_TO, Fact)
#     P3  Source -> Rule -> Issue        (Rule, DERIVES_FROM, Source) + (Rule, ADDRESSES, Issue)
#     P4  Rule -> Fact -> Issue          (Rule, APPLIED_TO, Fact)     + (Issue, ARISES_FROM, Fact)
# For a selected triple with relation R: (shared node of the selected triple: 's'/'o',
# partner relation, side of the partner on which the shared node sits, path name).
PARTNER_RULES = {
    "DERIVES_FROM": [
        ("s", "LEADS_TO", "s", "P1 Source->Rule->Conclusion"),
        ("s", "APPLIED_TO", "s", "P2 Source->Rule->Fact"),
        ("s", "ADDRESSES", "s", "P3 Source->Rule->Issue"),
    ],
    "LEADS_TO": [("s", "DERIVES_FROM", "s", "P1 Source->Rule->Conclusion")],
    "APPLIED_TO": [
        ("s", "DERIVES_FROM", "s", "P2 Source->Rule->Fact"),
        ("o", "ARISES_FROM", "o", "P4 Rule->Fact->Issue"),
    ],
    "ADDRESSES": [("s", "DERIVES_FROM", "s", "P3 Source->Rule->Issue")],
    "ARISES_FROM": [("o", "APPLIED_TO", "o", "P4 Rule->Fact->Issue")],
    # CITES and REFERENCES start at the Case node, which is not in Figure 2: no partner
}

# Text removed from labels before they are embedded or injected
CITATION_PATTERN = re.compile(r"\s*\[[^\]]*\]")  # [16], [5(a)], [19-21]
NOTE_PATTERN = re.compile(r"\s*\(not independently verified\)", re.IGNORECASE)
TOKEN_PATTERN = re.compile(r"[^\W_]+")  # letters/digits, any language


# ---------------------------------------------------------------------------
# Case discovery
# ---------------------------------------------------------------------------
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


def sha256(path: Path) -> str:
    """File hash, recorded so a run can be tied to the exact inputs it used."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    """Path relative to the project folder, for messages and settings."""
    return str(path.relative_to(ROOT))


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------
def clean_label(label: str) -> str:
    """Remove paragraph citations and construction notes; tidy spacing."""
    text = NOTE_PATTERN.sub("", CITATION_PATTERN.sub("", label))
    text = re.sub(r"\s+([.,;:])", r"\1", text)  # "dismissed ." -> "dismissed."
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> list[str]:
    """Normalization for matching only: lowercase, punctuation removed."""
    return TOKEN_PATTERN.findall(text.lower())


def format_triple(subject: str, relation: str, obj: str) -> str:
    """Quoted tuple. json.dumps escapes quotes inside labels and keeps accents."""
    q = lambda s: json.dumps(s, ensure_ascii=False)
    return f"({q(subject)}, {q(relation)}, {q(obj)})"


def nltk_version() -> str:
    """Installed NLTK version (its English stopword list differs between versions)."""
    import nltk

    return nltk.__version__


def load_stopwords() -> set[str]:
    """NLTK English stopword list (downloaded once if missing)."""
    import nltk

    try:
        from nltk.corpus import stopwords

        return set(stopwords.words("english"))
    except LookupError:
        if not nltk.download("stopwords", quiet=True):
            sys.exit(
                "Could not download NLTK stopwords. Run once: python -m nltk.downloader stopwords"
            )
        from nltk.corpus import stopwords

        return set(stopwords.words("english"))


# ---------------------------------------------------------------------------
# Knowledge graph
# ---------------------------------------------------------------------------
class KnowledgeGraph:
    """Nodes, triples and lookup tables for one case KG."""

    def __init__(self, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))

        # Nodes: original label kept for tracing; cleaned label used everywhere else
        self.nodes = {}
        for v in data["vertices_"]:
            clean = clean_label(v["label_"])
            tokens = tokenize(clean)
            self.nodes[v["id_"]] = {
                "type": v["type_"],
                "label": v["label_"],
                "clean": clean,
                "norm": " ".join(tokens),  # normalized copy for fuzzy matching
                "tokens": set(tokens),  # for exact single-word matching
            }

        # Triples in stored direction (from_ -> to_), skipping edges to unknown nodes
        self.triples = []
        for r in data["relations_"]:
            s, o = r["from_"], r["to_"]
            if s not in self.nodes or o not in self.nodes:
                print(f"  warning: skipped {r['id_']} (unknown node)", file=sys.stderr)
                continue
            self.triples.append(
                {
                    "id": r["id_"],
                    "s": s,
                    "r": r["type_"],
                    "o": o,
                    "text": format_triple(
                        self.nodes[s]["clean"], r["type_"], self.nodes[o]["clean"]
                    ),
                }
            )
        self.triples.sort(key=lambda t: t["id"])  # fixed order = reproducible ties

        # Triples touching each node, in either direction (one hop)
        self.by_node = defaultdict(list)
        for i, t in enumerate(self.triples):
            self.by_node[t["s"]].append(i)
            if t["o"] != t["s"]:
                self.by_node[t["o"]].append(i)

        # (node, side, relation) -> triples, for two-hop path partners
        self.by_side = defaultdict(list)
        for i, t in enumerate(self.triples):
            self.by_side[(t["s"], "s", t["r"])].append(i)
            self.by_side[(t["o"], "o", t["r"])].append(i)

    def description(self, node_id: str) -> str:
        """A node's description for disambiguation: its own one-hop triples."""
        return "\n".join(self.triples[i]["text"] for i in self.by_node[node_id])

    def path_partners(self, idx: int) -> list[tuple[int, str]]:
        """Every triple forming a Figure 2 path with triple idx: (partner index, path name)."""
        t = self.triples[idx]
        return [
            (j, path)
            for shared, rel, side, path in PARTNER_RULES.get(t["r"], [])
            for j in self.by_side[(t[shared], side, rel)]
            if j != idx
        ]


# ---------------------------------------------------------------------------
# Embeddings (DeepInfra API with a local cache)
# ---------------------------------------------------------------------------
class EmbeddingStore:
    """Embeds texts once and reuses cached vectors; vectors are L2-normalized."""

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.vectors: dict[str, np.ndarray] = {}
        self.new_count = 0
        self._client = None
        if cache_path.exists():
            data = np.load(cache_path, allow_pickle=False)
            if (
                str(data["model"]) == EMBEDDING_MODEL
            ):  # ignore a cache from another model
                self.vectors = dict(zip(data["texts"].tolist(), data["vectors"]))

    def _api(self):
        """Create the API client on first use (no key needed if everything is cached)."""
        if self._client is None:
            from openai import OpenAI

            load_dotenv(ENV_FILE)
            key = os.getenv(API_KEY_NAME)
            if not key:
                sys.exit(f"No API key: add a line '{API_KEY_NAME}=...' to {ENV_FILE}")
            self._client = OpenAI(
                api_key=key, base_url=API_BASE_URL, max_retries=5, timeout=120
            )
        return self._client

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """One API request. Kept separate so it can be replaced in tests."""
        resp = self._api().embeddings.create(
            model=EMBEDDING_MODEL, input=texts, encoding_format="float"
        )
        return [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]

    def ensure(self, texts) -> None:
        """Embed every text not yet in the cache, in batches."""
        missing = sorted({t for t in texts if t not in self.vectors})
        for start in range(0, len(missing), EMBED_BATCH_SIZE):
            batch = missing[start : start + EMBED_BATCH_SIZE]
            vecs = np.asarray(self.embed_batch(batch), dtype=np.float32)
            vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
            self.vectors.update(zip(batch, vecs))
            print(
                f"  embedded {min(start + EMBED_BATCH_SIZE, len(missing))}/{len(missing)}"
            )
        self.new_count += len(missing)

    def get(self, text: str) -> np.ndarray:
        return self.vectors[text]

    def matrix(self, texts: list[str]) -> np.ndarray:
        return np.stack([self.vectors[t] for t in texts])

    def save(self) -> None:
        texts = sorted(self.vectors)
        np.savez_compressed(
            self.cache_path,
            model=np.array(EMBEDDING_MODEL),
            texts=np.array(texts),
            vectors=self.matrix(texts),
        )

    @property
    def dimension(self) -> int | None:
        return len(next(iter(self.vectors.values()))) if self.vectors else None


# ---------------------------------------------------------------------------
# Entity linking: mention detection and candidate generation (string matching)
# ---------------------------------------------------------------------------
def detect_mentions(
    question: str, kg: KnowledgeGraph, stopwords: set[str]
) -> list[dict]:
    """
    Split the question into n-grams of every length and match them inside node labels.
      - n-grams starting or ending with a stopword are skipped (so single stopwords never link)
      - 1-word n-grams: exact whole-word match
      - 2+ word n-grams: fuzzy partial match >= FUZZY_THRESHOLD, only against labels at
        least as long as the n-gram (the n-gram must fit inside the label)
    Returns one entry per matching n-gram with its candidate nodes.
    """
    words = tokenize(question)
    ngrams = {
        " ".join(words[i : i + n])
        for n in range(1, len(words) + 1)
        for i in range(len(words) - n + 1)
        if words[i] not in stopwords and words[i + n - 1] not in stopwords
    }

    mentions = []
    for ngram in sorted(ngrams, key=lambda g: (-len(g.split()), g)):  # longest first
        n_words = len(ngram.split())
        if n_words == 1:
            hits = [
                (nid, "exact", 100.0)
                for nid, nd in kg.nodes.items()
                if ngram in nd["tokens"]
            ]
        else:
            choices = {
                nid: nd["norm"]
                for nid, nd in kg.nodes.items()
                if len(nd["norm"]) >= len(ngram)
            }
            hits = [
                (nid, "exact" if score == 100 else "fuzzy", round(score, 1))
                for _, score, nid in process.extract(
                    ngram,
                    choices,
                    scorer=fuzz.partial_ratio,
                    score_cutoff=FUZZY_THRESHOLD,
                    limit=None,
                )
            ]
        if hits:
            mentions.append(
                {
                    "mention": ngram,
                    "n_words": n_words,
                    "candidates": [
                        {"node_id": nid, "match": m, "match_score": s}
                        for nid, m, s in sorted(hits)
                    ],
                }
            )
    return mentions


# ---------------------------------------------------------------------------
# Entity linking: disambiguation (largest-gap cut)
# ---------------------------------------------------------------------------
def largest_gap_cut(scores: list[float]) -> int:
    """
    Given scores sorted high to low, return how many candidates to keep.
    Keep all if there are 2 or fewer, or if the largest gap between neighbours is
    less than GAP_FACTOR x the average gap (no clear break). Otherwise cut at the gap.
    """
    if len(scores) <= 2:
        return len(scores)
    gaps = [a - b for a, b in zip(scores, scores[1:])]
    largest = max(gaps)
    if largest <= 0 or largest < GAP_FACTOR * (sum(gaps) / len(gaps)):
        return len(scores)
    return gaps.index(largest) + 1


def disambiguate(
    mentions: list[dict],
    query_vec: np.ndarray,
    kg: KnowledgeGraph,
    store: EmbeddingStore,
) -> dict:
    """
    Score each mention's candidates (node description vs question), cut at the largest
    gap, and return the linked nodes with how they were linked. Annotates each mention
    candidate in place with its score and kept flag.
    """
    linked = {}
    for m in mentions:
        for c in m["candidates"]:
            c["disambiguation_score"] = float(
                store.get(kg.description(c["node_id"])) @ query_vec
            )
        m["candidates"].sort(key=lambda c: (-c["disambiguation_score"], c["node_id"]))
        keep = largest_gap_cut([c["disambiguation_score"] for c in m["candidates"]])
        for rank, c in enumerate(m["candidates"]):
            c["kept"] = rank < keep
            c["disambiguation_score"] = round(c["disambiguation_score"], 4)
            if c["kept"]:
                node = linked.setdefault(
                    c["node_id"],
                    {
                        "id": c["node_id"],
                        "type": kg.nodes[c["node_id"]]["type"],
                        "via": [],
                    },
                )
                node["via"].append(
                    {
                        "mention": m["mention"],
                        "match": c["match"],
                        "match_score": c["match_score"],
                        "disambiguation_score": c["disambiguation_score"],
                    }
                )
    return linked


# ---------------------------------------------------------------------------
# Triple selection: one_hop (top k) and two_hop (path completion)
# ---------------------------------------------------------------------------
def tie_key(kg: KnowledgeGraph, idx: int) -> str:
    return kg.triples[idx]["id"]


def select_two_hop(
    ranked: list[int], scores: np.ndarray, kg: KnowledgeGraph, top_k: int
) -> list[dict]:
    """
    Walk the one-hop ranking; each selected triple on a Figure 2 path brings in its
    best-scoring path partner, placed right after it. Stop at top_k triples.
    """
    chosen, seen = [], set()
    for idx in ranked:
        if len(chosen) >= top_k:
            break
        if idx in seen:  # already added as a partner
            continue
        chosen.append(
            {"idx": idx, "entered": "one_hop", "partner_of": None, "path": None}
        )
        seen.add(idx)
        if len(chosen) >= top_k:
            break
        options = [(j, path) for j, path in kg.path_partners(idx) if j not in seen]
        if options:  # same score and tie rule as one_hop
            best, path = min(options, key=lambda o: (-scores[o[0]], tie_key(kg, o[0])))
            chosen.append(
                {"idx": best, "entered": "path", "partner_of": idx, "path": path}
            )
            seen.add(best)
    return chosen


def triple_record(kg: KnowledgeGraph, idx: int, score: float, rank: int) -> dict:
    t = kg.triples[idx]
    return {
        "rank": rank,
        "score": round(score, 4),
        "relation_id": t["id"],
        "triple": t["text"],
        "ids": [t["s"], t["r"], t["o"]],
    }


def retrieve(
    question: dict,
    kg: KnowledgeGraph,
    store: EmbeddingStore,
    triple_matrix: np.ndarray,
    top_k: int,
) -> dict:
    """Run linking and retrieval for one question and build its output record."""
    query_vec = store.get(
        QUERY_TEMPLATE.format(instruction=INSTRUCTION, question=question["question"])
    )
    scores = triple_matrix @ query_vec  # cosine: vectors are normalized

    mentions = question["_mentions"]
    fallback = not mentions
    if fallback:
        linked, candidate_idx = {}, range(len(kg.triples))  # every triple in the KG
    else:
        linked = disambiguate(mentions, query_vec, kg, store)
        candidate_idx = sorted({i for nid in linked for i in kg.by_node[nid]})

    # One-hop ranking: score high to low, ties broken by relation id
    ranked = sorted(candidate_idx, key=lambda i: (-scores[i], tie_key(kg, i)))
    candidates = [
        triple_record(kg, i, float(scores[i]), r + 1) for r, i in enumerate(ranked)
    ]
    one_hop_set = set(ranked[:top_k])

    two_hop = []
    for rank, sel in enumerate(select_two_hop(ranked, scores, kg, top_k), start=1):
        row = triple_record(kg, sel["idx"], float(scores[sel["idx"]]), rank)
        row["entered"] = sel["entered"]
        row["path"] = sel["path"]
        row["partner_of"] = (
            kg.triples[sel["partner_of"]]["id"]
            if sel["partner_of"] is not None
            else None
        )
        row["in_one_hop"] = sel["idx"] in one_hop_set
        two_hop.append(row)

    return {
        "question_id": question["id"],
        "question": question["question"],
        "linking": {
            "fallback_used": fallback,
            "n_linked_nodes": len(linked),
            "linked_nodes": sorted(linked.values(), key=lambda n: n["id"]),
            "mentions": mentions,
        },
        "n_candidates": len(candidates),
        "one_hop": candidates[:top_k],
        "two_hop": two_hop,
        "candidates": candidates,
    }


# ---------------------------------------------------------------------------
# One case
# ---------------------------------------------------------------------------
def run_case(
    case: str,
    q_path: Path,
    kg_path: Path,
    top_k: int,
    stopwords: set[str],
    overwrite: bool,
    embed_batch=None,
) -> str:
    """Retrieve both conditions for every question of one case. Returns a status word."""
    out_dir = OUTPUT_DIR / case
    subgraph_path = out_dir / f"{case}_k{top_k}_subgraph.json"
    settings_path = out_dir / f"{case}_k{top_k}_run_settings.json"
    if subgraph_path.exists() and not overwrite:
        print(
            f"{case}: skipped, {rel(subgraph_path)} exists (use --overwrite to replace it)"
        )
        return "skipped"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"{case}: k = {top_k}")
    kg = KnowledgeGraph(kg_path)
    questions = json.loads(q_path.read_text(encoding="utf-8"))
    print(
        f"  {len(kg.nodes)} nodes, {len(kg.triples)} triples, {len(questions)} questions"
    )

    # 1. Mention detection for all questions (string matching only, no API)
    for q in questions:
        q["_mentions"] = detect_mentions(q["question"], kg, stopwords)

    # 2. Embed everything needed in one pass: queries, all triples, candidate node descriptions
    store = EmbeddingStore(out_dir / f"{case}_embeddings.npz")
    if embed_batch is not None:  # test hook
        store.embed_batch = embed_batch
    queries = [
        QUERY_TEMPLATE.format(instruction=INSTRUCTION, question=q["question"])
        for q in questions
    ]
    descriptions = {
        kg.description(c["node_id"])
        for q in questions
        for m in q["_mentions"]
        for c in m["candidates"]
    }
    store.ensure(queries + [t["text"] for t in kg.triples] + sorted(descriptions))
    store.save()
    triple_matrix = store.matrix([t["text"] for t in kg.triples])

    # 3. Linking and retrieval, question by question
    records = [
        {"case": case, **retrieve(q, kg, store, triple_matrix, top_k)}
        for q in questions
    ]
    records.sort(key=lambda r: r["question_id"])

    # 4. Save results and run settings
    subgraph_path.write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths = defaultdict(int)
    for r in records:
        for t in r["two_hop"]:
            if t["path"]:
                paths[t["path"]] += 1
    settings = {
        "script_version": SCRIPT_VERSION,
        "run_date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "case": case,
        "top_k": top_k,
        "inputs": {
            "kg_file": rel(kg_path),
            "kg_sha256": sha256(kg_path),
            "questions_file": rel(q_path),
            "questions_sha256": sha256(q_path),
        },
        "embedding": {
            "provider": PROVIDER,
            "base_url": API_BASE_URL,
            "model": EMBEDDING_MODEL,
            "dimension": store.dimension,
            "query_instruction": INSTRUCTION,
            "query_template": QUERY_TEMPLATE,
            "documents_have_instruction": False,
            "similarity": "cosine (L2-normalized vectors)",
            "new_embeddings_this_run": store.new_count,
            "cached_embeddings_total": len(store.vectors),
        },
        "linking": {
            "ngram_lengths": "1 to full question length",
            "stopwords": f"NLTK {nltk_version()} English ({len(stopwords)} words); "
            "n-grams starting or ending with one are skipped",
            "single_word_match": "exact whole word",
            "multi_word_match": f"rapidfuzz partial_ratio >= {FUZZY_THRESHOLD}, labels at least as long as the n-gram",
            "label_cleaning": "paragraph citations [..] and '(not independently verified)' removed",
            "disambiguation": f"largest-gap cut; keep all if <= 2 candidates or largest gap < {GAP_FACTOR} x average gap",
            "linked_node_cap": None,
            "fallback": "all triples of the KG scored when no n-gram matches",
        },
        "conditions": {
            "one_hop": f"one-hop triples around linked nodes (both directions, stored direction kept), "
            f"ranked by cosine similarity to the question; top {top_k}; ties by relation id",
            "two_hop": f"walk the one_hop ranking; each selected triple on a Figure 2 path brings its "
            f"best-scoring path partner right after it; stop at {top_k} triples",
            "two_hop_paths": "P1 Source->Rule->Conclusion, P2 Source->Rule->Fact, P3 Source->Rule->Issue, "
            "P4 Rule->Fact->Issue; Source = CitedCase, Statute or Regulation; "
            "DERIVES_FROM and ARISES_FROM read in reverse for traversal only",
            "partner_rules": {
                r: [
                    {"shared_node": s, "partner_relation": pr, "path": p}
                    for s, pr, _, p in rules
                ]
                for r, rules in PARTNER_RULES.items()
            },
        },
        "summary": {
            "nodes": len(kg.nodes),
            "triples": len(kg.triples),
            "questions": len(records),
            "fallback_questions": [
                r["question_id"] for r in records if r["linking"]["fallback_used"]
            ],
            "median_linked_nodes": float(
                np.median([r["linking"]["n_linked_nodes"] for r in records])
            ),
            "median_candidates": float(np.median([r["n_candidates"] for r in records])),
            "questions_with_fewer_than_k_candidates": [
                r["question_id"] for r in records if r["n_candidates"] < top_k
            ],
            "two_hop_partners_by_path": dict(sorted(paths.items())),
            "two_hop_triples_not_in_one_hop": sum(
                not t["in_one_hop"] for r in records for t in r["two_hop"]
            ),
        },
    }
    settings_path.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"  saved {rel(subgraph_path)}")
    return "done"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def positive_int(value: str) -> int:
    k = int(value)
    if k < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return k


def main(embed_batch=None):
    p = argparse.ArgumentParser(
        description="Sub-graph retrieval (one_hop and two_hop) for every case."
    )
    p.add_argument("--case", help="run only this case, e.g. 2026_BCSC_159")
    p.add_argument(
        "--top-k",
        type=positive_int,
        default=DEFAULT_TOP_K,
        help=f"triples kept per question and condition (default {DEFAULT_TOP_K})",
    )
    p.add_argument(
        "--overwrite", action="store_true", help="replace existing results for this k"
    )
    args = p.parse_args()

    cases = find_cases()
    if args.case:
        if args.case not in cases:
            sys.exit(f"No questions file for case {args.case} in {rel(QUESTIONS_DIR)}/")
        cases = {args.case: cases[args.case]}
    if not cases:
        sys.exit(f"No questions files found in {rel(QUESTIONS_DIR)}/")

    stopwords = load_stopwords()
    status = defaultdict(list)
    for case, q_path in cases.items():
        kg_path = KG_DIR / f"{case}.json"
        if not kg_path.exists():
            print(f"{case}: skipped, no KG at {rel(kg_path)}")
            status["no KG"].append(case)
            continue
        status[
            run_case(
                case,
                q_path,
                kg_path,
                args.top_k,
                stopwords,
                args.overwrite,
                embed_batch,
            )
        ].append(case)

    print(
        f"\n{len(cases)} cases: {len(status['done'])} retrieved, "
        f"{len(status['skipped'])} skipped (already done), {len(status['no KG'])} without a KG"
    )
    if status["no KG"]:
        print(f"  without a KG: {', '.join(status['no KG'])}")


if __name__ == "__main__":
    main()
