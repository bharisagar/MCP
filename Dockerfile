FROM ghcr.io/astral-sh/uv:python3.12-alpine

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Run as PID 1 so SIGTERM is delivered directly to the process
CMD ["python", "-u", "-m", "src.server"]
