#!/usr/bin/env bash
set -euo pipefail
export MSYS_NO_PATHCONV=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

OSRM_IMAGE="${OSRM_IMAGE:-ghcr.io/project-osrm/osrm-backend:latest}"
PBF_URL="https://download.geofabrik.de/asia/vietnam-latest.osm.pbf"
RAW_PBF="vietnam-latest.osm.pbf"
CROP_PBF="vietnam-rrd.osm.pbf"
TARGET_BASE="vietnam-latest"

# Bounding box Đồng bằng sông Hồng (Hà Nội – Thái Bình – Hải Phòng – Ninh Bình)
# min_lon,min_lat,max_lon,max_lat
RRD_BBOX="${RRD_BBOX:-105.20,20.00,107.10,21.50}"
SKIP_CROP="${SKIP_CROP:-0}"

if [ ! -f "$RAW_PBF" ]; then
  echo "[1/4] Downloading $RAW_PBF from Geofabrik..."
  curl -fL --retry 3 -o "$RAW_PBF" "$PBF_URL"
else
  echo "[1/4] Found existing $RAW_PBF, skipping download."
fi

INPUT_PBF="$RAW_PBF"
if [ "$SKIP_CROP" != "1" ]; then
  echo "[2/4] Cropping Red River Delta bbox ($RRD_BBOX) with osmium-tool..."
  if command -v osmium >/dev/null 2>&1; then
    osmium extract -b "$RRD_BBOX" "$RAW_PBF" -o "$CROP_PBF" --overwrite
  else
    docker run --rm -v "${SCRIPT_DIR}:/data" debian:bookworm-slim bash -lc \
      "apt-get update -qq && apt-get install -y -qq osmium-tool >/dev/null && osmium extract -b ${RRD_BBOX} /data/${RAW_PBF} -o /data/${CROP_PBF} --overwrite"
  fi
  INPUT_PBF="$CROP_PBF"
else
  echo "[2/4] SKIP_CROP=1, processing full $RAW_PBF."
fi

if [ "$INPUT_PBF" != "${TARGET_BASE}.osm.pbf" ]; then
  cp -f "$INPUT_PBF" "${TARGET_BASE}_extract_input.osm.pbf"
  WORK_PBF="${TARGET_BASE}_extract_input.osm.pbf"
else
  WORK_PBF="$RAW_PBF"
fi

echo "[3/4] Running osrm-extract / osrm-partition / osrm-customize (MLD)..."
docker run --rm -v "${SCRIPT_DIR}:/data" "$OSRM_IMAGE" \
  osrm-extract -p /opt/car.lua "/data/${WORK_PBF}"

WORK_BASE="${WORK_PBF%.osm.pbf}"
docker run --rm -v "${SCRIPT_DIR}:/data" "$OSRM_IMAGE" \
  osrm-partition "/data/${WORK_BASE}.osrm"

docker run --rm -v "${SCRIPT_DIR}:/data" "$OSRM_IMAGE" \
  osrm-customize "/data/${WORK_BASE}.osrm"

if [ "$WORK_BASE" != "$TARGET_BASE" ]; then
  echo "[4/4] Normalizing output files to ${TARGET_BASE}.osrm* ..."
  for f in "${WORK_BASE}".osrm*; do
    suffix="${f#${WORK_BASE}}"
    mv -f "$f" "${TARGET_BASE}${suffix}"
  done
  rm -f "${WORK_PBF}"
fi

echo "Done! OSRM MLD files ready in $SCRIPT_DIR/${TARGET_BASE}.osrm*"
