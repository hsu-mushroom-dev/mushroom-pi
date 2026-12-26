# 느타리 스마트팜

라즈베리 파이가 느타리버섯 재배기의 온도·습도·이산화탄소 농도·밝기를 측정하고, 사진으로 생육 단계를 예측합니다.
생육 단계와 센서 값에 따라 환기팬·가습기·LED를 제어하며, 웹에서 재배 환경과 사진을 확인할 수 있습니다.

## 시연

[웹 시연 보기](https://mushroom-smartfarm.vercel.app)에서는 **예시 데이터**를 사용합니다.

## 구성

```mermaid
flowchart LR
    S[센서] --> C[Pi 제어 프로그램]
    K[카메라] --> A[생육 단계 예측] --> C
    C --> D[환기팬 · 가습기 · LED]
    C --> R[현재 상태와 SQLite 기록]
    R --> F[Flask API] --> W[웹 대시보드]
```

## 부품

| 부품 | 모델 | 역할 |
| --- | --- | --- |
| 메인 보드 | Raspberry Pi 5 4GB | 전체 제어 |
| 온습도 센서 | DHT11 | 온도와 습도 측정 |
| CO₂ 센서 | MH-Z14A | 이산화탄소 농도 측정 |
| 카메라 | DRGO WC720 | 버섯 촬영 |
| 환기팬 | DC 5V MGA4005LR-A10, 1채널 릴레이 | 환기 |
| 가습기 | 초음파 가습 모듈, Tapo P110M 플러그 | 습도 조절 |
| LED | 5V WS2812 | 조명 |

## 폴더 안내

| 위치 | 역할 |
| --- | --- |
| 루트 | 장치 제어, API 서버, SQLite 데이터베이스 관리 |
| `sensor/` | 온습도, 이산화탄소, 밝기 측정 |
| `camera/` | 사진 촬영과 업로드 |
| `ai/` | 사진으로 발생·생육·수확 단계 예측 |
| `web/` | React 웹 대시보드 |
| `tests/` | Pi 없이 실행하는 Python 테스트 |
| `analysis/` | 생육 단계 분석 실험 |
| `deploy/` | Pi 자동 실행 설정 |
| `docs/` | 설계와 운영 문서 |

## Pi에서 실행하기

Raspberry Pi 5, Raspberry Pi OS Bookworm 64비트, Python 3.11 기준입니다.
[requirements.txt](requirements.txt) 상단의 시스템 패키지와 GPIO·LED 드라이버를 먼저 확인하고 저장소 루트에서 실행합니다.

```bash
python3 -m venv --system-site-packages ~/smartfarm
source ~/smartfarm/bin/activate
python -m pip install -r requirements.txt
python mushroom_db.py init
```

센서를 처음 연결한 Pi라면 SPI와 UART를 켜고 다시 시작합니다. 이미 설정했으면 건너뜁니다.

```bash
echo "dtparam=spi=on" | sudo tee -a /boot/firmware/config.txt
echo "enable_uart=1" | sudo tee -a /boot/firmware/config.txt
echo "dtparam=uart0=on" | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

관리자 비밀번호와 플러그 설정은 `.env.example`을 참고해 `.env`에 적습니다. `.env`는 저장소에 올리지 않습니다.

장치 작업은 승인을 받고 팀에 알린 뒤 진행합니다. 운영 서비스가 실행 중이면 중복 실행하지 마세요.
수동 실행 시 저장소 루트에서 터미널을 두 개 열고 각각 위 가상환경을 활성화합니다.

- 첫 번째 터미널에서 `python controller.py`로 측정과 제어를 시작합니다.
- 두 번째 터미널에서 `python app_server.py`로 API 서버를 실행합니다. 포트는 `5001`입니다.

부팅할 때 자동으로 실행하려면 [자동 실행 설정](deploy/README.md)을 따릅니다. 실제 Pi에서 설치와 재부팅을 확인했습니다.

## PC에서 웹과 테스트 실행하기

Node.js 22 이상을 설치하고 `web/.env.local`에 `VITE_USE_MOCK=true`를 설정하면 Pi 없이 예시 데이터를 볼 수 있습니다.

```sh
cd web
npm ci
npm run dev
```

브라우저에서 터미널에 표시된 주소를 엽니다. 기본 주소는 `http://localhost:5173`입니다.

웹 서버를 종료한 뒤 `web/`에서 코드 검사, 테스트, 빌드를 차례로 실행합니다.

```sh
npm run lint
npm test
npm run build
```

Python 테스트는 저장소 루트에서 실행합니다. Flask가 없으면 일부 API 테스트를 건너뜁니다.

```sh
python -m pip install Flask==2.2.2 Werkzeug==2.2.2 python-dotenv==0.21.0
python -B -m unittest discover -s tests
```

## 문서

[시스템 구조](docs/week0/01_시스템_구조.md) · [API 명세](docs/week0/05_API_명세.md) · [생육 단계 판정](docs/week1/단계_판정.md) · [웹과 Pi 연결](docs/week1/웹_Pi_연결.md)

## 이전 팀과 출처

이전 팀의 [머쉬룸 매니저](https://github.com/songjiheon/smartfarm-mushroom)를 이어받아 웹 대시보드와 재배 기록 기능을 발전시켰습니다.
이전 팀에는 장조성(팀장·일정·문서), 최동렬(AI 모델·DB), 이도현(앱), 송지헌(라즈베리 파이)이 참여했습니다.
