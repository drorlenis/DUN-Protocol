FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y curl && curl -L https://github.com -o /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 7860 5000 5001
CMD ["sh", "-c", "python lanzador_dun.py & python -m http.server 7860"]
