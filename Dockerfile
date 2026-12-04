FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 STATIC_ROOT=/app/collected-static PRIVATE_MEDIA_ROOT=/data/private
WORKDIR /app
RUN addgroup --system study && adduser --system --ingroup study study \
    && mkdir -p /data/private /app/collected-static \
    && chown -R study:study /data /app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY --chown=study:study . .
USER study
RUN APP_MODE=development python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["gunicorn", "-b", "0.0.0.0:8000", "-w", "2", "--timeout", "90", "study.wsgi"]
