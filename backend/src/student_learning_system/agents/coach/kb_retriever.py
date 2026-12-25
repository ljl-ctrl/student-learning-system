"""Local, dependency-free retrieval over the copied coach knowledge base."""

import json
import re
from functools import lru_cache
from pathlib import Path

from student_learning_system.core.prompt_loader import prompt_path

KB_ROOT = prompt_path("shared_kb/coach_kb")
LEARN_ROOT = prompt_path("shared_kb/coach_learn")

def _tokens(text):
    value = str(text or "").lower()
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", value)
    grams = []
    compact = "".join(words)
    for size in (2, 3):
        grams.extend(compact[i:i + size] for i in range(max(0, len(compact) - size + 1)))
    return set(words) | set(grams)

def _content(value):
    if isinstance(value, dict):
        chunks = [value.get(key, "") for key in ("title", "chapter", "section", "content", "summary", "key")]
        for block in value.get("blocks", []):
            if isinstance(block, dict):
                chunks.append(block.get("text", ""))
                chunks.extend(block.get("items", []))
        return " ".join(str(item) for item in chunks if item)
    return str(value or "")

@lru_cache(maxsize=1)
def _load():
    kb_index = json.loads(KB_ROOT.joinpath("_index.json").read_text(encoding="utf-8"))
    kb = {}
    for item in kb_index:
        path = KB_ROOT.joinpath(item["file"])
        doc = json.loads(path.read_text(encoding="utf-8"))
        kb[doc["id"]] = {**item, **doc, "_text": _content(doc)}
    consult = json.loads(LEARN_ROOT.joinpath("_index.json").read_text(encoding="utf-8"))
    manager = json.loads(LEARN_ROOT.joinpath("_mgr_index.json").read_text(encoding="utf-8"))
    learn = {"consultant": consult, "manager": manager}
    docs = {track: {} for track in learn}
    for track, items in learn.items():
        for item in items:
            docs[track][item["file"]] = json.loads(
                LEARN_ROOT.joinpath(item["file"]).read_text(encoding="utf-8")
            )
    return kb_index, kb, learn, docs

def search_kb(query: str, top_k: int = 3) -> list[dict]:
    query_tokens = _tokens(query)
    if not query_tokens:
        return []
    _, docs, _, _ = _load()
    ranked = []
    for doc in docs.values():
        fields = {
            "title": _tokens(doc.get("title")),
            "chapter": _tokens(doc.get("chapter")),
            "section": _tokens(doc.get("section")),
            "text": _tokens(doc.get("_text")),
        }
        score = (len(query_tokens & fields["title"]) * 5
                 + len(query_tokens & fields["chapter"]) * 3
                 + len(query_tokens & fields["section"]) * 3
                 + len(query_tokens & fields["text"]))
        if score <= 0:
            continue
        text = doc.get("content", "")
        positions = [text.lower().find(str(token)) for token in query_tokens if str(token) in text.lower()]
        start = max(0, min(positions) - 60) if positions else 0
        excerpt = re.sub(r"\s+", " ", text[start:start + 240]).strip()
        ranked.append({"id": doc["id"], "no": doc.get("no"), "title": doc.get("title", ""),
                       "chapter": doc.get("chapter", ""), "section": doc.get("section", ""),
                       "minutes": doc.get("minutes", 0), "score": score, "excerpt": excerpt})
    ranked.sort(key=lambda row: (-row["score"], row["no"] or 0))
    return ranked[:max(1, min(int(top_k), 20))]

def get_kb_doc(doc_id):
    _, docs, _, _ = _load()
    doc = docs.get(doc_id)
    if doc is None:
        return None
    return {key: value for key, value in doc.items() if not key.startswith("_")}

def list_learn_index(track: str):
    if track not in {"consultant", "manager"}:
        raise ValueError("track must be consultant or manager")
    _, _, learn, _ = _load()
    return learn[track]

def get_learn_lesson(track: str, filename: str):
    if track not in {"consultant", "manager"} or Path(filename).name != filename or not filename.endswith(".json"):
        return None
    _, _, _, docs = _load()
    return docs[track].get(filename)

def asset_counts():
    kb_index, _, learn, _ = _load()
    return {"kb_sections": len(kb_index), "learn_consultant": len(learn["consultant"]),
            "learn_manager": len(learn["manager"])}
