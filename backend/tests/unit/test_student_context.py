import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as domain
from student_learning_system.services.student_context_service import build_student_context


class TestStudentContext(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        db.Base.metadata.create_all(
            self.engine,
            tables=[
                db.Student.__table__,
                db.BaselineSnapshot.__table__,
                db.Consultation.__table__,
                db.StudentPackage.__table__,
                db.DiagnosticReport.__table__,
                db.Exam.__table__,
                db.PaperAnalysisReport.__table__,
                db.ExamPaper.__table__,
                db.ExamSubmission.__table__,
                db.StudentEvent.__table__,
                db.Feedback.__table__,
                db.LearningPlan.__table__,
            ],
        )
        self.session = Session(self.engine)
        self.addCleanup(self.session.close)
        self.snapshot = {
            "assessment": {"habits_personality": {"habit": "entry"}},
            "frozen_at": "2026-09-01T09:00:00+08:00",
        }
        profile = dict(
            id="S001",
            name="student",
            grade="grade",
            school="school",
            campus="campus",
            subjects=["math", "english"],
            stage_at="2026-09-10T09:00:00+08:00",
            stage_history=[{"target": "enrolled", "at": "2026-09-10T09:00:00+08:00"}],
        )
        self.session.add_all(
            [
                db.Student(
                    id="S001",
                    profile=domain.encode(profile),
                    status="enrolled",
                    current_habits=domain.encode({"habit": "current"}),
                ),
                db.BaselineSnapshot(student_id="S001", snapshot=domain.encode(self.snapshot)),
            ]
        )
        for id_, baseline in (("entry", 1), ("later", 0)):
            self.session.add(
                db.DiagnosticReport(
                    id=id_,
                    student_id="S001",
                    created_at="2026-09-01",
                    created_by="teacher",
                    mode="mock_fallback",
                    subject_labels='["math"]',
                    summary_excerpt=id_,
                    radar_scores="{}",
                    report_html="internal",
                    input_snapshot='{"personality":{}}',
                    is_baseline=baseline,
                )
            )
        for exam_id, day, subject in (
            ("old", "2026-09-02", "math"),
            ("new", "2026-10-01", "math"),
            ("same_day", "2026-09-10", "math"),
            ("english", "2026-10-01", "english"),
            ("uploaded", "2026-11-01", "math"),
        ):
            self.session.add(
                db.Exam(
                    id=exam_id,
                    title=exam_id,
                    exam_type="monthly",
                    exam_date=day,
                    academic_year="2026",
                    region="",
                    school="",
                    grade="grade",
                    subjects_json=domain.encode([subject]),
                    status="completed",
                )
            )
            if exam_id == "uploaded":
                self.session.add(
                    db.ExamSubmission(
                        exam_id=exam_id,
                        student_id="S001",
                        subject=subject,
                        status="uploaded",
                        score=55,
                        full_score=100,
                        updated_at="2026-11-01",
                        note="",
                    )
                )
            else:
                self.session.add(
                    db.PaperAnalysisReport(
                        id="report-" + exam_id,
                        student_id="S001",
                        exam_id=exam_id,
                        subject=subject,
                        created_at="2026-12-01",
                        created_by="teacher",
                        mode="mock_fallback",
                        source_name="",
                        score=60,
                        full_score=100,
                        paper_text="",
                        wrong_notes="",
                        report_markdown="",
                        historical_comparison='{"evidence_refs":[]}',
                        archived_data="{}",
                    )
                )
        for id_, kind, day, extra in (
            ("1", "trial", "2026-09-03", {"text": "trial note"}),
            (
                "2",
                "feedback",
                "2026-09-20",
                {
                    "subject": "math",
                    "raw_note": "class",
                    "structured_tags": ["tag"],
                    "internal_evidence": {"a": 1},
                    "ai_analysis": {"b": 2},
                },
            ),
            ("3", "feedback", "2026-09-21", {"subject": "english", "text": "english"}),
            ("4", "assessment", "2026-09-01", {"text": "baseline"}),
        ):
            self.session.add(
                db.StudentEvent(
                    student_id="S001",
                    source_id=id_,
                    occurred_at=day,
                    event=domain.encode(
                        dict(
                            kind=kind,
                            source_id=id_,
                            occurred_at=day,
                            **extra,
                        )
                    ),
                )
            )
        self.session.add(
            db.Feedback(
                sid="S001",
                idem="receipt",
                digest="digest",
                content={
                    "id": "receipt",
                    "created_at": "2026-09-25",
                    "subject": "math",
                    "raw": "legacy",
                },
            )
        )
        for version, status, stamp in (
            (1, "superseded", "2026-09-11"),
            (2, "confirmed", "2026-10-02"),
            (3, "draft", None),
        ):
            self.session.add(
                db.LearningPlan(
                    id=f"plan-{version}",
                    student_id="S001",
                    version=version,
                    subject="math",
                    title=status,
                    status=status,
                    stages_json="[]",
                    created_from="manual",
                    adjustment_reason="",
                    created_by="teacher",
                    created_at="2026-09-10",
                    confirmed_at=stamp,
                )
            )
        self.session.commit()

    def test_context_separates_baseline_and_ongoing_and_preserves_events(self):
        context = build_student_context(self.session, "S001", subject="math")
        self.assertEqual(self.snapshot, context["baseline"]["baseline_snapshot"])
        self.assertEqual(
            ["entry"], [row["id"] for row in context["baseline"]["diagnostic_reports"]]
        )
        self.assertEqual({"habit": "current"}, context["current_habits"])
        self.assertEqual(["old"], [row["exam_id"] for row in context["exams"]["baseline_papers"]])
        self.assertEqual(
            ["new", "uploaded"], [row["exam_id"] for row in context["exams"]["ongoing_papers"]]
        )
        self.assertEqual(
            ["same_day"], [row["exam_id"] for row in context["exams"]["unclassified_papers"]]
        )
        events = context["feedback_events"]
        self.assertEqual(["1", "2", "receipt"], [row["source_id"] for row in events])
        self.assertEqual("trial note", events[0]["raw_note"])
        self.assertEqual(["tag"], events[1]["structured_tags"])
        self.assertEqual({"a": 1}, events[1]["internal_evidence"])
        self.assertEqual({"b": 2}, events[1]["ai_analysis"])
        self.assertEqual("legacy", events[2]["raw_note"])
        self.assertEqual("plan-2", context["plans"]["current_plan"]["id"])
        self.assertEqual(
            ["plan-1", "plan-2"], [plan["id"] for plan in context["plans"]["pre_exam_plans"]]
        )
        self.assertEqual(self.snapshot, domain.baseline(self.session, "S001"))
        self.assertFalse(self.session.dirty)

    def test_optional_events_and_missing_student(self):
        with patch.object(domain, "events") as events:
            context = build_student_context(self.session, "S001", include_events=False)
        events.assert_not_called()
        self.assertEqual([], context["feedback_events"])
        self.assertEqual(3, len(context["exams"]["ongoing_papers"]))
        self.assertIsNone(build_student_context(self.session, "absent"))
