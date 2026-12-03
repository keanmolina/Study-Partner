from pydantic import BaseModel, Field


class QuizQuestion(BaseModel):
    question: str = Field(description="Scenario or concept question tailored to the subject")
    options: list[str] = Field(description="Four distinct multiple-choice options labeled A, B, C, D")
    correct_option: str = Field(description="The exact text or letter of the correct option")
    core_principle: str = Field(description="The legal rule, policy concept, or management framework tested")
    why_distractors_fail: str = Field(description="Brief explanation of why the wrong options fail")


class QuizSet(BaseModel):
    topic: str
    questions: list[QuizQuestion]


class FlashcardItem(BaseModel):
    front: str = Field(description="Prompt, term, issue, or scenario on the front of the card")
    back: str = Field(description="Clear rule, requisites, exceptions, or framework breakdown")
    topic_tag: str = Field(description="Short topic label")


class FlashcardDeck(BaseModel):
    cards: list[FlashcardItem]


class CoachingEvaluation(BaseModel):
    is_correct: bool
    score_out_of_10: int
    what_she_got_right: str
    missing_or_wrong_element: str = Field(
        description="Specific element, exception, or concept missed; empty if fully correct"
    )
    coaching_explanation: str = Field(
        description="Encouraging, clear explanation that teaches the concept without lecturing"
    )
    follow_up_check: str = Field(
        description="One targeted Socratic follow-up question to verify she understood the fix"
    )