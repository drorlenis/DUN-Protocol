FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN cp -n cadena_semilla.db cadena_dun.db || true
EXPOSE 10000 5000 5001
CMD ["python", "lanzador_dun.py"]
