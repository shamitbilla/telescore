# One image for the whole product. Cloud Run runs it as the `telescore` service
# (API + built frontend); later the offline pipelines run from it as Cloud Run Jobs.

# ---- 1. build the React app ------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. install the Python package -----------------------------------------
FROM python:3.12-slim AS py
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --prefix=/install .

# ---- 3. runtime ------------------------------------------------------------
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TELESCORE_WEB_DIR=/app/web \
    PORT=8080
COPY --from=py /install /usr/local
COPY --from=web /web/dist /app/web
WORKDIR /app
RUN useradd --system --uid 10001 telescore
USER telescore
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn --factory telescore.api.app:create_app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
