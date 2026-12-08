"""Invoke a deployed Foundry agent using its current, agent-bound SDK client."""

from __future__ import annotations

import json
import os
from urllib.parse import urlsplit

from pydantic import ValidationError

from .models import ResearchError, ResearchResult


def ask_hosted(question: str) -> dict:
    if not isinstance(question, str) or not question.strip() or len(question) > 8000:
        raise ResearchError("A hosted research question must contain 1-8000 characters.")
    endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT", "").strip()
    name = os.getenv("FOUNDRY_AGENT_NAME", "").strip()
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not name
    ):
        raise ResearchError(
            "Hosted invocation requires FOUNDRY_PROJECT_ENDPOINT (HTTPS) and FOUNDRY_AGENT_NAME."
        )
    try:
        from azure.ai.projects import AIProjectClient
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:
        raise ResearchError(
            "Hosted invocation requires azure-ai-projects>=2.3.0 and azure-identity."
        ) from exc
    try:
        with DefaultAzureCredential() as credential:
            with AIProjectClient(endpoint=endpoint, credential=credential) as project:
                with project.get_openai_client(agent_name=name) as client:
                    response = client.responses.create(
                        input=question,
                        stream=False,
                        store=True,
                    )
        result = ResearchResult.model_validate(json.loads(response.output_text))
    except (ValueError, ValidationError) as exc:
        raise ResearchError(
            "Hosted agent output did not match the research result contract."
        ) from exc
    except Exception as exc:
        raise ResearchError(
            f"Hosted invocation failed ({type(exc).__name__}); no local fallback."
        ) from None
    return result.model_dump(mode="json")
