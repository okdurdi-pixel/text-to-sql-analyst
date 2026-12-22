FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY demo.py ./
COPY tests ./tests
RUN pip install --no-cache-dir . && useradd --create-home app
USER app
CMD ["python", "demo.py"]
