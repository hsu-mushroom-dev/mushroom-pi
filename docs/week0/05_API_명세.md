# 05. API 명세

> `app_server.py`가 제공하는 현재 API입니다. 기존 모바일 앱이 이 API를 쓰므로 **형식을 바꾸지 않고**, 새 기능은 새 엔드포인트로 추가합니다.

---

## 기본 정보

| 항목 | 값 |
|---|---|
| 주소 | `http://mushroom-pi:5001` (Tailscale) · `http://192.168.35.21:5001` (현장) |
| 형식 | JSON (UTF-8) |
| 인증 | **없음** (Sprint 4에서 추가 예정) |
| 실행 | `python app_server.py` (controller와 별도) |

---

## 엔드포인트 요약

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/` | 서버 상태 |
| GET | `/api/status` | 현재 센서 값·단계·장치 상태 (+ 필요 시 촬영) |
| GET | `/api/camera/<filename>` | 촬영 이미지 파일 |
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

`status.json`을 읽어 앱 형식으로 돌려줍니다. 마지막 촬영 후 **5초가 지났으면 이 요청 때 사진을 새로 찍습니다.**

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
| `temperature` | float | 온도 (°C). 읽기 실패 시 `0.0` |
| `humidity` | float | 습도 (%). 읽기 실패 시 `0.0` |
| `co2` | int | CO2 (ppm). 읽기 실패 시 `0` |
| `light` | int | 조도 (lux 환산값, 정수로 잘림) |
| `growth_stage` | string | `발생단계` · `생육단계` · `수확단계` |
| `system_status` | string | `정상` · `주의` · `위험` (파일 없으면 `대기`) |
| `disease_status` | string | 항상 `정상` (병해 판정 기능 없음, 자리만 있음) |
| `humidifier` · `fan` · `led` | bool | 장치 상태 (controller가 마지막으로 적용한 값) |
| `cooler` | bool | 항상 `false` (냉방 장치 없음, 자리만 있음) |
| `camera_image_url` | string \| null | 최신 이미지 주소 |
| `timestamp` | float | controller가 `status.json`을 쓴 시각 (Unix 초) |

> ⚠️ **읽기 실패가 `0`으로 바뀝니다.** 온도 `0.0`이 실제 값인지 실패인지 구분할 수 없습니다. 새 API에서는 `null`로 내려 주세요.
> ⚠️ `status.json`에는 `alerts`, `actions`(경고·조치 문구)도 있지만 **이 API에서는 빠집니다.** 대시보드에 필요하면 새 엔드포인트로 제공합니다.

**응답 500** (파일 읽기 오류): 위와 같은 형식에 기본값, `system_status: "주의"`, `disease_status: "확인 필요"`.

---

## GET `/api/camera/<filename>`

`camera/captures/` 폴더의 이미지 파일을 그대로 돌려줍니다.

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

| 상황 | 응답 |
|---|---|
| 잘못된 `device` | `{"result": "ok", "applied": false, "request": {...}}` (**오류 코드가 아닌 200**) |
| 반영 시점 | controller의 다음 주기 (최대 6초 뒤) |

> ⚠️ 수동 모드에서는 **요청하지 않은 장치도 마지막 수동 값으로 고정**됩니다. 예를 들어 팬만 켜도, 가습기는 이전 수동 값(없으면 꺼짐)으로 유지되고 자동 제어가 멈춥니다. 다 쓰면 반드시 `/api/settings`로 자동 모드로 돌려놓으세요.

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
| `false` | 수동 모드 (저장된 장치 값 유지) |
| 없음 | 바뀌지 않음, 현재 상태만 돌려줌 |

---

## 빠른 테스트

```bash
curl http://mushroom-pi:5001/api/status

curl -X POST http://mushroom-pi:5001/api/control \
  -H "Content-Type: application/json" -d '{"device":"led","value":true}'

curl -X POST http://mushroom-pi:5001/api/settings \
  -H "Content-Type: application/json" -d '{"auto_mode":true}'
```

---

## 추가 예정 (Sprint 2~4)

기존 API는 그대로 두고 아래를 추가합니다. 세부 형식은 해당 스프린트에서 확정합니다.

| 메서드 | 경로 | 내용 | 스프린트 |
|---|---|---|---|
| GET | `/api/history?from=&to=&metric=` | 센서 시계열 | S2 |
| GET | `/api/alerts` | 경고·조치 이력 (`alerts`, `actions`) | S3 |
| GET | `/api/growth` | 생육 면적, 성장률 | S2 |
| GET | `/api/forecast` | 예상 수확일, 남은 일수, 오차 범위 | S3 |
| GET | `/api/health` | 수집 서비스·센서·카메라 동작 상태 | S1 |

공통 원칙:
- 측정 실패는 `0`이 아니라 **`null`**
- 시각은 **ISO 8601 (KST)** 와 Unix 초를 함께
- 오류는 **HTTP 상태 코드**로 (`400`, `404`, `500`)
