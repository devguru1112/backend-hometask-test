
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt
COPY app /app/app
COPY scripts /app/scripts
COPY data /app/data
RUN mkdir -p /app/reports
ENV DATA_DIR=/app/data
ENV DATABASE_URL=sqlite:////app/data/app.db
ENV JWT_SECRET=test_secret
ENV JWT_TTL_MIN=120
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
