# The web app, the API and the MCP server in one container.
FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/backend
COPY backend/requirements.txt backend/constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY backend/ ./
COPY data/ /srv/data/
COPY --from=web /web/dist /srv/frontend/dist
RUN useradd --system genie
USER genie
CMD ["python", "-m", "scripts.start"]
