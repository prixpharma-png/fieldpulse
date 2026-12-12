FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY fieldpulse ./fieldpulse
RUN useradd -m fp && mkdir -p /data/media && chown fp /data/media
USER fp
ENV FP_MEDIA_DIR=/data/media
EXPOSE 8000
CMD ["uvicorn", "fieldpulse.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
