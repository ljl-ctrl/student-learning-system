"""Teacher annotations are the only source of achieved scores."""

import re
import unicodedata
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from .report import Gradient, ModuleRow, PaperReport, TypeRow


class PaperError(ValueError):
    pass


_NUMBER = r"(\d+(?:\.\d+)?)"
_SEPARATOR = r"\s*[:=为是]?\s*"
_PAIR = re.compile(r"(?<![\d./])" + _NUMBER + r"\s*/\s*" + _NUMBER + r"(?![\d./])")
_LIST = r"(?:第\s*)?\d+(?:\s*题)?(?:\s*(?:[,、和及与]|\s)\s*(?:第\s*)?\d+(?:\s*题)?)*"
_WRONG = re.compile(
    rf"(?:错题(?:题号|为|是|有)?|错了|错误的?题目(?:是|有)?|做错的题(?:目)?|错在|错题号|错的题(?:目)?(?:是|有)?)\s*:?\s*({_LIST})"
    rf"|({_LIST})\s*(?:都|做)?(?:错|扣|失分|丢|没做|不会|漏做)"
)


def wrong_questions(notes):
    notes = unicodedata.normalize("NFKC", notes)
    notes = re.sub(
        r"(错题(?:号)?|错了|错在)\s*:?\s*(\d+(?:/\d+)+)",
        lambda m: m[1] + m[2].replace("/", "、"),
        notes,
    )
    notes = _PAIR.sub("；", notes)
    notes = re.sub(
        r"(?:满分|总分|得分|实得|实考|成绩|失分|扣分|总分值)\s*[:=为是]?\s*\d+(?:\.\d+)?\s*分?",
        "；",
        notes,
    )
    numbers = set()
    for before, after in _WRONG.findall(notes):
        numbers.update(re.findall(r"\d+", before or after))
    if not numbers or re.search(r"错题|错了|错的题|错误的?题目", notes):
        numbers.update(
            re.findall(r"(?:第\s*|(?<=[,、;；]))\s*(\d+)\s*题(?!\s*(?:正确|对|全对))", notes)
        )
    if re.fullmatch(rf"[；,\s]*{_LIST}[。；,\s]*", notes):
        numbers.update(re.findall(r"\d+", notes))
    return numbers


def decimal(value):
    return Decimal(str(value))


def pct(part, total):
    return float((decimal(part) * 100 / decimal(total)).quantize(Decimal("0.1"), ROUND_HALF_UP))


def _read(label, text):
    match = re.search(label + _SEPARATOR + _NUMBER, text)
    return decimal(match[1]) if match else None


def teacher_marks(body):
    notes = unicodedata.normalize("NFKC", body.wrong_notes)
    # Pasted exam questions may contain fractions. Only accept explicitly labelled
    # marks in that field. Never read a score from the PDF text layer.
    pasted = unicodedata.normalize("NFKC", "" if body.pdf_base64 else body.paper_text)
    notes += "\n" + "\n".join(
        line
        for line in pasted.splitlines()
        if re.search(r"老师标注|补充说明|实得|实考|卷面得分|实际得分", line)
        or (not body.images and "错题" in line and _PAIR.search(line))
    )
    total = _read(r"(?:满分|试卷总分|总分值)", notes)
    got = _read(r"(?:实得分?|实际得分|实考(?:得分|分数)?|考了|卷面得分|(?<!题)得分|成绩)", notes)
    labelled = _read(r"(?:总分)", notes)
    if labelled is not None:
        if (
            got is None
            and (total is not None or body.full_score is not None)
            and labelled != (total if total is not None else decimal(body.full_score))
        ):
            got = labelled
        elif total is None:
            total = labelled
    lost = _read(r"(?:总计失分|总失分|共失分|合计失分|总扣分|共扣|(?:^|[\n,;。])\s*失分)", notes)
    for match in _PAIR.finditer(notes):
        first, second = map(decimal, match.groups())
        if re.search(r"(?:第|题号|[Qq])\s*$", notes[: match.start()]) or re.match(
            r"\s*题", notes[match.end() :]
        ):
            continue
        if re.search(r"(?:错题|错了|错在)\s*:?\s*$", notes[: match.start()]):
            continue
        if second >= 10 or re.search(
            r"(?:得分|成绩|实考|实得|分数)\s*:?\s*$", notes[: match.start()]
        ):
            got, total = first, second
            break
    if total is None and body.full_score is not None:
        total = decimal(body.full_score)
    if got is None and body.score is not None:
        got = decimal(body.score)
    return total, got, lost


