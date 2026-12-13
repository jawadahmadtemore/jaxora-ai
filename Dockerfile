FROM python:3.12-slim
WORKDIR /app
COPY requirements-prod.txt requirements.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt
COPY . .
EXPOSE 8000
CMD ["python", "main.py"]
