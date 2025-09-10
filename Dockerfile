FROM python:3.10-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
ENV UPLOAD_FOLDER=/tmp/uploads
ENV PORT=8080
EXPOSE 8080
CMD ["bash","-lc","mkdir -p ${UPLOAD_FOLDER} && exec gunicorn -b 0.0.0.0:${PORT} app:app"]