# Streamlit app image for the research, contracts and finance labs.
# Build from the repository root: docker build -f deploy/apps/Dockerfile --build-arg APP=contracts --build-arg EXTRAS=ui,contracts .
FROM python:3.12-slim

ARG APP=research
ARG EXTRAS=ui,research,telemetry

WORKDIR /app
COPY pyproject.toml requirements.lock README.md LICENSE /app/
COPY src /app/src
COPY fixtures /app/fixtures

RUN pip install --no-cache-dir -c requirements.lock -e ".[${EXTRAS}]" \
    && useradd --create-home lab \
    && mkdir -p /app/state \
    && chown lab:lab /app/state

USER lab
ENV APP=${APP} \
    RESEARCH_STATE_DIR=/app/state \
    PORT=8501 \
    OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=false
EXPOSE 8501
CMD ["sh", "-c", "exec python -m streamlit run src/workshop_lab/${APP}/ui.py --server.address=0.0.0.0 --server.port=${PORT} --server.headless=true --browser.gatherUsageStats=false"]
