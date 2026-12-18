# 폰트

| 파일 | 내용 | 라이선스 |
|---|---|---|
| `NotoSansKR-ExtraBold-subset.ttf` | Noto Sans KR ExtraBold(800) 서브셋: 한글 11,172자, 호환 자모, 기본 라틴, 문장부호·도형·전각 기호 | SIL Open Font License 1.1 (`OFL.txt`) |

- 원본: npm 패키지 `@expo-google-fonts/noto-sans-kr` 0.4.4의 `NotoSansKR_800ExtraBold.ttf`
  (SHA-256 `0cf9b50edb488028e138b928ce1ff50dd143d907f14f247ca462d3cad561ca41`, Google Fonts 배포본).
- 서브셋 명령: `pyftsubset NotoSansKR_800ExtraBold.ttf --unicodes="U+0020-007E,U+00A0-00FF,U+2010-2027,U+2030-203B,U+2190-2193,U+2460-2473,U+25A0-25FF,U+2605-2606,U+3000-303F,U+3131-318E,U+AC00-D7A3,U+FF01-FF5E" --layout-features='' --no-hinting --desubroutinize`
- 게임 본문 폰트는 굵은 산세리프라서 굵기를 맞추려고 ExtraBold를 골랐습니다. 다른 폰트는 `pb3kpatch patch --korean --font 파일.ttf`.
- 엔진 폰트는 `FE.amct`(2048×2048 **RGBA4444**) 안의 비트맵 글리프입니다. 한글은 이 텍스처 아래에 덧붙입니다(docs/KOREAN_RENDERING.md §3).
