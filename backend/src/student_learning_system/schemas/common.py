"""Shared API response and task contracts."""

from datetime import date
from typing import Literal

from student_learning_system.schemas.feedback import Model

Role = Literal["owner", "campus_manager", "academic_lead", "homeroom", "consultant"]

class Error(Model):
    code: str
    message: str
    request_id: str

class Me(Model):
    id: str
    role: Role
    name: str
    campus: str
    today: date
    demo: bool
    actions: list[str]

class Task(Model):
    id: str
    kind: Literal["feedback", "collect_paper", "renewal", "remediation"]
    student_id: str
    name: str
    subject: str
    reason: str
    due_on: date
    object_id: str
    action: str

class TaskList(Model):
    items: list[Task]
