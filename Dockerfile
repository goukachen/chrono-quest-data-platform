FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY ai_demo/requirements.txt ./ai_demo/requirements.txt
RUN pip install --no-cache-dir -r ai_demo/requirements.txt

COPY ai_demo/ ./ai_demo/
COPY dbt_project/models/marts/schema.yml ./dbt_project/models/marts/schema.yml

EXPOSE 8080

CMD ["streamlit", "run", "ai_demo/app.py", "--server.port=8080", "--server.address=0.0.0.0", "--server.headless=true"]
