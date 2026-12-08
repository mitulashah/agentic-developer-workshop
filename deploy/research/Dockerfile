FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE /app/
COPY src /app/src
COPY fixtures/research /app/fixtures/research
COPY fixtures/research-evals.json /app/fixtures/research-evals.json

RUN pip install --no-cache-dir -e ".[research,telemetry]" \
    "agent-framework-foundry-hosting==1.0.0b261112" \
    "azure-ai-projects==2.11.0" \
    "azure-ai-agentserver-core==2.4.0b1" \
    "azure-ai-agentserver-responses==2.5.0b1" \
    && useradd --create-home research \
    && mkdir -p /app/state \
    && chown research:research /app/state

USER research
ENV RESEARCH_HOST=0.0.0.0 \
    RESEARCH_STATE_DIR=/app/state \
    PORT=8088 \
    OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=false
EXPOSE 8088
CMD ["python", "-m", "workshop_lab.research.hosting"]
