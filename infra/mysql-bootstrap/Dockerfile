FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "PyMySQL==1.1.1"
COPY bootstrap.py ./
USER 10001:10001
ENTRYPOINT ["python", "/app/bootstrap.py"]
