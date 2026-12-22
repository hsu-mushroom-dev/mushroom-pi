# 웹 앱 문서

느타리버섯 스마트팜 웹 앱 (React + TypeScript PWA). 코드는 이 리포의 [`web/`](../../web) 폴더, 배포는 Vercel(Root Directory `web`).

- 보기(현재 상태, 실시간 영상, 그래프, 경고)는 링크만 있으면 누구나
- 장치 조작(환기팬, LED, 가습기, 자동/수동)은 관리자 로그인 후
- API 형식의 기준: [05 API 명세](../week0/05_API_명세.md#웹용-추가-api-sprint-14-형식-확정)
- 디자인: [Figma · 느타리버섯 스마트팜 웹 v1](https://www.figma.com/design/EJwIXF2uhVn648VroFUGns/)

## 현재 상태 (2026.12.22)

- https://mushroom-smartfarm.vercel.app 에 **예시 데이터**로 배포했다. 화면에 "시연용 예시 데이터예요"라고 표시된다.
- 실제 Pi API에 붙여 상태, 그래프, 영상, 사진 목록을 확인했다. 필요한 API는 모두 Pi에 설치됐다.
- 실행: `cd web && npm ci && npm run dev` (`.env.local`에 `VITE_USE_MOCK=true`, 목업 관리자 비밀번호 `demo`)
- 아이콘은 `lucide-react`, 폰트는 Pretendard 동적 서브셋(필요한 글자 조각만 받음)
- 남은 것: 관리자 비밀번호 설정, Pi 인터넷 공개(Funnel), 웹을 실제 데이터로 전환, 휴대폰 설치 확인 → [연결 순서](../week1/웹_Pi_연결.md)

## Codex 프롬프트

| 순서 | 문서 | 상태 |
|---|---|---|
| 1 | [Figma 디자인 요청](figma_디자인_프롬프트.md) | 완료 |
| 2 | [Figma 수정 요청 (1차 리뷰)](figma_수정_프롬프트.md) | 완료 |
| 3 | [Figma 수정 요청 (2차 리뷰, 다크 모드)](figma_수정_프롬프트_2차.md) | 완료 |
| 4 | [웹 개발 요청](개발_프롬프트.md) | 완료 (PR #1) |
