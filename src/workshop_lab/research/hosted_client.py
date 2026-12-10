"""Invoke a deployed Foundry agent using its current, agent-bound SDK client."""

from __future__ import annotations

import json
import os
import re
from urllib.parse import urlsplit

from pydantic import ValidationError

from .models import ResearchError, ResearchResult


def agent_mode() -> str:
    mode = os.getenv("RESEARCH_AGENT_MODE", "local").strip().lower()
    if mode not in {"local", "hosted"}:
        raise ResearchError("RESEARCH_AGENT_MODE must be local or hosted.")
    return mode


def hosted_settings() -> tuple[str, str]:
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
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", name)
    ):
        raise ResearchError(
            "Hosted invocation requires FOUNDRY_PROJECT_ENDPOINT (HTTPS) and "
            "FOUNDRY_AGENT_NAME (1-63 letters, digits, hyphens or underscores)."
        )
    return endpoint, name


def ask_hosted(question: str, previous_response_id: str | None = None) -> dict:
    """Ask the hosted agent; pass the prior response_id to continue that conversation."""
    if not isinstance(question, str) or not question.strip() or len(question) > 8000:
        raise ResearchError("A hosted research question must contain 1-8000 characters.")
    if previous_response_id is not None and not re.fullmatch(
        r"[A-Za-z0-9_-]{1,128}", previous_response_id
    ):
        raise ResearchError("previous_response_id is not a valid response ID.")
    endpoint, name = hosted_settings()
    try:
        from azure.ai.projects import AIProjectClient
        from azure.core.exceptions import ClientAuthenticationError
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:
        raise ResearchError(
            "Hosted invocation requires the client extra: "
            'pip install -c requirements.lock -e ".[hosted-client]".'
        ) from exc
    try:
        with DefaultAzureCredential() as credential:
            with AIProjectClient(endpoint=endpoint, credential=credential) as project:
                with project.get_openai_client(agent_name=name) as client:
                    request = {"input": question, "stream": False, "store": True}
                    if previous_response_id:
                        request["previous_response_id"] = previous_response_id
                    response = client.responses.create(**request)
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if status is None:
            status = getattr(getattr(exc, "response", None), "status_code", None)
        if isinstance(exc, ClientAuthenticationError) or status in {401, 403}:
            raise ResearchError(
                "Hosted agent access denied. Run az login with the intended tenant/account "
                "and ask an administrator for Foundry User (Azure AI User) on the Foundry project. "
                "No local fallback."
            ) from None
        if status == 404:
            raise ResearchError(
                "Hosted agent not found. Check FOUNDRY_PROJECT_ENDPOINT and "
                "FOUNDRY_AGENT_NAME and confirm the agent version is active. No local fallback."
            ) from None
        raise ResearchError(
            f"Hosted invocation failed ({type(exc).__name__}). Check network access to the "
            "Foundry project and the agent's deployment/logs; no local fallback."
        ) from None
    if response.status != "completed":
        raise ResearchError(
            "Hosted agent execution did not complete. Check azd ai agent monitor research-agent "
            "and the agent identity's model access (Foundry User / Azure AI User on the "
            "Foundry account). No local fallback."
        )
    try:
        result = ResearchResult.model_validate(json.loads(response.output_text))
        if not isinstance(response.id, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,128}", response.id
        ):
            raise ValueError("Invalid response ID")
    except (AttributeError, TypeError, ValueError, ValidationError) as exc:
        raise ResearchError(
            "Hosted agent output did not match the research result contract."
        ) from exc
    return {**result.model_dump(mode="json"), "response_id": response.id}
