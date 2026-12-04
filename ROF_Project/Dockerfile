FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt cryptography
COPY . .
RUN useradd -m rof && chown -R rof /app
USER rof
CMD ["python", "-m", "rof.web", "--host", "0.0.0.0", "--port", "8080"]
