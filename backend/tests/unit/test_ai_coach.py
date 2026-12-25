"""Unit tests for the Jonny AI coach backend (assets, adapter, service, SSE, persistence)."""

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from student_learning_system.integrations import llm_gateway
from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import parent_meeting_store
from student_learning_system.repositories import profile_phase_c_store as phase_c_store
from student_learning_system.services import coach_kb_service, coach_service
from student_learning_system.services.coach_context_adapter import (
    MAX_BRIEF_CHARS,
    build_student_brief,
)

PROMPTS = Path(__file__).resolve().parents[2] / "src" / "student_learning_system" / "prompts"


def _sqlite_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    db.Base.metadata.create_all(engine)

    @contextmanager
    def _connect(_name=None, write=False):
        with Session(engine) as session:
            if write:
                with session.begin():
                    yield session
            else:
                yield session

    return engine, _connect


def _parse_sse(raw: str) -> list[tuple[str, object]]:
    events: list[tuple[str, object]] = []
    current_event = "message"
    for line in raw.splitlines():
        if line.startswith("event:"):
            current_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            payload = line.split(":", 1)[1].strip()
            events.append((current_event, json.loads(payload)))
    return events


def test_coach_prompts_and_assets_integrity():
    prompts_dir = PROMPTS / "coach"
    assert (PROMPTS / "shared_kb" / "coach_kb").is_dir()
    assert len(list((PROMPTS / "shared_kb" / "coach_kb").glob("*.json"))) == 135
    assert (PROMPTS / "shared_kb" / "coach_learn").is_dir()
    assert len(list((PROMPTS / "shared_kb" / "coach_learn").glob("*.json"))) == 26
    assert not (PROMPTS.parent / "resources" / "reference_banks").exists()
    assert (PROMPTS / "shared_kb" / "reference_banks" / "legacy_kp_names.json").is_file()

    for path in sorted(prompts_dir.iterdir()):
        if not path.is_file() or path.suffix not in {".txt", ".json"}:
            continue
        text = path.read_text(encoding="utf-8")
        assert "???" not in text, f"mojibake in {path.name}"
        assert "\ufffd" not in text, f"replacement char in {path.name}"
        assert not re.search(r"sk-[A-Za-z0-9]{16,}", text), f"secret leaked in {path.name}"

    bundle = coach_service.prompt_bundle()
    assert len(bundle["base"].splitlines()) >= 170
    assert len(bundle["consult"].splitlines()) >= 200
    assert len(bundle["record"].splitlines()) >= 400
    assert len(bundle["review"].splitlines()) >= 185
    assert "\\n" not in bundle["base"]
    assert "每一步该问什么" in bundle["base"]
    assert "价值怎么讲" in bundle["base"]
    assert bundle["consult"].startswith(bundle["base"])
    assert bundle["record"].startswith(bundle["base"])
    assert bundle["review"].startswith(bundle["base"])
    assert len(bundle["hints"]) == 6
    assert len(bundle["presets"]) == 4
    assert "【情绪：XX】" in bundle["train_tpl"]

    counts = coach_kb_service.asset_counts()
    assert counts["kb_sections"] == 133
    assert counts["learn_consultant"] == 12
    assert counts["learn_manager"] == 12


def test_kb_search_hits_relevant_slices():
    for query in ("太贵", "回去商量", "外呼"):
        results = coach_kb_service.search_kb(query, top_k=3)
        assert len(results) == 3
        assert all({"id", "title", "chapter", "score", "excerpt"} <= set(row) for row in results)
        assert results[0]["score"] > 0

    doc = coach_kb_service.get_kb_doc("sec_001")
    assert doc is not None and "不要急着卖课" in doc["title"]
    assert coach_kb_service.get_learn_lesson("consultant", "../secret.json") is None
    assert coach_kb_service.get_learn_lesson("manager", "mgr_1.json") is not None


