# Ansible 운영 · 배포 가이드

Tailscale이 연결되어 있으면 맥북 또는 Jenkins 컨테이너에서 아래 명령어로 Raspberry Pi 5(`100.70.72.16`)를 멱등하게 점검·프로비저닝·배포·롤백할 수 있습니다.

## 1. 사전 준비

```bash
# 컬렉션 설치 (community.general)
ansible-galaxy collection install -r deploy/ansible/requirements.yml

# 인벤토리 및 변수 복사 (.gitignore 대상)
cp deploy/ansible/inventory/hosts.ini.example deploy/ansible/inventory/hosts.ini
cp deploy/ansible/group_vars/all.yml.example deploy/ansible/group_vars/all.yml

# (선택) 비밀 변수를 Ansible Vault로 관리할 때
cp deploy/ansible/group_vars/vault.yml.example deploy/ansible/group_vars/vault.yml
ansible-vault encrypt deploy/ansible/group_vars/vault.yml
```

## 2. 플레이북 치트시트

모든 명령어는 저장소 루트에서 실행합니다.

| 단계 | 플레이북 | 설명 |
|---|---|---|
| 사전 점검 | `preflight.yml` | 100% 읽기 전용. 아키텍처, RAM, 디스크, `systemd`/Docker 상태, DB·`.env` 확인 |
| 초기 세팅 | `provision.yml` | 타임존 `Asia/Seoul`, Docker/Compose 설치, `docker` 그룹, 로그 로테이션, `state/` 디렉터리, `/etc/tmpfiles.d/mushroom.conf` |
| 제어기 관리 | `controller_systemd.yml` | 호스트 `mushroom.service` 유지, `MUSHROOM_STATE_DIR` drop-in 적용 및 전환 시 기존 `mushroom-api.service` 중지·비활성화 |
| 운영 배포 | `deploy.yml` | `.env` 검증/렌더링 → GHCR 로그인·`pull`·로그아웃 → `up -d` → 헬스체크 |
| 긴급 롤백 | `rollback.yml` | Docker 스택 중지, `state-dir.conf` drop-in 제거 후 기존 `mushroom-api.service` 복구 및 `:5001/api/health` 확인 |

```bash
export ANSIBLE_CONFIG=deploy/ansible/ansible.cfg

# 1) 연결 및 상태 점검 (읽기 전용)
ansible-playbook playbooks/preflight.yml
# 루트 기준 전체 경로:
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/preflight.yml

# 2) Pi 5 Docker 환경 프로비저닝
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/provision.yml

# 3) Docker 스택 선검증 (터널 비활성)
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/deploy.yml \
  -e "enable_tunnel_profile=false"

# 4) 상태 디렉터리 분리, 기존 API 서비스 중지 및 Cloudflare Tunnel 활성화
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/controller_systemd.yml \
  -e "disable_legacy_api_service=true use_isolated_state_dir=true"
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/deploy.yml \
  -e "enable_tunnel_profile=true"

# 5) 문제 발생 시 긴급 롤백
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/rollback.yml
```

## 3. Vault 사용 시 실행 옵션

```bash
ansible-playbook -i deploy/ansible/inventory/hosts.ini deploy/ansible/playbooks/deploy.yml \
  -e "manage_env_file=true" \
  -e @deploy/ansible/group_vars/vault.yml \
  --ask-vault-pass
```

## 4. Jenkins 자격증명 등록

`deploy/docker/Jenkinsfile`의 Stage 5(`Deploy to Pi 5 via Ansible`)를 사용하려면 Jenkins 관리 → Credentials에 아래 2개 ID를 등록합니다.

- `pi-ssh-key`: Kind `SSH Username with private key`, Username `pi`, Private Key `~/.ssh/id_ed25519_mushroom`
- `ghcr-creds`: Kind `Username with password`, Username GitHub 계정명, Password GHCR `read:packages`/`write:packages` 토큰
