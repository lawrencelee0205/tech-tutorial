# Small official base image; pin the version so builds are reproducible.
FROM python:3.12-slim

# Don't buffer stdout, so logs show up immediately in `docker logs`.
ENV PYTHONUNBUFFERED=1 PORT=8000

WORKDIR /app
COPY app.py .

# Never run as root inside the container.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
CMD ["python", "app.py"]
