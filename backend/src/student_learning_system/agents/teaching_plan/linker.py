"""Deterministic suggestions only. Never persist or charge lessons here."""

import re

from .validator import canonical

EXPLICIT_MATCH_SCORE = 700
STAGES = {
    "first_taught": "new_lesson",
    "reviewed_consolidated": "review_consolidate",
    "drilled_practiced": "drill_practice",
}
PREVIEW = re.compile(
    r"预告|下(?:一)?(?:次|节|堂)|后面|后续|以后|将要|接下来(?:要|会|将)|下周|计划(?:学习|讲)|明天|未来"
)
NOT_TAUGHT = re.compile(
    r"预习|计划|将(?:讲解|学习|安排)|(?:没|未|尚未|没有)(?:开始)?(?:讲|学|教|授)|上(?:一)?节课(?:讲过|学过|讲了|学了)"
)


def suggested_status(current, relation):
    if relation == "new_lesson" and current == "pending":
        return "completed"
    if relation == "review_consolidate" and current in ("pending", "in_progress"):
        return "completed"
    return None


def overrun(actual, planned):
    if round(actual, 8) > planned:
        return f"实际已授 {actual:g} 课时 > 计划 {planned:g} 课时，是否顺便记录一条教学调整？"
    return None


def _score(item, chapter, points):
    topic = canonical(item.topic)
    chapters = {canonical(c) for c in item.normalized_chapters}
    tags = {canonical(c) for c in item.key_points}
    if chapter and chapter == topic:
        return 1000
    if chapter and chapter in chapters:
        return 900
    if chapter in tags or topic in points or chapters & points:
        return 800
    if points & tags:
        return EXPLICIT_MATCH_SCORE + len(points & tags)
    return max(
        (len(k) for k in (chapters | tags | {topic}) if len(k) >= 2 and k in chapter), default=0
    )


def _raw_events(raw, *, confirmed_only=False):
    for sentence in re.split(r"[。！？；;\n]", raw):
        taught = PREVIEW.split(sentence, 1)[0]
        if confirmed_only and NOT_TAUGHT.search(taught):
            continue
        for part in re.split(r"(?=下半节|下半堂|开始学习|新授|随后学习)", taught):
            if not part.strip():
                continue
            relation = "manual_link"
            if re.search("批改|讲评|复习|巩固|回顾|订正", part):
                relation = "review_consolidate"
            elif re.search("开始学|新授|新课|初学|学习|讲授|讲解|初次|本节课?内容|授课内容", part):
                relation = "new_lesson"
            elif re.search("练习|刷题|训练", part):
                relation = "drill_practice"
            titles = re.findall("《([^》]+)》", part)
            # Split unquoted chapter lists, but keep exercises in parentheses together.
            topics = re.split(r"[、,，]", re.sub(r"[（(][^）)]*[）)]", "", part))
            for topic in titles or topics:
                yield canonical(topic), set(), relation


def match(plan, event, *, confirmed_only=False, include_score=False):
    if plan is None or not plan.items:
        return []
    events = (event.get("lesson_extract") or {}).get("teaching_events") or []
    if events and not confirmed_only:
        # Never fall back to raw text when all structured events are previews.
        evidence = (
            (
                canonical(e["chapter"]),
                {canonical(k) for k in e.get("kp_names", [])},
                STAGES[e["teaching_stage"]],
            )
            for e in events
            if e["teaching_stage"] != "preview_mentioned" and e["teaching_stage"] in STAGES
        )
    else:
        evidence = _raw_events(
            event.get("raw_note") or event.get("text") or "", confirmed_only=confirmed_only
        )
    hits = {}
    for chapter, points, relation in evidence:
        scored = [(_score(item, chapter, points), item) for item in plan.items]
        score, item = max(scored, key=lambda pair: pair[0])
        if confirmed_only:
            if score < 3 or sum(rating == score for rating, _ in scored) != 1:
                continue
            if relation != "new_lesson" and not (
                relation in ("review_consolidate", "drill_practice")
                and re.search(r"复习|巩固|讲评|训练|练习|刷题|冲刺", item.topic)
            ):
                continue
        if score and item.seq not in hits:
            hits[item.seq] = dict(
                seq=item.seq,
                topic=item.topic,
                relation_type=relation,
                current_status=item.status,
                suggested_status=suggested_status(item.status, relation),
            )
            if include_score:
                hits[item.seq]["score"] = score
    return list(hits.values())
