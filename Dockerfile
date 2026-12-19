FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CRONPILOT_CONFIG=/etc/cronpilot/cronpilot.json

WORKDIR /app

COPY cronpilot ./cronpilot

VOLUME ["/etc/cronpilot", "/data"]

CMD ["python", "-m", "cronpilot", "daemon"]
