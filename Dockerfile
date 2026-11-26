FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=obra_control.settings_production
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN OBRACONTROL_SECRET_KEY=build-only-placeholder-not-used-at-runtime-01234567890123456789 python manage.py collectstatic --noinput
CMD ["python", "deployment/start.py"]
