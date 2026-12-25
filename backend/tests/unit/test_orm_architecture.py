"""Guard the ORM boundary without requiring a running database."""

import ast
import unittest
from pathlib import Path

from sqlalchemy.dialects.mysql import dialect
from sqlalchemy.schema import CreateTable

from student_learning_system.models import entities


class TestOrmArchitecture(unittest.TestCase):
    def test_business_code_has_no_raw_sql_execution(self):
        root = Path(entities.__file__).parents[1]
        violations = []
        for path in root.rglob("*.py"):
            if path.name == "schema.py":
                continue  # MySQL administrative DDL is an explicit exception.
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
                if not isinstance(node, ast.Call):
                    continue
                name = (
                    node.func.attr
                    if isinstance(node.func, ast.Attribute)
                    else (node.func.id if isinstance(node.func, ast.Name) else "")
                )
                if name in {"exec_driver_sql", "executemany", "text", "literal_column"}:
                    violations.append(f"{path.name}:{node.lineno}: {name}")
                if (
                    name == "execute"
                    and node.args
                    and isinstance(node.args[0], (ast.Constant, ast.JoinedStr))
                ):
                    violations.append(f"{path.name}:{node.lineno}: raw execute")
        self.assertEqual([], violations)

    def test_mysql_metadata_preserves_generated_keys_constraints_and_score_precision(self):
        student = str(CreateTable(entities.Student.__table__).compile(dialect=dialect()))
        self.assertIn("student_number BIGINT NOT NULL AUTO_INCREMENT", student)
        self.assertIn("UNIQUE (id)", student)
        plan = str(CreateTable(entities.LearningPlan.__table__).compile(dialect=dialect()))
        self.assertIn("UNIQUE (student_id, active_status)", plan)
        self.assertIn("GENERATED ALWAYS AS", plan)
        paper = str(CreateTable(entities.ExamPaper.__table__).compile(dialect=dialect()))
        self.assertIn("score DOUBLE", paper)
        report = str(CreateTable(entities.DiagnosticReport.__table__).compile(dialect=dialect()))
        self.assertIn("report_html LONGTEXT NOT NULL", report)
        self.assertIn("FOREIGN KEY(student_id) REFERENCES students (id)", report)
        teaching = str(CreateTable(entities.TeachingPlan.__table__).compile(dialect=dialect()))
        self.assertIn("UNIQUE (plan_group_id, version)", teaching)
        self.assertIn("UNIQUE (current_group)", teaching)
        self.assertIn("teaching_plan_groups", entities.Base.metadata.tables)
        self.assertIn("paper_analysis_reports", entities.Base.metadata.tables)
        self.assertIn("exam_alignment_reports", entities.Base.metadata.tables)
