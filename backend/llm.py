
"""Tiny Groq client. Uses plain HTTP requests; no extra SDK required."""
import json
import os
import time

import requests

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(Exception):
    """Raised when the LLM cannot give us a usable answer."""

    def __init__(self, message, category="llm_unavailable"):
        super().__init__(message)
        self.category = category


def chat_json(system, user, retries=1):
    """Send a prompt to Groq and return the reply parsed as a JSON dict."""
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise LLMError(
            "GROQ_API_KEY is not set (see backend/.env.example)",
            category="llm_configuration_error"
        )
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
        raise LLMError("retries must be a non-negative integer.", category="configuration_error")

    payload = {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user}
        ],
        "response_format": {"type": "json_object"},
        "reasoning_format": "hidden",
    }

    last_error = None
    last_category = "llm_unavailable"

    for attempt in range(retries + 1):
        try:
            resp = requests.post(
                GROQ_URL,
                json=payload,
                timeout=60,
                headers={"Authorization": f"Bearer {key}"}
            )
            resp.raise_for_status()

            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise ValueError("LLM response must be a JSON object.")
            return parsed

        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            if status is not None and 400 <= status < 500 and status not in {408, 429}:
                raise LLMError(
                    "LLM request rejected (HTTP {}).".format(status),
                    category="llm_permanent_error"
                ) from e
            last_error = e
            last_category = "llm_unavailable"
        except (requests.Timeout, requests.ConnectionError) as e:
            last_error = e
            last_category = "llm_unavailable"
        except (requests.RequestException, KeyError, ValueError, TypeError) as e:
            last_error = e
            last_category = "invalid_llm_response"

        if attempt < retries:
            time.sleep(1)

    raise LLMError(
        "Groq call failed: {}".format(last_error),
        category=last_category
    )
