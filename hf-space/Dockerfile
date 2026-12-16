# SRK Pyne Trading on a free Hugging Face Space (Docker).
# This is the only file the Space needs: it pulls the app from GitHub when it builds.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 user

USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH \
    SRK_PYNE_HOME=/home/user/srk-data SRK_PYNE_REQUIRE_PIN=1 PYNE_NO_LOGO=1
WORKDIR /home/user/app

# Change ARG REV (any value) and restart the Space to force a fresh download of the newest version
ARG REV=1
RUN git clone --depth 1 https://github.com/rajkumarsurgeon34-droid/SRK-Pyne-Trading.git . \
    && pip install --no-cache-dir --user -r requirements.txt \
    && python tools/setup_strategies.py --no-git \
    && python -c "from srkpyne import catalog; print(len(catalog.build_catalog(force=True)), 'strategies ready')"

EXPOSE 7860
# Your PIN comes from the Space secret SRK_PYNE_PIN (Settings -> Variables and secrets).
CMD ["python", "-m", "srkpyne.server", "--host", "0.0.0.0", "--port", "7860"]
