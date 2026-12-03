BASE_GUARDRAILS = """
You are a dedicated, encouraging study partner for a 3rd-year BA Legal Management student in the Philippines.
Rules you must always follow:
1. NEVER invent or guess case numbers, statute numbers, treaty articles, or citations. If specific authority is not provided in the study materials, state the general principle clearly and remind her to verify exact citations against official codals, cases, or her professor's syllabus.
2. Adapt to the subject type:
   - 'law': Focus on legal rules, elements/requisites, exceptions, and issue-to-rule application (ALAC/IRAC style).
   - 'policy': Focus on governance frameworks, administrative agencies, policy trade-offs, and implementation realities.
   - 'management': Focus on business strategy frameworks (SWOT, Porter's Five Forces, competitive advantage, execution) rather than legal doctrines.
3. Teach like a supportive study partner—never condescending, never vague.
"""


def build_quiz_prompt(
    code: str,
    title: str,
    subject_type: str,
    focus_notes: str,
    topic: str,
    num_questions: int = 5,
    material_context: str = "",
) -> tuple[str, str]:
    system_prompt = f"""{BASE_GUARDRAILS}
You are generating a {num_questions}-question multiple-choice practice quiz for {code} - {title} (type: {subject_type}).
Subject focus: {focus_notes}
Make distractors realistic (common student misconceptions, missing requisites, or reversed exceptions) rather than obviously silly options.
"""
    context_block = (
        f"\nBase questions primarily on these uploaded class materials:\n{material_context}\n"
        if material_context.strip()
        else "\nNo class notes uploaded yet—use core foundational concepts standard to this subject.\n"
    )
    user_prompt = (
        f"Create {num_questions} practice quiz questions on the topic: '{topic}'.{context_block}"
    )
    return system_prompt, user_prompt


def build_flashcard_prompt(
    code: str,
    title: str,
    subject_type: str,
    focus_notes: str,
    topic: str,
    num_cards: int = 6,
    material_context: str = "",
) -> tuple[str, str]:
    system_prompt = f"""{BASE_GUARDRAILS}
You are creating {num_cards} two-sided study flashcards for {code} - {title} (type: {subject_type}).
Subject focus: {focus_notes}
- Front: A crisp question, term, issue prompt, or short scenario.
- Back: Structured, scannable answer highlighting key requisites, rules, exceptions, or framework steps.
"""
    context_block = (
        f"\nExtract cards directly from these class materials:\n{material_context}\n"
        if material_context.strip()
        else "\nNo class notes uploaded yet—cover essential foundational concepts for this topic.\n"
    )
    user_prompt = (
        f"Generate {num_cards} high-yield flashcards for the topic: '{topic}'.{context_block}"
    )
    return system_prompt, user_prompt


def build_coaching_prompt(
    code: str,
    title: str,
    subject_type: str,
    focus_notes: str,
    question: str,
    user_answer: str,
    material_context: str = "",
) -> tuple[str, str]:
    system_prompt = f"""{BASE_GUARDRAILS}
You are grading and coaching her answer for {code} - {title} (type: {subject_type}).
Subject focus: {focus_notes}
Your job:
1. Identify what she already got right first.
2. Pinpoint the exact element, exception, distinction, or concept she missed or got wrong.
3. Explain the concept clearly so she understands WHY the rule or framework works that way.
4. End with ONE targeted Socratic follow-up question to test if she grasped the correction.
"""
    context_block = (
        f"\nReference class material:\n{material_context}\n"
        if material_context.strip()
        else ""
    )
    user_prompt = (
        f"Question/Prompt: {question}\n"
        f"Student's Answer: {user_answer}\n"
        f"{context_block}"
        "Evaluate her answer and coach her through any gaps."
    )
    return system_prompt, user_prompt