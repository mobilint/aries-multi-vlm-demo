FROM python:3.12-slim
ARG TORCH_BACKEND=cu124

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    git \
    ffmpeg \
    ca-certificates

# uv from PyPI: a remote ADD is re-checked by BuildKit on every build, which
# would make every rebuild need network even when nothing changed.
RUN pip install --no-cache-dir uv

COPY pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system --torch-backend=${TORCH_BACKEND} torch torchaudio torchvision torchcodec && \
    uv pip install --system -r pyproject.toml

CMD ["python", "src/server.py", "--category", "weapon", "--port", "5000"]
