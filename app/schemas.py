from collections import Counter
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class InputType(str, Enum):
    JOB_DESCRIPTION = "job_description"
    RESUME = "resume"


class QuestionCategory(str, Enum):
    TECHNICAL = "Technical"
    BEHAVIORAL = "Behavioral"
    SITUATIONAL = "Situational"


class Difficulty(str, Enum):
    EASY = "Easy"
    MEDIUM = "Medium"
    HARD = "Hard"


NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class GenerationRequest(BaseModel):
    input_type: InputType
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    candidate_id: str = "demo-candidate"


class InterviewQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: NonEmptyText
    category: QuestionCategory
    difficulty: Difficulty
    relevant_skill: NonEmptyText
    reasoning: NonEmptyText
    expected_answer_topics: list[NonEmptyText] = Field(min_length=2, max_length=3)
    question_id: str | None = None


class QuestionSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[InterviewQuestion] = Field(min_length=10, max_length=10)
    interview_id: str | None = None

    @field_validator("questions")
    @classmethod
    def require_balanced_categories(
        cls, questions: list[InterviewQuestion]
    ) -> list[InterviewQuestion]:
        counts = Counter(question.category for question in questions)
        expected = {
            QuestionCategory.TECHNICAL: 4,
            QuestionCategory.BEHAVIORAL: 3,
            QuestionCategory.SITUATIONAL: 3,
        }
        if counts != expected:
            raise ValueError(
                "Questions must include exactly 4 Technical, 3 Behavioral, "
                "and 3 Situational questions."
            )
        return questions