# SRK Pyne Trading server for a cloud host (Render, Railway, a VPS) — lets the phone app work without the laptop.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python tools/setup_strategies.py --no-git
ENV SRK_PYNE_HOME=/data PORT=8765
EXPOSE 8765
# Set SRK_PYNE_PIN in the host's environment settings — the phone app asks for it.
CMD ["sh", "-c", "python -m srkpyne.server --host 0.0.0.0 --port ${PORT} --pin ${SRK_PYNE_PIN:-}"]
