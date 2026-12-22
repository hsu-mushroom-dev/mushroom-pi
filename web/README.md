# 느타리 스마트팜

## 로컬 실행

Node.js 22.22 이상 또는 24 LTS와 npm을 권장합니다. 저장소 루트에서 실행합니다.

```powershell
cd web
npm install
Copy-Item .env.example .env.local
npm run dev
```

- `.env.local`에서 `VITE_USE_MOCK=true`로 두면 Pi 없이 모든 탭을 체험할 수 있습니다. 관리자 비밀번호는 `demo`입니다. 사진과 영상은 같은 WebP를 쓰고 새로고침 시 목업 장치가 초기화됩니다.
- 목업 모드에서만 화면 상단에 ‘시연용 예시 데이터예요’를 표시하고 로그인 창에 ‘체험용 비밀번호: demo’를 안내합니다.
- 실제 연결은 `VITE_USE_MOCK=false`와 `VITE_API_BASE_URL=https://<재배기 호스트>`를 설정하고 서버를 다시 시작합니다. 주소 끝에 `/api`를 붙이지 않습니다. VITE 변수는 브라우저에 공개되므로 비밀값을 넣지 않습니다.
- `npm test`, `npm run lint`, `npm run build`로 검증합니다. 포맷은 `npm run format`을 사용합니다.
- `npm run build` 후 `npm run preview`에서 설치와 오프라인 앱 셸을 확인할 수 있습니다. 실서비스는 HTTPS가 필요합니다. 목업에서는 MSW가 같은 경로의 서비스 워커를 사용하므로 앱 업데이트와 셸 캐시는 실제 모드 빌드에서 검사합니다. 두 모드는 별도 포트에서 확인하세요.
- 설치 가능한 브라우저에서 메뉴의 앱 설치하기를 누릅니다. 아이폰은 사파리에서 공유 → 홈 화면에 추가를 선택합니다. 설치된 앱에서는 설치 메뉴가 숨겨집니다.

## Vercel 연결

1. 저장소를 가져오고 Root Directory를 `web`, 프레임워크를 Vite로 선택합니다. 빌드는 `npm run build`, 출력은 `dist`입니다.
2. Settings → Environment Variables에서 Preview와 Production 각각에 위 두 환경 변수를 설정하고 변경 시 다시 빌드합니다. 목업 시연은 Preview에서만 사용하는 것을 권장합니다.
3. Settings → Git → Ignored Build Step에 `git diff --quiet HEAD^ HEAD -- .`를 입력합니다. web 디렉터리 기준으로 변경이 없는 커밋을 건너뜁니다.
4. Flask에서 배포 출처의 CORS, OPTIONS, Authorization, Content-Type을 허용하고 카메라와 API 모두 관람자 기기에서 접근 가능한지 확인합니다. 장치 제어와 설정에 서버 측 인증을 적용하기 전에 외부 공개하지 마세요. 스트림과 사진의 HTTP 캐시 방지는 서버에서도 Cache-Control을 no-store로 설정합니다.

## 아이콘 매핑

lucide-react를 사용합니다. 크기는 24px, strokeWidth는 1.8, 색은 currentColor입니다.

| Figma | Lucide |
|---|---|
| temperature | Thermometer |
| humidity | Droplet |
| co2 | Wind |
| light | Sun |
| fan | Fan |
| led | Lightbulb |
| humidifier | Droplets |
| home | House |
| video | Video |
| history | ChartLine |
| control | SlidersHorizontal |
| menu | Menu |
| expand | Maximize |
| calendar | Calendar |
| arrow | ChevronRight |