def test_coach_service_prompts_window_and_emotion():
    train_sys = coach_service.build_train_sys(
        {
            "cs_stuName": "小雨",
            "cs_grade": "初三",
            "cs_role": "妈妈",
            "cs_parName": "王女士",
            "cs_parJob": "会计",
            "cs_budget": "价格敏感",
            "cs_situation": "数学 80",
            "cs_concern": "怕没效果",
        }
    )
    assert "43岁" in train_sys
    assert "观望、防备、犹豫、感兴趣、信任、反感" in train_sys

    emotion = coach_service.extract_emotion("我再想想吧。\n【情绪：犹豫】")
    assert emotion == {"label": "犹豫", "raw": "【情绪：犹豫】"}
    assert coach_service.extract_emotion("没有情绪标签") is None

    long_history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"消息{i}-" + "内容" * 40}
        for i in range(24)
    ]
    slid = coach_service.sliding_history(long_history)
    assert slid[0]["role"] == "system"
    assert "前情摘要" in slid[0]["content"]
    assert len(slid[1:]) == 16

    msgs = coach_service.build_messages(
        "train",
        view_state="coach",
        case_data={"cs_stuName": "小雨"},
        history=[{"role": "user", "content": "接下来怎么问"}],
        recent_6000_chars="顾问：你好",
        kb_refs=coach_kb_service.search_kb("价格", top_k=2),
    )
    assert msgs[0]["content"].count("你是「Jonny」，问学未来的谈单教练。") == 1
    assert "【参考知识库切片" in msgs[0]["content"]


def _seed_student(session: Session, student_id: str, *, name: str, grade: str, school: str, campus: str, stage: str, core_needs: str = "", guardian_name: str = "家长", subjects: list[str] | None = None) -> dict:
    profile = {
        "id": student_id,
        "name": name,
        "grade": grade,
        "school": school,
        "campus": campus,
        "subjects": subjects or ["数学"],
        "guardian_name": guardian_name,
        "guardian_phone": "13800001111",
        "core_needs": core_needs,
        "owner": "班主任A",
        "consultant": "顾问A",
        "stage": stage,
        "status": stage,
        "textbook": "人教版",
    }
    session.add(
        db.Student(
            student_number=int(student_id[1:]),
            id=student_id,
            profile=json.dumps(profile, ensure_ascii=False),
            status=stage,
        )
    )
    session.flush()
    return profile


def test_student_context_adapter_caps_and_new_prospect_fallback():
    _, connect = _sqlite_session_factory()
    with connect(write=True) as session:
        prospect = _seed_student(
            session, "S901", name="新潜客", grade="初一", school="示例中学", campus="中心校区", stage="consulting", core_needs=""
        )
        heavy = _seed_student(
            session, "S902", name="老生", grade="初二", school="实验中学", campus="中心校区", stage="enrolled",
            core_needs="函数总是丢分，想稳住前二十。", subjects=["数学", "英语"],
        )
        for i in range(10):
            domain.add_followup(
                session,
                heavy["id"],
                {
                    "kind": "followup",
                    "occurred_on": f"2026-11-{i + 1:02d}",
                    "channel": "微信",
                    "content": f"跟进第{i + 1}次：" + "家长说价格偏高需要沟通细节。" * 15,
                },
            )
            domain.add_followup(
                session,
                heavy["id"],
                {
                    "kind": "trial",
                    "occurred_on": f"2026-11-{i + 1:02d}",
                    "channel": "线下",
                    "content": f"体验课第{i + 1}次：" + "一次函数图像理解尚可，应用题卡住。" * 15,
                },
            )
        for i in range(4):
            parent_meeting_store.save_report(
                session,
                heavy["id"],
                "班主任A",
                {
                    "meeting_date": f"2026-11-{i + 10:02d}",
                    "subject": "数学",
                    "plan_id": None,
                    "meeting_goal": "routine_care",
                    "request": {},
                    "source_summary": {},
                    "parent_report": {},
                    "teacher_brief": {},
                },
            )

        events_before = len(domain.events(session, heavy["id"], include_demo=False))
        p_ctx = build_student_brief(session, prospect["id"])
        assert p_ctx is not None
        assert "暂未录入" in p_ctx["brief_text"]
        assert "暂无课包记录" in p_ctx["brief_text"]
        assert p_ctx["counts"]["lessons"] == 0

        h_ctx = build_student_brief(session, heavy["id"])
        assert h_ctx is not None
        assert len(h_ctx["brief_text"]) <= MAX_BRIEF_CHARS
        assert h_ctx["counts"]["lessons"] == 10
        assert h_ctx["counts"]["followups"] == 10
        assert h_ctx["brief_text"].count("[trial]") <= 6
        assert h_ctx["brief_text"].count("[followup]") <= 5
        assert len(domain.events(session, heavy["id"], include_demo=False)) == events_before


