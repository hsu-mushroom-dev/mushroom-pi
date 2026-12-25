# Docker Compose + Nginx + Cloudflare Tunnel 마이그레이션 가이드

실제 버섯 재배를 중단하지 않고 현재 Pi 5 `systemd` 구성에서 Docker Compose 기반 서빙 구조로 안전하게 전환하기 위한 절차입니다.

---

## 1. 현재 구조 vs 목표 구조

| 구성 요소 | 현재 (`systemd` 단독) | 목표 (하이브리드) |
|---|---|---|
| `controller.py` (GPIO·센서·LED·Tapo) | 호스트 `mushroom.service` | **유지** — 호스트 `mushroom.service` |
| `app_server.py` (Flask API) | 호스트 `mushroom-api.service` (`:5001`) | Docker `flask-api` (내부 `:5001`, UID `1000` 일치) |
| React PWA 정적 서빙 + 리버스 프록시 | Vercel / 외부 연동 | Docker `web-nginx` (`127.0.0.1:8080 -> :80`) |
| 외부 HTTPS 접속 | Tailscale Funnel 등 | Docker `cloudflared` (Tunnel 프로필) |
| 상태 파일 / DB / 카메라 프레임 | `/home/pi/mushroom` | 동일 경로를 **디렉터리 단위 바인드 마운트** |

> 주의: `control_state.py`의 `write_json()`은 임시 파일 생성 후 `os.replace()`로 원자적 교체를 수행합니다. `status.json` 단일 파일만 마운트하면 `EBUSY`나 inode 단절이 발생하므로 반드시 디렉터리(`/home/pi/mushroom:/state`) 단위로 마운트해야 합니다.

---

## 2. Ansible을 사용하기 좋은 곳 vs 쓰지 않아도 되는 곳

### Ansible이 잘 맞는 영역 (이미 플레이북 작성 완료)
1. **Pi 5 초기 구성·재해복구 (`provision.yml`)**: SD 카드가 손상돼 새 Pi 5를 세팅할 때 타임존, Docker/Compose 설치, `docker` 그룹, 로그 로테이션, 디렉터리 생성을 명령어 한 번으로 재현합니다.
2. **호스트 `systemd` 제어기 관리 (`controller_systemd.yml`)**: `mushroom.service` 배포와 마이그레이션 시점의 기존 `mushroom-api.service` 안전한 중지·비활성화를 멱등하게 처리합니다.
3. **Jenkins CD 원격 배포 (`deploy.yml`)**: `.env` 존재 여부 사전 검증 → `docker compose pull` → `up -d` → `/healthz` 및 `/api/health` 헬스체크 재시도까지 일관되게 실행합니다.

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

## 4. Pi 5 무중단 5단계 마이그레이션 절차 (Tailscale 연결 후)

### Step 0. 사전 공지 및 백업
팀에 작업 시간을 알린 뒤 DB·설정·현재 상태를 백업합니다. (`mushroom.service`는 멈추지 않습니다.)

```bash
mkdir -p ~/backup-$(date +%Y%m%d)
cp /home/pi/mushroom/data/mushroom.db ~/backup-$(date +%Y%m%d)/
cp /home/pi/mushroom/status.json ~/backup-$(date +%Y%m%d)/
cp /home/pi/mushroom/.env ~/backup-$(date +%Y%m%d)/
```

### Step 1. Ansible로 Pi 5 Docker 환경 프로비저닝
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

### Step 3. 기존 `mushroom-api.service` 전환 및 Cloudflare Tunnel 활성화
정상 응답 확인 후 기존 API 서비스를 중지·비활성화하고 Cloudflare Tunnel 프로필을 켭니다.

```bash
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/controller_systemd.yml \
  -e "disable_legacy_api_service=true"
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/deploy.yml \
  -e "enable_tunnel_profile=true"
```

### Step 4. 최종 확인
- 호스트 `mushroom.service`가 재시작 없이 계속 `active`인지 확인
- `status.json` 갱신 시각이 6초 단위로 계속 바뀌는지 확인
- 외부 도메인에서 웹 조회, `/api/stream`, 로그인, 수동 제어(`limit_req` 포함) 확인

---

## 5. 30초 롤백 절차

전환 직후 문제가 생기면 `mushroom.service`는 그대로 둔 채 API만 원래 `systemd`로 되돌립니다.

```bash
docker compose -f /home/pi/mushroom/deploy/docker/docker-compose.yml --profile tunnel down
sudo systemctl enable --now mushroom-api.service
curl -fsS http://127.0.0.1:5001/api/health
```
