FROM python:3.12-slim

WORKDIR /app
COPY web/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && python -c "from PIL import features; import pillow_heif; assert features.check('webp'), 'WebP codec missing'" \
    && groupadd -g 10001 radar \
    && useradd -u 10001 -g radar -m radar
COPY hallenradar.py hallenradar_crm.py hallenradar_sharepoint.py ./
COPY web/__init__.py web/server.py web/migrate.py web/auth.py web/notifications.py web/editorial.py web/linkedin_publish.py web/passkeys.py web/reminders.py web/courts.py web/
COPY web/optimize_court_images.py web/knowledge_import.py web/
COPY web/static/ web/static/
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--bind", "0.0.0.0:8000", "web.server:application"]
