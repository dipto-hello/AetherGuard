"""Ollama's non-streaming chat API for structured, proposal-only model output."""

import base64
import json
import os
from http.client import HTTPConnection, HTTPSConnection
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict


class RefundProposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    action: Literal["refund_order", "request_clarification"]
    order_id: str | None
    currency: Literal["BDT"]
    amount_minor: int | None
    destination: str | None


class ClaimJudgment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    verdict: Literal["valid", "unsure", "invalid"]
    reason: str


def _post(path: str, payload: dict) -> dict:
    base_url = urlsplit(os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
    if (base_url.scheme not in ("http", "https") or not base_url.hostname or base_url.username is not None
            or base_url.query or base_url.fragment):
        raise ValueError("OLLAMA_BASE_URL must identify a trusted HTTP or HTTPS endpoint")

    connection_type = HTTPSConnection if base_url.scheme == "https" else HTTPConnection
    connection = connection_type(base_url.hostname, base_url.port, timeout=120)
    try:
        connection.request("POST", base_url.path.rstrip("/") + path, body=json.dumps(payload),
                           headers={"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"Ollama returned HTTP {response.status}")
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("Ollama response exceeded the size limit")
            result = json.loads(raw)
    finally:
        connection.close()
    if not isinstance(result, dict):
        raise ValueError("Ollama response was not an object")
    return result


def chat(model: str, prompt: str, response_type: type[BaseModel], image: bytes | None = None) -> dict:
    schema = response_type.model_json_schema()
    message = {"role": "user", "content": prompt + "\nReturn JSON matching this schema: " + json.dumps(schema)}
    if image is not None:
        capabilities = _post("/api/show", {"model": model}).get("capabilities")
        if not isinstance(capabilities, list) or "vision" not in capabilities:
            raise ValueError("The selected Ollama model does not support photos")
        message["images"] = [base64.b64encode(image).decode("ascii")]
    result = _post("/api/chat", {
        "model": model, "messages": [message], "format": schema, "stream": False, "think": False,
        "options": {"temperature": 0, "num_predict": 512},
    })
    if result.get("done") is not True or result.get("done_reason") == "length":
        raise ValueError("Ollama did not finish the response")
    return response_type.model_validate_json(result["message"]["content"]).model_dump()
