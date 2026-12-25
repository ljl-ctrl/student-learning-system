"""Prompt and static asset integrity checks for the modular package layout."""

import json
from pathlib import Path

from student_learning_system.resources import report_config

PROMPTS = Path(__file__).resolve().parents[2] / "src" / "student_learning_system" / "prompts"
RESOURCES = PROMPTS.parent / "resources"


ASSET_SUFFIXES = {".txt", ".json", ".html", ".css"}


def read_asset(path: Path) -> str:
    data = path.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf"), f"BOM in {path}"
    return data.decode("utf-8")


def test_coach_prompts_are_complete_and_parseable():
    expected = {
        "COACH_VIEW_SYS.txt",
        "CONDENSE_SYS.txt",
        "HINTS.json",
        "STYLE_TXT.json",
        "SYS_BASE.txt",
        "SYS_CONSULT.txt",
        "SYS_RECORD.txt",
        "SYS_REVIEW.txt",
        "TRAIN_SYS_TEMPLATE.txt",
        "VIRTUAL_PRESETS.json",
    }
    directory = PROMPTS / "coach"
    assert {path.name for path in directory.iterdir() if path.suffix in ASSET_SUFFIXES} == expected
    for path in sorted(directory.iterdir()):
        if path.suffix not in ASSET_SUFFIXES:
            continue
        text = read_asset(path)
        assert text
        assert "???" not in text
        assert "\ufffd" not in text
        if path.suffix == ".json":
            json.loads(text)
    assert "每一步该问什么" in read_asset(directory / "SYS_BASE.txt")
    assert "价值怎么讲" in read_asset(directory / "SYS_BASE.txt")


def test_prompt_assets_are_utf8_and_nonempty():
    for path in PROMPTS.rglob("*"):
        if path.is_file() and path.suffix in ASSET_SUFFIXES:
            text = read_asset(path)
            assert text, path
            assert "???" not in text, f"Encoding corruption (???) in {path}"
            assert "\ufffd" not in text, f"Encoding corruption (U+FFFD) in {path}"

    assert read_asset(PROMPTS / "diagnosis" / "diagnosis_prompt.txt")
    assert read_asset(PROMPTS / "exam_analyzer" / "paper_prompt.txt")


def test_shared_knowledge_assets_have_expected_counts():
    coach_kb = PROMPTS / "shared_kb" / "coach_kb"
    assert len(list(coach_kb.glob("sec_*.json"))) == 133
    assert (coach_kb / "_index.json").is_file()
    assert (coach_kb / "_full.json").is_file()

    coach_learn = PROMPTS / "shared_kb" / "coach_learn"
    assert len(list(coach_learn.glob("lesson_*.json"))) == 12
    assert len(list(coach_learn.glob("mgr_*.json"))) == 12
    assert (coach_learn / "_index.json").is_file()
    assert (coach_learn / "_mgr_index.json").is_file()
    json.loads(read_asset(PROMPTS / "shared_kb" / "reference_banks" / "legacy_kp_names.json"))


def test_reserved_resources_and_report_config_remain_available():
    triggers = (RESOURCES / "mysql_triggers.sql").read_text(encoding="utf-8")
    assert "CREATE TRIGGER" in triggers
    assert (RESOURCES / "report_config.py").is_file()
    assert report_config.SCORE_RULES
    assert report_config.load_prompt("diagnosis")
    assert report_config.load_prompt("paper")
