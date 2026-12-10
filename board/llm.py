"""BAZE API Gateway(OpenAI 호환) 호출. 다른 모듈은 이 파일을 통해서만 LLM을 쓴다."""
import json

import openai

from . import config


class LLMError(Exception):
    """사용자에게 그대로 보여줄 수 있는 LLM 호출 실패."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


class BazeLLM:
    def __init__(self):
        self._client = None

    @property
    def client(self):
        if not config.BAZE_API_KEY:
            raise LLMError("BAZE_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요.", status=503)
        if self._client is None:
            self._client = openai.OpenAI(api_key=config.BAZE_API_KEY, base_url=config.BAZE_BASE_URL, timeout=90)
        return self._client

    def embed(self, texts):
        try:
            response = self.client.embeddings.create(model=config.EMBEDDING_MODEL, input=texts)
        except openai.OpenAIError as exc:
            raise LLMError(f"embedding 호출 실패: {exc}") from exc
        return [item.embedding for item in sorted(response.data, key=lambda d: d.index)]

    def chat(self, messages, tools=None, tool_choice=None, schema=None):
        """assistant 메시지를 dict로 돌려준다: {"content": str, "tool_calls": [...]}"""
        kwargs = {"model": config.CHAT_MODEL, "messages": messages, "max_tokens": config.LLM_MAX_TOKENS}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice or "auto"
        if schema:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "result", "strict": True, "schema": schema},
            }
        try:
            response = self.client.chat.completions.create(**kwargs)
        except openai.OpenAIError as exc:
            raise LLMError(f"LLM 호출 실패: {exc}") from exc
        if not response.choices:
            raise LLMError("LLM 응답이 비어 있습니다.")
        message = response.choices[0].message
        return {
            "content": message.content or "",
            "tool_calls": [
                {"id": call.id, "name": call.function.name, "arguments": call.function.arguments}
                for call in (message.tool_calls or [])
            ],
        }

    def chat_json(self, system, user, schema):
        """스키마에 맞는 JSON 객체를 받는다."""
        content = self.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}], schema=schema
        )["content"]
        return parse_json(content)


def parse_json(content):
    # 일부 모델은 JSON을 코드 블록이나 설명 문장으로 감싼다.
    start, end = content.find("{"), content.rfind("}")
    try:
        return json.loads(content[start : end + 1])
    except ValueError as exc:
        raise LLMError(f"LLM이 JSON 형식으로 답하지 않았습니다: {content[:200]!r}") from exc


def object_schema(**properties):
    """strict 모드가 요구하는 형태(모든 필드 required, 추가 필드 금지)의 객체 스키마."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


STRING = {"type": "string"}
STRING_LIST = {"type": "array", "items": STRING}
INTEGER_LIST = {"type": "array", "items": {"type": "integer"}}
