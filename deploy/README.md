# Pi 자동 실행

**2026.12.22 실제 Pi에 설치했고, 재부팅 후 1분 5초 만에 센서 기록이 다시 시작됐습니다.** (센서 연결 전) 장치 작업과 재부팅은 승인 후 팀에 먼저 알립니다.
저장소 전체를 `/home/pi/mushroom`에 두고 `pi` 계정과 `/home/pi/smartfarm/bin/python`을 준비합니다.
수동 실행 중인 프로그램이 감지되면 설치가 중단됩니다. 기존 실행 방식을 확인하고 중복 실행을 피하세요.

## 설치와 확인

```bash
cd /home/pi/mushroom
sudo bash deploy/install.sh          # 다음 부팅부터 자동 실행
# 지금도 시작하려면 위 명령 대신 sudo bash deploy/install.sh --start
systemctl status mushroom mushroom-api
journalctl -b -u mushroom -u mushroom-api -f
```

재설치는 실행 중인 서비스를 재시작하지 않습니다. 두 서비스는 정상 종료(코드 0)와
오류 종료 모두 10초 후 계속 재시도합니다. 명시적으로 중지하면 재시작하지 않습니다.
제어 루프는 SIGINT로 종료하며 가습기 정리(최대 약 10초)를 포함해 30초까지 기다립니다.

## 재부팅 확인

RTC 배터리가 없으면 초기 시각이 틀릴 수 있어 제어기는 네트워크 연결을 요구하지 않고
부팅 후 45초까지만 시각 동기화를 확인합니다. 부팅 경과 시간을 기준으로 삼아 재시작 때
대기를 반복하지 않고 2분 중 남은 시간을 초기화와 첫 기록에 씁니다.
동기화를 확인하지 못하면 경고를 남기고 시작하므로 초기 기록 시각을 점검하세요.

승인된 재부팅 후 2분 이내에 두 서비스가 실행되고 이번 부팅의 센서 값이 갱신되는지 확인합니다.
`status.json`이 갱신되고 `data/mushroom.db`의 `sensor_log`에 새 행이 생기면 정상입니다.

```bash
systemctl is-active mushroom mushroom-api
journalctl -b -u mushroom -o short-monotonic --no-pager
stat /home/pi/mushroom/status.json
sleep 10
stat /home/pi/mushroom/status.json
```

## 중지와 제거

```bash
sudo systemctl stop mushroom-api mushroom
# 제거할 때만 아래 명령도 실행
sudo systemctl disable mushroom-api mushroom
sudo rm -f /etc/systemd/system/mushroom-api.service /etc/systemd/system/mushroom.service
sudo systemctl daemon-reload
```

코드, 환경 설정과 수집 데이터는 그대로 남습니다.
