"""API request models (responses are plain dicts built by the routers)."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class Register(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    name: str = ""


class Login(BaseModel):
    email: str
    password: str


class BlockedDate(BaseModel):
    date: date
    reason: str = ""


class CourseIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    code: str = ""
    description: str = ""
    objectives: str = ""
    student_level: str = ""
    total_lectures: int = Field(0, ge=0, le=200)
    lecture_minutes: int = Field(60, ge=5, le=300)


class CoursePatch(BaseModel):
    title: str | None = None
    code: str | None = None
    description: str | None = None
    objectives: str | None = None
    student_level: str | None = None
    total_lectures: int | None = Field(None, ge=0, le=200)
    lecture_minutes: int | None = Field(None, ge=5, le=300)
    start_date: date | None = None
    end_date: date | None = None
    class_weekdays: list[int] | None = None
    blocked_dates: list[BlockedDate] | None = None


class LectureIn(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    seq_no: int | None = None
    duration_min: int | None = Field(None, ge=5, le=300)
    scheduled_date: date | None = None
    notes: str = ""
    student_level: str = ""


class LecturePatch(BaseModel):
    topic: str | None = None
    duration_min: int | None = Field(None, ge=5, le=300)
    scheduled_date: date | None = None
    notes: str | None = None
    student_level: str | None = None
    status: Literal["planned", "delivered", "cancelled", "merged"] | None = None


class SegmentEdit(BaseModel):
    ordinal: int
    title: str | None = None
    body: str | None = None
    kind: Literal["recap", "concept", "example", "activity", "check", "summary"] | None = None
    minutes: int | None = Field(None, ge=1, le=300)


class PlanEdit(BaseModel):
    edits: list[SegmentEdit] = []
    drop: list[int] = []


class ResourceIn(BaseModel):
    type: Literal["book", "paper", "video", "web"]
    title: str = ""
    identifier: str = ""


class AssessIn(BaseModel):
    title: str = ""
    kind: Literal["quiz", "assignment", "paper"] = "quiz"
    topics: list[str] = Field(min_length=1, max_length=10)
    mcq: int = Field(5, ge=0, le=40)
    short: int = Field(2, ge=0, le=20)
    long: int = Field(1, ge=0, le=8)
    easy: float = 0.3
    medium: float = 0.5
    hard: float = 0.2


class AssessPatch(BaseModel):
    title: str | None = None
    items: list[dict] | None = None
    status: Literal["draft", "approved"] | None = None


class SubmitIn(BaseModel):
    student_ref: str = Field(min_length=1, max_length=100)
    answers: dict[str, str]


class OverrideIn(BaseModel):
    item_id: str
    score: float = Field(ge=0)
    comment: str | None = None


class FeedbackIn(BaseModel):
    lecture_id: int | None = None
    student_ref: str = ""
    rating: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=2000)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    due_date: date | None = None
    kind: Literal["task", "quiz", "assignment", "exam"] = "task"
    lecture_id: int | None = None
    notes: str = ""


class TaskPatch(BaseModel):
    title: str | None = None
    due_date: date | None = None
    status: Literal["open", "done"] | None = None


class RecalIn(BaseModel):
    missed_lecture_ids: list[int] = []
    blocked_dates: list[date] = []
    reason: str = ""
    new_duration: int | None = None
    apply: bool = False


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    lecture_id: int | None = None
