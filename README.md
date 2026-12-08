# ballet_motion_edu

발레 기본기 3D 모션 교육 웹앱 (Three.js r128, 단일 HTML).

- `index.html` — 게시본 **v7**(5단계: 오른 발목 튐 제거, 2026-12-08). Vercel(balletmotionedu.vercel.app) 루트가 이 파일
- `ballet3d.html` — 현재 빌드(= v7)
- `releases/` — 게시본 사본(v6, v7)
- `src/` — 소스(core.js 솔버, figure.js, tutu.js, app.js, style.css, body.html), `build.py`로 조립
- `tests/` — 수치·회귀·영상 스크립트, `docs/ballet3d-spec.md` — 구현 메모
- `modeling/ballet_rig/` — 별도 3D 모델용: 기준 골격·점검 자세(GLB/JSON), 모델러 사양서(`BALLET_RIG_SPEC.md`), 다리·발 시험 모델(MPFB 2, CC0)과 생성 스크립트(`tools/`)
