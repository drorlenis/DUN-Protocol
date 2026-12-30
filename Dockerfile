FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y curl && curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN cp -n cadena_semilla.db cadena_dun.db || true
EXPOSE 10000 5000 5001
CMD python lanzador_dun.py & cloudflared tunnel --no-autoupdate run --token "eyJhIjoiMGViZThkNmI2MjU2ZDdkNmJlYmVjNjk5M2E5MzYyY2UiLCJ0IjoiYzk5MTE1ZjMtYTY3YS00OTkzLTk5ODAtZWNhOWM0N2RmMWVlIiwicyI6Ik56WmtOakl6TVdVdFlqZGhPUzAwTkdOa0xUZzNZak10T0RrNFlqVm1NV0ZtTldVdyJ9" & python -m http.server 10000
