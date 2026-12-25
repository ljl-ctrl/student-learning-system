import unittest

from pydantic import ValidationError

from student_learning_system.models.api import FreeFeedback, PackagePatch, StudentPatch


class TestProfileInputs(unittest.TestCase):
    def test_partial_updates_and_validation(self):
        self.assertEqual({"notes": None}, StudentPatch(notes=None).model_dump(exclude_unset=True))
        for model, data in [
            (StudentPatch, {"name": None}),
            (StudentPatch, {"status": "active"}),
            (FreeFeedback, dict(subject="数学", occurred_on="2026-11-16", raw_note="   ")),
            (PackagePatch, {"weekly_rate": 0}),
            (PackagePatch, {"weekly_rate": None}),
            (PackagePatch, {"total_lessons": -1}),
            (PackagePatch, {"used_lessons": -1}),
            (PackagePatch, {"remaining_lessons": -1}),
        ]:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                model.model_validate(data)
