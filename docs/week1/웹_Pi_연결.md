# 웹과 Pi 연결하기

지금 배포된 https://mushroom-smartfarm.vercel.app 은 **시연용 예시 데이터**입니다. 아래 순서를 마치면 실제 재배기 값으로 바뀝니다.

## 연결 구조

```mermaid
flowchart LR
    A[휴대폰·PC 브라우저] -->|화면| B[Vercel]
    A -->|"/api (HTTPS)"| C[Tailscale Funnel]
    C --> D["Pi app_server (5001)"]
    D <-->|상태·명령 파일, DB| E[Pi controller]
    E --> F[센서·카메라·장치]
```

## 확인된 것 (2026.12.22)

외부 장치 없이 Pi만 있는 상태에서, 운영 폴더가 아닌 시험 폴더로 확인했습니다.

| 항목 | 결과 |
|---|---|
| 웹 화면을 실제 Pi API에 연결 | 상태, 그래프, 영상, 사진 목록 정상 |
| 센서와 플러그가 없을 때 화면 | "센서 확인 필요", "가습기 연결 안 됨"으로 표시 |
| 버튼 명령 적용 | 0.2~0.6초 |
| 24시간 / 7일 / 31일 기록 조회 | 8ms / 40ms / 159ms |
| 영상 동시 3명 | 각 5fps |

브라우저의 로그인과 버튼 조작은 PC의 가짜 장치로 확인했습니다. 실제 센서, 카메라, 팬, LED, 가습기와 외부 접속은 확인 전입니다.

## 순서

> **진행 상황 (2026.12.22):** 1, 2, 4번 완료. 3번은 웹 주소만 넣었고 관리자 비밀번호가 남았습니다. 재배 주기는 입상일이 정해지면 등록합니다.

### 1. PR 머지

PR 20개를 `develop`에 합쳤습니다. #37(입상일 기준 단계 제한)은 멘토가 날짜 기준을 확인한 뒤 합칩니다.

### 2. Pi 업데이트

재배기에 영향이 있으니 먼저 팀에 알립니다.

```bash
cd ~/mushroom
git status --short            # 아무것도 나오지 않아야 함
git pull --ff-only
~/smartfarm/bin/python mushroom_db.py init
~/smartfarm/bin/python mushroom_db.py batch "1주기" 2027-01-05    # 실제 입상일로
```

### 3. 관리자 비밀번호

Pi에서 `nano ~/mushroom/.env`로 두 줄을 추가합니다. 기존 줄은 지우지 않습니다.

```
ADMIN_PASSWORD=8자 이상, 인터넷에 공개되니 길고 추측하기 어렵게
WEB_ORIGINS=https://mushroom-smartfarm.vercel.app,http://localhost:5173
```

```bash
chmod 600 ~/mushroom/.env
```

비밀번호는 Pi에서 `~/dev/set_admin_password.sh`를 실행해 넣어도 됩니다. 입력한 값이 화면에 보이지 않고, 서비스도 다시 시작됩니다.

비밀번호를 넣지 않으면 화면은 보이지만 조작은 막힙니다. 비밀번호는 메신저나 문서에 적지 않습니다.

### 4. 자동 실행 등록

```bash
cd ~/mushroom
sudo bash deploy/install.sh --start
curl -s localhost:5001/api/health
```

`"collector":"running"`이 나오면 정상입니다. 자세한 내용은 `deploy/README.md`를 봅니다.

### 5. 외부 공개 (Tailscale Funnel)

Tailscale 관리자(팀장)가 한 번 허용해야 합니다. 아래 명령을 실행하면 허용 링크가 나옵니다.

```bash
sudo tailscale funnel --bg 5001
tailscale funnel status
```

**Tailscale을 끈 휴대폰**에서 https://mushroom-pi.tail7b082d.ts.net/api/health 가 열리는지 확인합니다.
끄려면 `sudo tailscale funnel --https=443 off`를 실행합니다.

> 공개하면 재배기 영상과 사진을 누구나 볼 수 있습니다. 카메라에 사람이 찍히지 않게 방향을 먼저 확인하세요.

### 6. 웹을 실제 모드로

Vercel 프로젝트 `mushroom-smartfarm` → Settings → Environment Variables에서 Production의 `VITE_USE_MOCK`을 `false`로 바꾸고 다시 배포합니다. `VITE_API_BASE_URL`은 이미 넣어 두었습니다. 시연용 화면이 따로 필요하면 Preview는 `true`로 둡니다.

## 안 될 때

| 화면 | 확인할 것 |
|---|---|
| 재배기 연결 끊김 | Pi 전원과 인터넷, `systemctl status mushroom-api`, `tailscale funnel status` |
| 주소를 직접 열면 되는데 웹에서만 안 됨 | `.env`의 `WEB_ORIGINS`가 웹 주소와 똑같은지 (끝에 `/` 없이), 서비스 재시작 |
| 관리자 로그인 준비 중 | `ADMIN_PASSWORD`가 없거나 8자 미만 |
| 수집기가 멈췄어요 | `journalctl -u mushroom -n 50` |
| 영상 연결이 끊겼어요 | `lsusb`에 웹캠이 보이는지 |

`.env`를 바꾸면 `sudo systemctl restart mushroom-api`를 실행합니다.
