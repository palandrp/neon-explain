# Product image follows the pinned Core runtime recipe and adds the Visual dependency.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data PORT=8080
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
RUN groupadd -g 10001 neon-runtime && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin neon-runtime && mkdir /data && chown neon-runtime:neon-runtime /data
ARG PRODUCT_PACKAGE
COPY core/neon_core /app/core/neon_core
COPY core/static /app/core/static
COPY ${PRODUCT_PACKAGE} /app/${PRODUCT_PACKAGE}
COPY visual/neon_visual /app/visual/neon_visual
COPY visual/static/tile-layout.js visual/static/sheet-layout.js visual/static/semantic-layout.js visual/static/joint-layout.js visual/static/tile-layout.css visual/static/sheet-layout.css /app/visual/static/
COPY visual/static/formation-layout.js visual/static/camera.js visual/static/spatial-canvas.js visual/static/spatial-canvas.css /app/visual/static/
COPY visual/static/renderer.js visual/static/tiles.css visual/static/diagrams.js visual/static/diagrams.css visual/static/charts.js visual/static/charts.css visual/static/visual-assets.js visual/static/visual-assets.css /app/visual/static/
ENV PYTHONPATH=/app/core:/app:/app/visual NEON_PRODUCT_STATIC=/app/static
COPY static /app/static
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","neon_explain.runtime"]
