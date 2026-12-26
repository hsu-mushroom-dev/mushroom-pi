#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
RUNTIME_DIR="${SCRIPT_DIR}/local-runtime"

mkdir -p "${RUNTIME_DIR}/state" "${RUNTIME_DIR}/data" "${RUNTIME_DIR}/captures" "${RUNTIME_DIR}/shm"
chmod 700 "${RUNTIME_DIR}/shm"

cat > "${RUNTIME_DIR}/state/status.json" <<EOF
{
  "temperature": 19.2,
  "humidity": 89.0,
  "co2": 980,
  "light": 310,
  "growth_stage": "생육단계",
  "system_status": "정상",
  "disease_status": "정상",
  "humidifier": true,
  "humidifier_available": true,
  "fan": false,
  "cooler": false,
  "led": true,
  "alerts": [],
  "actions": ["로컬 테스트용 샘플 상태입니다"],
  "timestamp": $(python3 -c 'import time; print(round(time.time(), 2))'),
  "mode": "auto",
  "manual_until": null
}
EOF

python3 - "${REPO_ROOT}" "${RUNTIME_DIR}/data/mushroom.db" <<'PY'
import sys
from pathlib import Path

repo_root = Path(sys.argv[1])
db_file = Path(sys.argv[2])
sys.path.insert(0, str(repo_root))

import mushroom_db

mushroom_db.DB_PATH = db_file
with mushroom_db.database(db_file):
    pass
print(f"Initialized local SQLite DB: {db_file}")
PY

echo "Local runtime prepared at: ${RUNTIME_DIR}"
echo "Next:"
echo "  docker-compose -f deploy/docker/docker-compose.yml -f deploy/docker/docker-compose.local.yml up --build"
