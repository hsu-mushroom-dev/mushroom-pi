# 05. API 명세

> `app_server.py`가 제공하는 현재 API입니다. S4부터 기존 모바일 앱도 제어하려면 관리자 로그인이 필요합니다.

---

## 기본 정보

| 항목 | 값 |
|---|---|
| 주소 | `http://mushroom-pi:5001` (Tailscale) · `http://192.168.35.21:5001` (현장) |
| 형식 | JSON (UTF-8) |
| 인증 | 조회 공개, 조작은 관리자 Bearer 토큰 필요 |
| 실행 | `python app_server.py` (controller와 별도) |

---

## 엔드포인트 요약

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/` | 서버 상태 |
| GET | `/api/status` | 현재 센서 값·단계·장치 상태 및 최신 사진 주소 |
| GET | `/api/camera/<filename>` | 촬영 이미지 파일 |
| POST | `/api/auth/login` | 관리자 세션 발급 |
| POST | `/api/control` | 장치 하나 수동 ON/OFF (수동 모드로 전환됨) |
| POST | `/api/settings` | 자동/수동 모드 전환 |

---

## GET `/`

서버가 살아 있는지 확인합니다.

```json
{
  "message": "Smart Mushroom Status Server",
  "status": "running",
  "source": "/home/pi/mushroom/status.json",
  "controller_running": false
}
```

> `controller_running`은 app_server가 **직접 켠** controller만 셉니다. 현재는 controller를 따로 켜므로 항상 `false`입니다. 실제 동작 여부는 `/api/status`의 `timestamp`가 최근인지로 판단하세요.

---

## GET `/api/status`

`status.json`을 읽어 앱 형식으로 돌려줍니다. 요청 시 촬영하지 않습니다. controller가 5분마다 저장한 사진 중 DB에서 확인되는 최신 사진 주소를 제공합니다. DB를 읽을 수 없거나 새 사진이 없으면 `camera/captures/`의 최신 사진을 사용하고, 둘 다 없으면 `null`입니다.

**응답 200**

```json
{
  "temperature": 20.4,
  "humidity": 91.0,
  "co2": 956,
  "light": 0,
  "growth_stage": "생육단계",
  "system_status": "주의",
  "disease_status": "정상",
  "humidifier": true,
  "fan": true,
  "cooler": false,
  "led": false,
  "camera_image_url": "http://mushroom-pi:5001/api/camera/20260605_142022.jpg",
  "timestamp": 1780640401.24
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `temperature` | float | 온도 (°C). 읽기 실패 시 `null` |
| `humidity` | float | 습도 (%). 읽기 실패 시 `null` |
| `co2` | int | CO2 (ppm). 읽기 실패 시 `null` |
| `light` | int | 조도 (lux, 정수). 읽기 실패 시 `null` |
| `growth_stage` | string | `발생단계` · `생육단계` · `수확단계` |
| `system_status` | string | `정상` · `주의` · `위험` (파일 없으면 `대기`) |
| `disease_status` | string | 항상 `정상` (병해 판정 기능 없음, 자리만 있음) |
| `humidifier` · `fan` · `led` | bool | 장치 상태 (controller가 마지막으로 적용한 값) |
| `cooler` | bool | 항상 `false` (냉방 장치 없음, 자리만 있음) |
| `camera_image_url` | string \| null | 최신 이미지 주소 |
| `timestamp` | float | 센서 측정 주기 완료 시각 (Unix 초). 파일이나 시각이 없으면 0 |
| `mode` · `manual_until` | string · number 또는 null | controller가 적용한 모드와 만료 시각. 기존 파일이나 대기 상태에서는 생략 가능 |

측정 실패는 `null`이며 조도 0은 유효합니다. 센서를 다시 읽지 않고 명령만 반영하면 `timestamp`를 유지합니다. 웹은 30초 초과 시 오래된 상태로 판단합니다. 파일 읽기 오류는 500과 `{"error":"상태 파일을 읽을 수 없습니다"}`를 반환합니다.

---

## GET `/api/camera/<filename>`

`YYYYMMDD_HHMMSS.jpg`는 KST 기준 `data/images/YYYY-MM-DD/HHMMSS.jpg`로 연결합니다. 기존 `camera/captures/` 사진도 원래 파일명으로 조회할 수 있습니다.

```
GET /api/camera/20260605_142022.jpg   →  image/jpeg
```

---

## POST `/api/control`

장치 하나를 켜거나 끕니다. **호출하면 자동으로 수동 모드가 됩니다.**

**요청**

```json
{ "device": "fan", "value": true }
```

| 필드 | 값 |
|---|---|
| `device` | `humidifier` · `fan` · `led` |
| `value` | `true` (켜기) · `false` (끄기) |

**응답**

```json
{ "result": "ok", "manual_mode": true, "device": "fan", "value": true, "applied": true }
```

`device`가 목록에 없거나 `value`가 JSON 불리언이 아니면 400입니다. `applied: true`는 명령 저장 성공을 뜻합니다. 웹은 요청 시작부터 10초 안에 2초 간격으로 `/api/status`의 최신 장치 값 또는 모드를 확인합니다. 플러그 연결이 끊기면 가습기 상태는 꺼짐입니다.

수동 전환 시 30초 이내의 `status.json`에 기록된 실제 상태를 복사합니다. 없거나 오래됐으면 모두 꺼짐에서 시작합니다. 수동 조작마다 `manual_control.json`의 `manual_until`을 현재 시각에서 30분 뒤로 갱신합니다. controller는 API가 중지돼도 만료 시 자동 제어로 복귀하며, 만료 시각이 없는 옛 파일도 만료로 봅니다.

만료 시각이 현재보다 31분 넘게 미래인 경우에도 만료로 처리합니다. Pi 시계가 과거로 돌아갈 수 있기 때문입니다.

첫 측정이 끝나면 대기 중인 최신 명령을 적용합니다. 이후 controller는 측정 사이의 6초 대기 중과 센서를 읽는 동안 0.5초마다 변경과 만료를 확인합니다. 마지막 측정값으로 제어할 때는 측정 시각을 유지하고 DB에 추가 기록하지 않습니다. 새 측정이 끝나면 최신 명령을 다시 확인합니다. 플러그 통신 중에는 반영이 지연될 수 있습니다.

---

## POST `/api/settings`

자동/수동 모드를 바꿉니다.

**요청** (`auto_mode` 또는 `autoMode` 둘 다 가능)

```json
{ "auto_mode": true }
```

**응답**

```json
{ "result": "ok", "manual_mode": false, "request": { "auto_mode": true } }
```

| `auto_mode` | 결과 |
|---|---|
| `true` | 자동 모드 (센서 기준 제어) |
| `false` | 수동 모드 시작 또는 30분 연장 |
| 누락, 불리언 외 값, 두 키의 값 불일치 | 400 |

응답의 `request`는 항상 `auto_mode`로 표기합니다.

---

## 웹용 추가 API (Sprint 1~4, 형식 확정)

웹 앱(이 리포의 `web/`)과 백엔드가 이 형식을 기준으로 개발합니다. **바꿀 때는 이 문서를 먼저 고치고** 양쪽에 알립니다.

### 공통 원칙

| 항목 | 규칙 |
|---|---|
| 공개 주소 | `https://mushroom-pi.tail7b082d.ts.net` (Tailscale Funnel, S4) |
| CORS | Pi의 `WEB_ORIGINS`에 쉼표로 나열한 출처와 정확히 일치할 때만 허용. 기본 `http://localhost:5173`. 배포 주소는 별도 등록 |
| 시각 | Unix 초(`t`, 숫자). 화면 표시는 웹에서 KST로 변환 |
| 측정 실패 | `0`이 아니라 **`null`** |
| 오류 | HTTP 상태 코드 + `{"error": "메시지"}` (`400`, `401`, `404`, `429`, `500`) |
| 권한 | 조회(GET)는 공개. **조작(`/api/control`, `/api/settings`)은 `Authorization: Bearer <token>` 필요** |

모든 `/api` 응답은 오류까지 `Cache-Control: no-store`, `Vary: Origin`을 포함합니다. OPTIONS는 인증 없이 GET·POST 및 Authorization·Content-Type을 허용합니다. 와일드카드와 쿠키 인증은 지원하지 않습니다.

수집 DB가 아직 없으면 기록과 사진은 빈 목록으로, 생육은 활성 주기 없음으로 처리합니다. 기존 DB 읽기 오류는 503입니다.

### 엔드포인트

| 메서드 | 경로 | 권한 | 스프린트 |
|---|---|---|---|
| GET | `/api/status` (필드 추가) | 공개 | S1 |
| GET | `/api/health` | 공개 | S1 |
| GET | `/api/history` | 공개 | S2 |
| GET | `/api/stream` | 공개 | S2 |
| GET | `/api/images` | 공개 | S2 |
| GET | `/api/growth` | 공개 | S2 |
| GET | `/api/forecast` | 공개 | S3 |
| GET | `/api/alerts` | 공개 | S3 |
| POST | `/api/auth/login` | 공개 | S4 |
| POST | `/api/control`, `/api/settings` | **관리자** | S4 |

### GET `/api/status` 추가 필드

```json
{
  "temperature": 20.4, "humidity": null, "co2": 956, "light": 0,
  "growth_stage": "생육단계", "system_status": "주의",
  "humidifier": true, "fan": true, "led": false,
  "camera_image_url": "https://.../api/camera/20270112_142000.jpg",
  "timestamp": 1799648400.2,

  "mode": "manual",
  "manual_until": 1799650200,
  "humidifier_available": true,
  "status_reasons": ["습도 센서 읽기 실패"]
}
```

| 필드 | 설명 |
|---|---|
| `mode` | `auto` · `manual` |
| `manual_until` | 수동 모드가 자동으로 돌아가는 시각 (자동 모드면 `null`). 수동 조작 후 30분 |
| `humidifier_available` | Tapo 플러그 연결 여부. `false`면 가습기 버튼 비활성 |
| `status_reasons` | `system_status`가 주의·위험인 이유 (최대 3개). 수동 모드에서는 기존 경고 뒤에 “수동 모드 사용 중”을 추가 |

### GET `/api/health`

```json
{ "collector": "running", "last_sensor_t": 1799648400, "last_image_t": 1799648100,
  "sensors": { "dht11": "ok", "mhz14a": "ok", "cds": "fail" }, "camera": "ok" }
```

- `last_sensor_t`, `last_image_t`는 미래 기록을 제외한 최신 Unix 초이며 기록이 없으면 `null`입니다. DB가 없거나 잠겨 읽을 수 없거나 비어 있어도 HTTP 200으로 두 시각은 `null`, 수집기는 `stopped`, 센서와 카메라는 `fail`을 반환합니다.
- 마지막 센서 기록이 90초 이내면 `running`, 그 외에는 `stopped`이며 모든 센서를 `fail`로 표시합니다.
- 수집 중에는 최근 5분(경계 포함)에 센서별 유효값이 한 번이라도 있으면 `ok`, 모두 NULL이면 `fail`입니다. DHT11은 같은 행에 온도와 습도가 모두 있어야 합니다.
- 조도 센서(CDS)는 분리해도 0으로 읽힐 수 있어 실제 어둠과 구분할 수 없습니다. 0은 유효값입니다.
- 카메라는 5분 촬영 주기를 고려해 마지막 사진 기록이 11분 이내면 `ok`, 그 외에는 `fail`입니다.

### GET `/api/history?from=&to=&step=`

필수 정수 초 범위 [from, to)에서 from=0은 첫 기록부터입니다. 양의 정수 step은 생략하거나 너무 작으면 1,000점 이하가 되도록 조정하며 실제 값을 반환합니다. t는 구간 시작입니다. 센서별로 NULL을 제외하고 평균을 내며 전부 NULL이면 null입니다. 기록 사이의 연속 빈 구간은 첫 칸에만 전체 null 점을 둡니다. 잘못된 조회 인자는 400과 `{"error":"..."}`를 반환합니다.

```json
{ "from": 1799562000, "to": 1799648400, "step": 300,
  "points": [ { "t": 1799562000, "temperature": 20.1, "humidity": 90.5, "co2": 980, "light": 120 } ] }
```

### GET `/api/stream`

`multipart/x-mixed-replace` MJPEG, 약 5fps, 1280×720 이하. 같은 사용자로 실행하는 controller와 서버가 /dev/shm에서 시청 중에만 영상을 공유합니다. 카메라 미응답 또는 서버 프로세스당 8명 초과 시 503입니다. 마지막 프레임이 2초를 넘으면 연결을 종료합니다.

### GET `/api/images?limit=50&before=`

실제 파일이 있는 사진만 최신순으로 반환합니다. limit 기본 50, 최대 100입니다. 같은 초에는 id 오름차순으로 1µs씩 더해 t를 구분합니다. 다음 사진이 있으면 마지막 t를 next_before로 반환하고 없으면 null입니다. 다음 요청에 이 값을 그대로 before로 보내면 그보다 이전 사진만 반환합니다.

```json
{ "images": [ { "t": 1799648100, "url": "https://.../api/camera/20270112_141500.jpg" } ], "next_before": 1799633100 }
```

### GET `/api/growth`

활성 재배 주기가 없으면 404와 `{"error":"..."}`를 반환합니다. 면적 자료가 없으면 `points`가 빈 배열입니다.

```json
{ "batch": { "id": 1, "name": "1주기", "start_t": 1799366400 },
  "points": [ { "date": "2027-01-12", "area_ratio": 18.4, "growth_rate": 3.1 } ] }
```

- `area_ratio`: 재배 칸 대비 버섯 면적(%). 하루 사진 6장 이상의 중앙값을 최근 3일 평균한 값입니다.
- `growth_rate`: `area_ratio`의 전날 대비 증가(%p/일).
- 입상일부터 마지막 측정일까지 날짜를 모두 넣고, 측정이 없는 날은 `null`입니다.

### GET `/api/forecast`

```json
{ "available": true, "stage": "생육단계",
  "harvest_from": "2027-01-16", "harvest_to": "2027-01-18", "days_left": 3,
  "basis": { "avg_temperature": 18.9, "avg_humidity": 89.2, "avg_co2": 1120, "out_of_range_minutes": 45 },
  "updated_t": 1799820000 }
```

예상할 수 없으면 HTTP 200으로 `{ "available": false, "reason": "..." }`를 반환합니다.

| `reason` | 뜻 |
|---|---|
| `진행 중인 재배가 없어요` | 등록된 주기가 없거나 이미 수확함 |
| `생육 데이터 수집 중` | 면적을 잰 날이 4일보다 적거나 버섯이 커지지 않음 |
| `센서 자료가 부족해요` | 온도, 습도, CO₂ 중 기록이 하나도 없는 항목이 있음 |

- `days_left`: 오늘부터 `harvest_from`까지 남은 날. 예상일이 지나면 두 날짜를 오늘로 표시하고 0입니다.
- `basis`: 입상 후 평균과, 단계별 목표 범위를 하나라도 벗어난 시간(분). 기록이 없던 시간은 세지 않습니다.
- DB 읽기 오류는 503입니다. 계산 방법: [면적과 예상 수확일](../week1/면적_수확예측.md)

### GET `/api/alerts?limit=50`

```json
{ "alerts": [ { "id": 12, "t": 1799645000, "level": "주의", "type": "humidity_low",
  "message": "습도 낮음 · 82%", "action": "가습기 물을 확인하세요", "resolved_t": null } ] }
```

`level`: `주의` · `위험`. `type`: `temperature_high`, `temperature_low`, `humidity_low`, `humidity_high`, `co2_high`, `sensor_fail`, `sensor_stuck`, `camera_fail`.

발생 시각이 최신인 순서로 해제된 이력도 포함한다. 같은 초에는 큰 id가 먼저다.
`limit`은 기본 50, 최대 100이며 0이나 잘못된 숫자는 400을 반환한다.
`t`와 `resolved_t`는 Unix 초이며 미해제 시 `resolved_t`는 null이다.
DB나 `alert_log`가 없으면 `{"alerts":[]}`, DB 읽기 오류는 503이다.

#### 발생과 해제

- 제어기가 매 측정마다 현재 단계의 `MUSHROOM_PROFILES`와 비교한다. 온습도는 최솟값 미만 또는 최댓값 초과, CO₂는 최댓값 초과가 5분 연속이면 발생한다. 정상 범위에 2분 연속 머물면 해제한다. 반대 방향 이탈은 정상이 아니다. 결측이나 단계 변경은 범위 판정 시간을 초기화하며 열린 건은 유지한다.
- 기본은 주의다. 온도가 범위를 3°C 초과해 벗어나거나 습도가 하한보다 10%p 넘게 낮거나 CO₂가 `co2_danger`를 초과하면 위험이다. 열린 건은 위험으로 즉시 승급하고 메시지를 바꾸며 최초 발생 시각과 최고 심각도를 유지한다.
- `sensor_fail`은 온도·습도·CO₂·조도별로 5분 연속 결측이면 위험이다. 제어에 쓸 측정값이 없으므로 전원과 배선 점검을 안내한다. 정상 수신이 2분 이어지면 해제한다. 센서 경고 메시지의 첫 단어는 채널 이름이다.
- `sensor_stuck`은 MH-Z14A가 전송하는 정수 ppm 값이 10분 이상 완전히 같으면 주의다. 1 ppm 단위에서도 변화가 없으면 환기 후 값 변화를 확인한다. 값이 달라지면 해제하며 결측은 연속 시간을 끊는다. DHT11의 온도·습도는 float 변환 후에도 1°C·1% 단위여서 안정된 환경에서 장시간 같을 수 있다. CdS는 10비트 ADC를 소수 첫째 자리 lux로 환산하며 밤의 0과 고정 조명에서도 같은 값이 정상이다. 두 장치는 고정 판정에서 제외한다.
- `camera_fail`은 마지막 사진 기록 이후 11분을 초과하면 주의이며 새 사진 기록으로 해제한다. 시작 시 사진이 없으면 첫 측정부터, 있으면 마지막 등록 사진의 시각으로 초기 경과 시간을 추정한다. 이후 `image_log`의 새 id로 촬영을 확인한다.
- 지속 시간은 단조 시계로 잰다. 재시작하면 진행 중이던 판정 시간은 새로 재고 같은 종류의 열린 행을 이어 쓴다. 센서 경고는 채널별로 구분한다. 플러그 연결 상태는 `status_reasons`에서만 제공한다.

### POST `/api/auth/login`

```json
요청  { "password": "..." }
응답  { "token": "...", "expires_t": 1799691600 }     // 12시간
실패  401 { "error": "비밀번호가 맞지 않아요" }
      429 { "error": "잠시 후 다시 시도하세요" }     // 5회 실패 시 5분
```

Pi의 `.env`에서 `ADMIN_PASSWORD`를 설정합니다. 미설정 또는 8자 미만이면 로그인은 501, 조작은 401입니다. 연속 5회 실패하면 다섯 번째부터 모든 출처에 5분간 429를 반환합니다. 세션과 잠금은 단일 API 프로세스 메모리에서 관리하며 재시작 시 초기화됩니다. 외부 접속에는 HTTPS를 사용하세요.

### POST `/api/control`, `/api/settings` (권한 추가)

요청·응답 형식은 위의 기존 형식 그대로. `Authorization` 헤더가 없거나 토큰이 만료되면 `401`. 잘못된 `device`는 `400`.

## 빠른 테스트

인증 없이 현재 상태를 조회합니다.

```sh
curl http://mushroom-pi:5001/api/status
```
