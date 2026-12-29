# Local demo image (synthetic learners only; no production authentication).
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY requirements/ requirements/
RUN pip install --no-cache-dir -r requirements/runtime.lock
COPY src/ src/
COPY demo/ demo/
COPY .streamlit/ .streamlit/
COPY configs/ configs/
COPY data/ data/
COPY scripts/stub_llm_server.py scripts/
RUN useradd --uid 10001 --create-home edumas && mkdir /state && chown edumas /state
ARG SOURCE_REVISION=unknown
ENV EDUMAS_SOURCE_REVISION=$SOURCE_REVISION

FROM base AS api
USER edumas
EXPOSE 8765
HEALTHCHECK --interval=10s --timeout=5s --retries=6 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/healthz',timeout=4)"
CMD ["python", "demo/tutor/server.py", "--host", "0.0.0.0", "--port", "8765"]

FROM base AS ui
RUN pip install --no-cache-dir -r requirements/app.txt
USER edumas
EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=5s --retries=6 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health',timeout=4)"
CMD ["streamlit", "run", "demo/tutor/streamlit_app.py", "--server.address", "0.0.0.0", "--server.port", "8501", "--server.headless", "true", "--browser.gatherUsageStats", "false"]
