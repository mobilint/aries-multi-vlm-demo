FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ffmpeg \
    git \
    ca-certificates && \
    install -m 0755 -d /etc/apt/keyrings && \
    curl -fsSL https://dl.mobilint.com/apt/gpg.pub -o /etc/apt/keyrings/mblt.asc && \
    chmod a+r /etc/apt/keyrings/mblt.asc && \
    printf "%s\n" \
      "deb [signed-by=/etc/apt/keyrings/mblt.asc] https://dl.mobilint.com/apt stable multiverse" \
      > /etc/apt/sources.list.d/mobilint.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends mobilint-cli && \
    rm -rf /var/lib/apt/lists/*

# uv from PyPI: a remote ADD is re-checked by BuildKit on every build, which
# would make every rebuild need network even when nothing changed.
RUN pip install --no-cache-dir uv

COPY pyproject.toml ./
COPY wheels/*.whl ./wheels/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system --torch-backend=cpu torch torchaudio torchvision torchcodec && \
    uv pip install --system -r pyproject.toml ./wheels/*.whl

COPY start.sh /start.sh
RUN chmod +x /start.sh

CMD ["/start.sh"]
