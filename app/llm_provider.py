import os
from typing import Type, TypeVar
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()
T = TypeVar("T", bound=BaseModel)


class LLMProvider:
    def __init__(self) -> None:
        self.backend = os.getenv("LLM_BACKEND", "gemini").lower()
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.ollama_model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: Type[T],
    ) -> T:
        if self.backend == "ollama":
            return self._call_ollama(system_prompt, user_prompt, schema)
        return self._call_gemini(system_prompt, user_prompt, schema)

    def _call_gemini(self, system_prompt: str, user_prompt: str, schema: Type[T]) -> T:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        response = client.models.generate_content(
            model=self.gemini_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.3,
            ),
        )
        return schema.model_validate_json(response.text)

    def _call_ollama(self, system_prompt: str, user_prompt: str, schema: Type[T]) -> T:
        from ollama import chat

        response = chat(
            model=self.ollama_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            format=schema.model_json_schema(),
            options={"temperature": 0.2},
        )
        return schema.model_validate_json(response.message.content)