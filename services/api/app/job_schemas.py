from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, HttpUrl, field_validator


class JobImport(BaseModel):
    title: str = Field(min_length=2, max_length=250)
    company: str = Field(min_length=1, max_length=250)
    location: str | None = Field(default=None, max_length=250)
    url: HttpUrl | None = None
    description: str = Field(min_length=30, max_length=50000)


class JobSourceCreate(BaseModel):
    provider: Literal["greenhouse", "lever"]
    board_token: str = Field(min_length=2, max_length=200, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=250)
    region: Literal["global", "eu"] = "global"

    @field_validator("display_name")
    @classmethod
    def nonblank_display_name(cls, value: str):
        value = value.strip()
        if not value:
            raise ValueError("display_name cannot be blank")
        return value


class CandidateSkillsPatch(BaseModel):
    skills: list[str] = Field(max_length=300)


class GenerateDocuments(BaseModel):
    resume_id: UUID
    tone: str = Field(default="professional", pattern="^(professional|technical|concise|formal)$")


class GenerateAnswers(BaseModel):
    questions: list[str] = Field(default_factory=lambda: [
        "Why are you interested in this role?", "Why are you suitable for this position?",
        "What is your salary expectation?", "What is your notice period?",
    ], max_length=20)

    @field_validator("questions")
    @classmethod
    def bound_question_lengths(cls, values):
        if any(len(question) > 1000 for question in values):
            raise ValueError("Each application question must be at most 1000 characters")
        return values


class AnswerEdit(BaseModel):
    answer: str = Field(max_length=10000)
    verified: bool = False


class ApplicationCreate(BaseModel):
    job_id: UUID
    mode: Literal["prepare"] = "prepare"


class PrepareApplication(BaseModel):
    tailored_resume_id: UUID
    cover_letter_id: UUID | None = None


class ApprovalConfirm(BaseModel):
    snapshot_hash: str = Field(pattern="^[a-f0-9]{64}$")
    confirm: Literal[True]


class ApplicationStatusUpdate(BaseModel):
    status: Literal["shortlisted", "resume_generated", "application_prepared", "awaiting_approval",
                    "submitted", "under_review", "interview", "assessment", "rejected", "offer",
                    "withdrawn", "failed"]
    note: str | None = Field(default=None, max_length=2000)
    submission_evidence: str | None = Field(default=None, max_length=2000)


class NotificationRead(BaseModel):
    read: bool = True