def reconcile(report: PaperReport, body, grade):
    kpi, dist, archive = report.paper_kpi, report.knowledge_distribution, report.archive_meta
    total, got, lost = teacher_marks(body)
    marked = wrong_questions(body.wrong_notes)
    items = {}
    modules, types = defaultdict(list), defaultdict(list)
    levels = defaultdict(Decimal)
    for q in dist.items:
        q.q_no = re.sub(r"^第\s*|\s*题$", "", q.q_no)
        if not q.q_no or q.q_no in items:
            raise PaperError(f"题号为空或重复（{q.q_no}），请核对原卷并重试")
        items[q.q_no] = q
        modules[q.module].append(q)
        types[q.question_type].append(q)
        levels[q.difficulty] += decimal(q.score)
        q.status = "已标错" if q.q_no in marked else None
    if marked - items.keys():
        raise PaperError("标注的错题号未在试卷中找到，请核对题号后重试")
    calculated = sum(levels.values())
    if total is None:
        total = decimal(kpi.total_score) if kpi.total_score is not None else calculated
    if calculated != total:
        raise PaperError(
            f"逐题分值合计 {calculated:g} 分，与满分 {total:g} 分不符，请核对原卷并重试"
        )
    if got is not None:
        if lost is not None and got + lost != total:
            raise PaperError("实得分与失分之和不等于满分，请核对标注")
        lost = total - got
    elif lost is not None:
        got = total - lost
    if got is not None and not 0 <= got <= total:
        raise PaperError("实得分应在零分和满分之间，请核对标注")
    for q in items.values():
        q.ratio_pct = pct(q.score, total)
    # A wrong answer may receive partial credit. Never apportion the total loss.
    dist.module_breakdown, dist.question_types = [], []
    for name, rows in modules.items():
        score = sum(decimal(row.score) for row in rows)
        dist.module_breakdown.append(
            ModuleRow(
                module=name,
                score=score,
                ratio_pct=pct(score, total),
                got_score=None,
                lost_score=None,
            )
        )
    for name, rows in types.items():
        score = sum(decimal(row.score) for row in rows)
        dist.question_types.append(
            TypeRow(
                question_type=name,
                count=len(rows),
                score=score,
                score_rate=None,
                got_score=None,
                lost_score=None,
            )
        )
    # Distribute tenths by largest remainder so even 1/3 + 1/3 + 1/3 sums to 100%.
    ratios = [levels[name] * 1000 / total for name in ("基础", "中档", "压轴")]
    parts = [int(x) for x in ratios]
    for i in sorted(range(3), key=lambda i: parts[i] - ratios[i])[: 1000 - sum(parts)]:
        parts[i] += 1
    dist.difficulty_ratio = kpi.difficulty_ratio = Gradient(
        basic=parts[0] / 10, middle=parts[1] / 10, hard=parts[2] / 10
    )
    kpi.subject = archive.subject = body.subject
    kpi.actual_grade = archive.grade = grade
    archive.exam_type = kpi.exam_type
    kpi.total_score = archive.total_score = float(total)
    kpi.got_score = archive.got_score = None if got is None else float(got)
    kpi.lost_score = archive.lost_score = None if lost is None else float(lost)
    kpi.score_rate = None if got is None else pct(got, total)
    archive.difficulty = kpi.difficulty = float(
        decimal(kpi.difficulty).quantize(Decimal("0.1"), ROUND_HALF_UP)
    )
    kpi.question_structure = (
        "+".join(str(len(rows)) for rows in types.values()) + f"={len(items)} 题"
        if len(types) > 1
        else f"{len(items)} 题"
    )
    cards = {}
    for card in report.error_focus:
        card.q_no = re.sub(r"^第\s*|\s*题$", "", card.q_no)
        q = items.get(card.q_no)
        if not q or card.q_no in cards:
            raise PaperError("聚焦卡题号重复或与明细不一致，请重试")
        card.difficulty, card.question_type = q.difficulty, q.question_type
        cards[card.q_no] = card
    if marked - cards.keys() or (not cards and got != total):
        raise PaperError("模型未完整生成聚焦卡片，请重试")
    if marked:
        report.error_focus = [card for key, card in cards.items() if key in marked]
    return report
