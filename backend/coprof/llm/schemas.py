"""Structured outputs every provider must return. Validation happens here, once, for all providers."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Seg(BaseModel):
    kind: Literal["recap", "concept", "example", "activity", "check", "summary"] = "concept"
    title: str
    body: str = ""
    weight: float = 1.0
    grounding: list[str] = Field(default_factory=list)


class Note(BaseModel):
    text: str
    grounding: list[str] = Field(default_factory=list)


class PlanOut(BaseModel):
    summary: str = ""
    learning_objectives: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    segments: list[Seg]
    misconceptions: list[Note] = Field(default_factory=list)
    clarifications: list[str] = Field(default_factory=list)


class Titled(BaseModel):
    title: str
    body: str = ""
    grounding: list[str] = Field(default_factory=list)


class Activity(BaseModel):
    format: Literal["pair", "group", "demo", "poll", "debate", "think-pair-share"] = "pair"
    title: str
    instructions: str = ""
    minutes: int = 5
    grounding: list[str] = Field(default_factory=list)


class AltExp(BaseModel):
    concept: str
    explanation: str
    analogy: str = ""
    grounding: list[str] = Field(default_factory=list)


class SupportOut(BaseModel):
    industry_applications: list[Titled] = Field(default_factory=list)
    activities: list[Activity] = Field(default_factory=list)
    presentation_techniques: list[Titled] = Field(default_factory=list)
    alternative_explanations: list[AltExp] = Field(default_factory=list)


class Teaser(BaseModel):
    question: str
    hint: str = ""


class Practice(BaseModel):
    question: str
    answer: str = ""
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    grounding: list[str] = Field(default_factory=list)


class Connection(BaseModel):
    topic: str
    relation: str


class TrailOut(BaseModel):
    pre_class_teasers: list[Teaser] = Field(default_factory=list)
    post_class_summary: str = ""
    key_points: list[Note] = Field(default_factory=list)
    practice: list[Practice] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)
    further_reading: list[Note] = Field(default_factory=list)


class RubricItem(BaseModel):
    criterion: str
    points: float = 1


class Item(BaseModel):
    type: Literal["mcq", "short", "long", "numeric"] = "short"
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str = ""
    explanation: str = ""
    rubric: list[RubricItem] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    bloom: str = "understand"
    topic: str = ""
    marks: float = 1
    grounding: list[str] = Field(default_factory=list)


class AssessmentOut(BaseModel):
    items: list[Item]


class GradeCriterion(BaseModel):
    criterion: str
    awarded: float
    max: float
    comment: str = ""


class GradeOut(BaseModel):
    score: float
    max_score: float
    criteria: list[GradeCriterion] = Field(default_factory=list)
    feedback: str = ""
    missing_concepts: list[str] = Field(default_factory=list)


class InsightOut(BaseModel):
    summary: str
    weak_topics: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ChatOut(BaseModel):
    reply: str
    action: str = "none"
    args: dict[str, Any] = Field(default_factory=dict)
    grounding: list[str] = Field(default_factory=list)
    clarification: str = ""


TASKS: dict[str, type[BaseModel]] = {
    "lecture_plan": PlanOut, "teaching_support": SupportOut, "trail": TrailOut, "assessment": AssessmentOut,
    "grade": GradeOut, "insights": InsightOut, "chat": ChatOut,
}
