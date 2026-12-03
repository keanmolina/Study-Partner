from app.llm_provider import LLMProvider
from app.schemas import CoachingEvaluation
from app.prompts import build_coaching_prompt

if __name__ == "__main__":
    llm = LLMProvider()
    sys_p, usr_p = build_coaching_prompt(
        code="PLM09",
        title="Introduction to Law: Legal & Regulatory Environment of Business",
        subject_type="law",
        focus_notes="Focus on foundational legal principles, business compliance, and obligations.",
        question="What are the essential requisites of a valid contract, and what happens if consent is missing?",
        user_answer="A contract needs consent and an object. If consent is missing, the contract is just voidable.",
    )
    result = llm.generate_structured(sys_p, usr_p, CoachingEvaluation)
    print("Score:", result.score_out_of_10, "/ 10")
    print("Got right:", result.what_she_got_right)
    print("Missed:", result.missing_or_wrong_element)
    print("Coaching:", result.coaching_explanation)
    print("Follow-up:", result.follow_up_check)