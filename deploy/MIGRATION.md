# Docker Compose + Nginx + Cloudflare Tunnel 마이그레이션 가이드

실제 버섯 재배를 중단하지 않고 현재 Pi 5 `systemd` 구성에서 Docker Compose 기반 서빙 구조로 안전하게 전환하기 위한 절차입니다.

---

## 1. 현재 구조 vs 목표 구조

| 구성 요소 | 현재 (`systemd` 단독) | 목표 (하이브리드) |
|---|---|---|
| `controller.py` (GPIO·센서·LED·Tapo) | 호스트 `mushroom.service` | **유지** — 호스트 `mushroom.service` (`state-dir.conf` drop-in 적용) |
| `app_server.py` (Flask API) | 호스트 `mushroom-api.service` (`:5001`) | Docker `flask-api` (내부 `:5001`, UID `1000` 일치) |
| React PWA 정적 서빙 + 리버스 프록시 | Vercel / 외부 연동 | Docker `web-nginx` (`127.0.0.1:8080 -> :80`) |
| 외부 HTTPS 접속 | Tailscale Funnel 등 | Docker `cloudflared` (Tunnel 프로필, `172.28.0.0/24` 고정 서브넷) |
| 상태 파일 (`status.json`, `manual_control.json`) | `/home/pi/mushroom` | **`/home/pi/mushroom/state` 전용 디렉터리** 바인드 마운트 |
| DB / 캡처 이미지 | `/home/pi/mushroom/data`, `camera/captures` | 동일 경로 마운트 |
| 실시간 영상 공유 메모리 | `/dev/shm/mushroom-1000` | `systemd-tmpfiles`로 부팅 시 `pi:pi 0700` 생성, **읽기/쓰기** 마운트 |

> 주의사항 3가지:
> 1. `control_state.py`의 `write_json()`은 임시 파일 생성 후 `os.replace()`로 원자적 교체를 수행하므로, 단일 파일이 아닌 **전용 디렉터리(`/home/pi/mushroom/state:/state`)**로 마운트합니다. 루트(`/home/pi/mushroom`) 전체를 마운트하면 `.env`와 Google 인증 파일이 컨테이너에 노출됩니다.
> 2. `camera/stream.py`의 API는 `/dev/shm/mushroom-1000/viewer` 파일에 쓰기를 해야 영상이 열리므로 `:ro`를 붙이지 않습니다. 또한 재부팅 시 Docker가 `mushroom.service`보다 먼저 폴더를 `root` 소유로 만들지 않도록 `/etc/tmpfiles.d/mushroom.conf`로 미리 `pi:pi 0700`을 만듭니다.
> 3. `nginx/default.conf`는 고정 서브넷 `172.28.0.0/24`에서만 `CF-Connecting-IP`를 실제 클라이언트 IP로 신뢰하고, `X-Forwarded-Proto`를 보존해 HTTPS 사진 URL과 사용자별 Rate Limit이 정상 동작하도록 설정합니다.

---

## 2. Ansible을 사용하기 좋은 곳 vs 쓰지 않아도 되는 곳

### Ansible이 잘 맞는 영역 (플레이북 작성 완료)
1. **Pi 5 초기 구성·재해복구 (`provision.yml`)**: 타임존, Docker/Compose 설치, `docker` 그룹, 로그 로테이션, `state/` 디렉터리 생성, `/etc/tmpfiles.d/mushroom.conf` 등록을 명령어 한 번으로 재현합니다.
2. **호스트 `systemd` 제어기 관리 (`controller_systemd.yml`)**: `mushroom.service` 유지, `mushroom.service.d/state-dir.conf` drop-in 적용, 기존 `mushroom-api.service` 중지·비활성화를 멱등하게 처리합니다.
3. **Jenkins CD 원격 배포 (`deploy.yml`)**: `.env` 사전 검증/렌더링 → GHCR 로그인·`pull`·로그아웃 → `up -d` → `/healthz` 및 `/api/health` 헬스체크 재시도까지 일관되게 실행합니다.

### Ansible을 굳이 쓰지 않아도 되는 영역
- 이미지 빌드·프론트 테스트·Lint: Jenkins / GitHub Actions가 적합합니다.
- 컨테이너 내부 설정 수정: `Dockerfile`과 `nginx/default.conf`로 이미지에 담아 관리합니다.
- 6초 실시간 제어 루프: 호스트 `systemd`가 직접 관리합니다.

---

## 3. 지금 맥북에서 로컬 테스트하는 방법 (Tailscale 불필요)

Docker Desktop, OrbStack, 또는 Colima 중 하나를 실행한 뒤 저장소 루트에서 실행합니다.

```bash
bash deploy/docker/init-local.sh
docker-compose -f deploy/docker/docker-compose.yml -f deploy/docker/docker-compose.local.yml up --build
```

