FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.lock.txt /app/requirements.lock.txt
RUN pip install --no-cache-dir -r requirements.lock.txt && useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data
COPY adc_app /app/adc_app
USER 10001:10001
CMD ["python", "-m", "uvicorn", "adc_app.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers"]
