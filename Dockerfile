FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y curl && curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 10000 5000 5001
CMD ["sh", "-c", "python lanzador_dun.py & if [ -n "$TUNNEL_TOKEN" ]; then cloudflared tunnel --no-autoupdate run --token "$TUNNEL_TOKEN" & fi; python -m http.server 10000"]
