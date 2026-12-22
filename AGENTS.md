# 작업 규칙

## 변경 범위

- 요청 범위 밖의 리팩터링은 하지 않는다. 파일 줄바꿈은 LF로 유지한다.
- 루트는 Pi 제어와 API, `sensor/`는 센서 측정, `camera/`는 촬영·업로드, `ai/`는 생육 단계 예측을 담당한다.
- 웹 앱과 Node 관련 파일은 `web/`에, Pi 없이 실행할 Python 테스트는 `tests/`에 둔다.
- 생육 분석 실험은 `analysis/`, Pi 배포 설정은 `deploy/`, 팀 문서 원본은 `docs/`에 둔다.
- API를 바꾸면 `docs/week0/05_API_명세.md`도 같은 PR에서 수정한다.

## 운영 안전과 데이터

- Pi는 실제 버섯을 키우는 중이다. 사용자 승인 없이 Pi에 접속하거나 서비스를 중지·재시작하거나 장치를 조작하거나 기존 데이터를 삭제하지 않는다.
- 승인받은 하드웨어 작업은 팀에 먼저 알린다. 운영 서비스와 개발 코드가 같은 장치를 동시에 열지 않게 한다.
- 비밀 파일은 읽지 않는다. `.env`, `credentials.json`, `token.json`, `client_secret*.json`은 커밋하지 않는다.
- `data/`, 사진, DB, `.docx`, `.hwp`, 실행 상태 파일(`status.json`, `manual_control.json`)도 커밋하지 않는다.
- 센서 하나나 플러그가 실패해도 제어 루프는 계속 돌아야 한다. 읽기 실패는 `0`으로 채우지 않고 `null`(Python의 `None`)로 전달한다.

## 확인

- PC에는 Pi 전용 모듈(`gpiozero`, `board`, `neopixel`, `tapo`, 센서 모듈)이 없으므로 테스트에는 가짜 객체를 쓴다. `tests/test_tapo_optional.py`를 참고한다.
- 실제 하드웨어에서 확인하지 않은 동작을 확인했다고 쓰지 않는다.

루트에서 Python 테스트를 실행한다.

```sh
python -B -m unittest discover -s tests
```

`web/`에서 다음 명령을 순서대로 실행한다.

```sh
npm ci
npm run lint
npm test
npm run build
```

## 협업

- `develop`에서 작업 브랜치를 만들고 `develop`으로 PR을 보낸다. 다른 팀원 1명이 확인한 뒤 병합한다.
- 커밋 메시지는 `feat:`, `fix:`, `docs:`, `chore:` 중 하나로 시작하고 한국어로 작성한다.
- 커밋과 PR에 AI 공동 작성자 표시나 "Generated with" 문구를 넣지 않는다.
- PR에는 변경 내용과 이유, 확인 방법과 결과, Pi 서비스 재시작 필요 여부를 적는다.