def test_coach_api_sse_save_followup_and_campus_isolation(monkeypatch):
    with patch.dict(
        os.environ,
        {"LEARNING_DEMO_SKIP_DOTENV": "1", "MYSQL_USER": "test", "MYSQL_DATABASE": "test"},
    ):
        from student_learning_system import main

    _, connect = _sqlite_session_factory()
    monkeypatch.setattr(domain, "connect", connect)

    with connect(write=True) as session:
        s_main = _seed_student(
            session, "S001", name="小禾", grade="初二", school="第一中学", campus="中心校区", stage="consulting",
            core_needs="一次函数不稳", guardian_name="何女士",
        )
        s_other = _seed_student(
            session, "S099", name="外校生", grade="初三", school="第二中学", campus="西城校区", stage="consulting",
            core_needs="冲刺重点", guardian_name="周先生",
        )

    async def fake_stream(agent_name, system_prompt, user_content=None, **kwargs):
        if agent_name == "coach_train":
            yield {"delta": "这个价格我觉得有点贵。", "reasoning_delta": ""}
            yield {"delta": "\n【情绪：犹豫】", "reasoning_delta": ""}
        else:
            yield {"delta": "先定位现状与目标共识，", "reasoning_delta": ""}
            yield {"delta": "再拆解需求。", "reasoning_delta": ""}

    client = TestClient(main.app)
    owner_h = {"X-Demo-Role": "owner"}
    campus_h = {"X-Demo-Role": "campus_manager"}

    meta = client.get("/api/v1/coach/meta", headers=owner_h)
    assert meta.status_code == 200
    assert meta.json()["assets"]["kb_sections"] == 133
    assert len(meta.json()["virtual_presets"]) == 4

    denied = client.get(f"/api/v1/coach/students/{s_other['id']}/context", headers=campus_h)
    assert denied.status_code in (403, 404)

    created = client.post(
        "/api/v1/coach/sessions",
        headers=owner_h,
        json={"mode": "train", "target_mode": "real", "student_id": s_main["id"], "use_kb": True},
    )
    assert created.status_code == 200
    sid = created.json()["id"]

    with patch.object(llm_gateway, "stream_chat", side_effect=fake_stream):
        res = client.post(
            f"/api/v1/coach/sessions/{sid}/chat/stream",
            headers=owner_h,
            json={"content": "家长您好，我们课程性价比很高", "action": "chat"},
        )
        assert res.status_code == 200
        evts = _parse_sse(res.text)
        assert [name for name, _ in evts][0] == "meta"
        assert [name for name, _ in evts][-1] == "done"
        assert evts[-1][1]["emotion"]["label"] == "犹豫"

        rec_res = client.post(
            f"/api/v1/coach/sessions/{sid}/record/stream",
            headers=owner_h,
            json={"transcript": "顾问：您好请问孩子几年级？家长：初二了数学一直七十分左右我想问问怎么提高。", "kind": "outbound"},
        )
        assert rec_res.status_code == 200
        assert _parse_sse(rec_res.text)[-1][0] == "done"

        rev_res = client.post(
            f"/api/v1/coach/sessions/{sid}/review/stream",
            headers=owner_h,
            json={"use_kb": True},
        )
        assert rev_res.status_code == 200
        assert _parse_sse(rev_res.text)[-1][0] == "done"

    with connect() as session:
        before_fu = len(domain.events(session, s_main["id"], include_demo=False))
        before_rn = len(phase_c_store.records(session, s_main["id"]))

    fu = client.post(
        f"/api/v1/coach/sessions/{sid}/save-followup",
        headers=owner_h,
        json={"target_type": "followup", "content": "已梳理一次函数卡点，下周再约试听。"},
    )
    assert fu.status_code == 200 and fu.json()["target_type"] == "followup"

    rn = client.post(
        f"/api/v1/coach/sessions/{sid}/save-followup",
        headers=owner_h,
        json={"target_type": "renewal", "stage": "续课沟通", "outcome": "意向明确", "content": "家长认可阶段复盘，预计下月续报。"},
    )
    assert rn.status_code == 200 and rn.json()["target_type"] == "renewal"

    with connect() as session:
        assert len(domain.events(session, s_main["id"], include_demo=False)) == before_fu + 1
        assert len(phase_c_store.records(session, s_main["id"])) == before_rn + 1
