# Everything tuishot needs, so nothing has to be installed on your computer.
# tuishot-docker shares tuishot.py with the container when it runs.
# BASE can be any Debian or Ubuntu image with Python 3.11 or newer.
ARG BASE=debian:bookworm-slim
FROM ${BASE}

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-pil tmux fontconfig fonts-dejavu fonts-wqy-microhei \
 && rm -rf /var/lib/apt/lists/*

ENV LANG=C.UTF-8
ENTRYPOINT ["python3", "/opt/tuishot/tuishot.py"]
