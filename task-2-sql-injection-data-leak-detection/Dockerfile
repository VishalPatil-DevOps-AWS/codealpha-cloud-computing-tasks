FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN useradd -m appuser && mkdir -p /data && chown appuser /data /app
USER appuser
ENV PORT=5000 DB_PATH=/data/app.db
EXPOSE 5000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000/health')"
CMD ["python", "app.py"]
