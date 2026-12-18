# Changelog

## v0.1.0-alpha — 2026-12-18 (미배포)

### 추가
- `pb3kpatch` 패치 도구 (Python, Linux/Windows/Termux, 의존성: `cryptography`)
  - 입력 APK 버전·SHA-256·Phrases 해시 검사 (`info`)
  - 원문 추출 → 번역 파일 JSON/CSV 생성·병합 (`extract-text`, `export-csv`, `import-csv`)
  - 번역 검사: 플레이스홀더/제어 토큰/상태/중복/폭 (`lint`), 진행률·미번역 목록 자동 생성 (`progress`)
  - Phrases(LZMA + 오프셋 테이블) 재생성, APK 재패킹, zipalign, v1+v2 서명, 결과 검증 (`patch`, `sign`, `verify`)
  - 의사 현지화 테스트 빌드 (`patch --pseudo`)
- 번역 원문 파일 `translations/ko-KR.json` / `ko-KR.csv` (1,889 문구, 번역 미기입)
- 문서: 리소스 포맷, 엔진 분석, 테스트 결과, 알려진 문제, 햅틱 검토, 설치 설명서
- GitHub Actions: 단위 테스트(Ubuntu/Windows × Py3.10/3.13), 번역 lint, 진행률 최신 여부, 재현성, apksig 서명 검증

### 미구현
- 한글 렌더링(네이티브 후킹 라이브러리, 한글 글리프 아틀라스)
