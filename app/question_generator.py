from app.llm_service import generate_structured_response
from app.prompt_templates import build_question_prompt
from app.schemas import InputType, QuestionSet


def generate_questions(input_type: InputType, content: str) -> QuestionSet:
    prompt = build_question_prompt(input_type, content)
    return generate_structured_response(prompt)