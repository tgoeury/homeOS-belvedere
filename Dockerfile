# syntax=docker/dockerfile:1
#
# HomeOS main_dashboard — dashboard principal (lit data/cache.db, alimentée par
# data_broker ; intégrations directes Plex/chatbot/confort/yt-dlp).
# Multi-arch : linux/amd64 (PC Ubuntu 22) et linux/arm64 (RPi 3 avec OS 64-bit)
#
# Build image locale :
#   docker build -t homeos-main-dashboard .
#
# Dans homeOS, le conteneur est installé par le store du portail et lancé par
# homeos-deployer (fiche portal/app/catalog/main_dashboard.yml). À la main :
#   docker run -d --name homeos-main-dashboard \
#     -p 8050:8050 \
#     -v $(pwd)/config:/app/config:ro \
#     -v /chemin/vers/data_broker/data:/app/data \
#     -v $(pwd)/state:/app/state \
#     homeos-main-dashboard
#
#   /app/config/config.yml  réglages (modèle : config.example.yml) ; absent = défauts
#   /app/data               LE MÊME dossier que le data/ de data_broker, EN ÉCRITURE :
#                           presets de minuteurs et journal yt-dlp dans cache.db,
#                           téléchargements dans downloads/ (envoyés au NAS par
#                           file_transfer) ; cache.db est en WAL, un montage :ro
#                           empêcherait SQLite de l'ouvrir sans ses -wal/-shm
#   /app/state              état propre au dashboard : models/ (modèles ONNX reçus
#                           par POST /api/models)

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# --- Dépendances système ---
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Conversion audio yt-dlp (webm → mp3/flac/…)
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# --- Dépendances Python ---
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- yt-dlp : version injectée par la CI (invalide le cache à chaque release) ---
ARG YTDLP_VERSION=latest
RUN if [ "$YTDLP_VERSION" = "latest" ]; then \
        pip install --no-cache-dir -U yt-dlp; \
    else \
        pip install --no-cache-dir "yt-dlp==${YTDLP_VERSION}"; \
    fi

# --- Code applicatif ---
COPY . .

# --- Utilisateur non-root ---
# data/, state/models/ et config/ sont créés ici pour le cas sans volume ;
# quand les volumes sont montés, ces dossiers sont remplacés à runtime.
RUN useradd --create-home appuser \
    && mkdir -p data state/models config \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8050

# /health : convention du portail homeOS (cf. portal/README.md). Pas de curl
# dans l'image slim : la sonde passe par Python.
# Sonde en bash : lancer un interpréteur Python toutes les 30 s coûtait ~40 fois plus de CPU.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD bash -c 'exec 3<>/dev/tcp/127.0.0.1/8050 && printf "GET /health HTTP/1.0\r\n\r\n" >&3 && read -r -t 4 _ c _ <&3 && [ "$c" = 200 ]' || exit 1

CMD ["gunicorn", "app:server", "-b", "0.0.0.0:8050", "-w", "1", "--timeout", "300"]
