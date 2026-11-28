FROM python:3.11-slim

WORKDIR /app

# System dependencies: ffmpeg for audio/video, build tools for ChromaDB/tokenizers
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Install Python dependencies first (cached layer)
COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --frozen

# Copy application source
COPY src/ ./src/
COPY .streamlit/ ./.streamlit/

# Data directory is mounted as a volume — never baked into the image
VOLUME ["/app/data"]

EXPOSE 8501

CMD ["uv", "run", "streamlit", "run", "src/study_bot/ui/app.py", \
     "--server.address", "0.0.0.0", \
     "--server.port", "8501"]