접속 주소:
- 웹 UI: `http://localhost:8080`
- Nginx 헬스체크: `http://localhost:8080/healthz`
- API 헬스체크: `http://localhost:8080/api/health`
- 상태 API: `http://localhost:8080/api/status`

Jenkins를 로컬에 별도로 띄우려면:
```bash
docker-compose -f deploy/docker/docker-compose.jenkins.yml up -d
# http://localhost:8081 접속
```

---

## 4. Pi 5 무중단 5단계 마이그레이션 절차 (Tailscale 연결 및 팀 합의 후)

### Step 0. 사전 공지 및 WAL 안전 백업
팀에 작업 시간을 알린 뒤 DB·설정·현재 상태를 백업합니다. (`mushroom.service`는 멈추지 않습니다.)

> WAL 모드에서는 실행 중에 `mushroom.db`만 `cp`하면 `-wal` 파일에 남은 최근 기록이 빠질 수 있습니다. 반드시 `sqlite3`의 `.backup` 명령을 사용합니다.

```bash
BACKUP_DIR="${HOME}/backup-$(date +%Y%m%d)"
mkdir -p "${BACKUP_DIR}"
sqlite3 /home/pi/mushroom/data/mushroom.db ".backup '${BACKUP_DIR}/mushroom.db'"
cp /home/pi/mushroom/status.json "${BACKUP_DIR}/"
cp /home/pi/mushroom/.env "${BACKUP_DIR}/"
```

`sqlite3` CLI가 설치되어 있지 않은 경우 Python 기본 모듈로 동일하게 백업할 수 있습니다.
```bash
python3 -c "import sqlite3; src=sqlite3.connect('/home/pi/mushroom/data/mushroom.db'); dst=sqlite3.connect('${BACKUP_DIR}/mushroom.db'); src.backup(dst); dst.close(); src.close()"
```

### Step 1. Ansible로 Pi 5 Docker 환경 및 tmpfiles 프로비저닝
```bash
cp deploy/ansible/inventory/hosts.ini.example deploy/ansible/inventory/hosts.ini
cp deploy/ansible/group_vars/all.yml.example deploy/ansible/group_vars/all.yml
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/provision.yml
```

### Step 2. Pi에 운영 `.env` 작성 및 Docker 스택 선검증
Pi의 `/home/pi/mushroom/deploy/docker/.env`를 `deploy/docker/.env.example` 기준으로 작성합니다.
- Docker `flask-api`는 호스트 포트를 열지 않고 내부 브리지 네트워크(`mushroom-net`)의 `:5001`만 사용하므로, **기존 `mushroom-api.service`가 살아 있어도 포트 충돌 없이** 먼저 띄워 검증할 수 있습니다.

```bash
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/deploy.yml \
  -e "enable_tunnel_profile=false"
```

검증 확인:
```bash
curl -fsS http://127.0.0.1:8080/healthz
curl -fsS http://127.0.0.1:8080/api/health
curl -fsS http://127.0.0.1:8080/api/status
```

### Step 3. 상태 폴더 분리 전환 및 Cloudflare Tunnel 활성화
전환 시점에 `mushroom.service`에 `state-dir.conf` drop-in(`MUSHROOM_STATE_DIR=/home/pi/mushroom/state`)을 적용하고 기존 `mushroom-api.service`를 중지·비활성화한 뒤 Cloudflare Tunnel 프로필을 켭니다.

```bash
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/controller_systemd.yml \
  -e "disable_legacy_api_service=true use_isolated_state_dir=true"
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/deploy.yml \
  -e "enable_tunnel_profile=true"
```

### Step 4. 최종 확인
- 호스트 `mushroom.service`가 `active`이며 `/home/pi/mushroom/state/status.json` 갱신 시각이 6초 단위로 바뀌는지 확인
- 재부팅 후 `/dev/shm/mushroom-1000` 소유자가 `pi:pi`, 권한이 `0700`으로 유지되는지 확인
- 외부 HTTPS 도메인에서 `camera_image_url`이 `https://`로 내려오는지 확인
- 실시간 영상(`/api/stream`), 로그인, 수동 제어(`CF-Connecting-IP` 기준 Rate Limit) 확인

---

## 5. 30초 롤백 절차

전환 직후 문제가 생기면 아래 한 줄(또는 수동 명령)로 API와 상태 경로를 원래 `systemd` 구조로 되돌립니다.

```bash
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/rollback.yml
```

수동 실행 시:
```bash
docker compose -f /home/pi/mushroom/deploy/docker/docker-compose.yml --profile tunnel down
sudo rm -f /etc/systemd/system/mushroom.service.d/state-dir.conf
sudo systemctl daemon-reload
sudo systemctl restart mushroom.service
sudo systemctl enable --now mushroom-api.service
curl -fsS http://127.0.0.1:5001/api/health
```
