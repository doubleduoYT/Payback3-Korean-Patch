# Changelog

## v0.2.0-alpha.3 — 2026-12-19 (미배포, 실기기 미검증)
- 터치 진동을 **메뉴·UI 버튼을 누를 때만** 울리도록 변경 (클릭음 `0x20` 기준, 조작 버튼·게임 중 HUD 아이콘 제외).
  `touch` 설정: 0=끔, 1=버튼만(기본), 2=모든 터치 / `--touch-haptics off|buttons|all` (`on`=buttons)
- 고정 서명 키 사용 시작(이후 빌드끼리 업데이트 설치 가능). 이전 테스트 빌드(CI 일회용 키, 로컬 테스트 키)와는 서명이 달라 한 번은 삭제 후 설치 필요
- 번역 검수 수정 11건 반영

## v0.2.0-alpha.2 — 2026-12-18 (미배포, 실기기 미검증)

### 변경
- 개발자 번역 1,822문구를 한글 렌더링 레이어와 통합해 테스트 빌드 (번역 제외 67개·서식 토큰 보존, 테스트 문자열 미적용)
- 한글 아틀라스 재생성: KS X 1001 + 번역문 사용 글자 → 2,437자, 2048×3584 (누락 0)
- Draft Release 워크플로: 기본 태그 `v0.2.0-alpha.2-test`, 빌드 후 정적 검사 실행·`check-previews.zip` 첨부

### 추가
- `scripts/check_korean.py`: 저장/제외/토큰/글리프/영어 호환/길이·고정 버퍼/폭·줄바꿈 검사 + 메뉴·긴 튜토리얼·영어 미리보기
- `scripts/kosim.py`: 폭·줄바꿈 모델과 미리보기 렌더러 공용 모듈 (`preview_text.py`가 사용)
- 문서: KOREAN_RENDERING §6 버퍼 분석, KNOWN_ISSUES 14–15, TEST_RESULTS alpha.2

### 유지
- 햅틱 기능·기본값 그대로 (터치 on, 이벤트 on, 세기 50)
- 멀티플레이 인증은 수정·우회하지 않음 (KNOWN_ISSUES 9)

## 번역 데이터 — 2026-12-18
- 검수 수정 (개발자 요청): #2258 Prison 감옥→죄수복(의상), #1501 Caps 모자→탈취 목표(전리품 탈취 설정), #1452 Insane 광기→초극한,
  #2457 Sir Doner 경 도너→도너 경, #1756/1757 "군용 공군기지"→"공군기지", #1310 차량 class 표기 "유형"→"등급"(#1490·3025·3027과 통일),
  크레딧 제목 #851/854/861/865(#Coding/#Graphics/#Sound/#Music) 번역 — translated 1,826 / skip 63
- 개발자(DoubDu)가 작성한 한국어 번역 반영: 1,822문구 translated, 67 skip (lint 오류·경고 0, 사용 글자 769자 모두 KS X 1001 아틀라스에 포함)

## v0.2.0-alpha.1 — 2026-12-18 (미배포, 실기기 미검증)

### 추가
- **한글 렌더링 레이어 `libpb3ko.so`** (ARM64, NDK 없이 clang/lld로 빌드, 재현 가능)
  - 텍스트 그리기/폭 계산/부분 폭/그리기 변형 4개 함수 후킹, UTF-8 → 임시 바이트 치환 + 스프라이트 교체 방식
  - 영어·유럽어(CP1252) 문자열은 원래 함수로 그대로 전달
  - 후킹 전 3.0.3 프롤로그 검사(불일치 시 아무것도 패치하지 않음), APKVision 코드와 독립
- 한글 글리프 아틀라스: Noto Sans KR ExtraBold(OFL) 서브셋, FE.amct를 2048×3584 RGBA4444로 확장 (KS X 1001 2,350자 + 번역문 글자)
- 햅틱: 터치(누를 때), 효과음 번호 기반 사격/피격/충돌 진동, on/off·세기·길이 설정(빌드 옵션 + `pb3ko.ini`), 효과음 번호 기록 모드
- `pb3kpatch patch --korean` (+ `--test-strings`, `--hangul-set`, `--font`, `--haptics*`, `--keep-work`)
- AMCT 텍스처 읽기/쓰기, 순수 파이썬 LZMA 디코더(lc=5 props), ELF DT_NEEDED 교체
- 렌더링 확인용 테스트 문자열 6개(`translations/test-strings.json`, 번역 아님)
- 오프라인 미리보기 `scripts/preview_text.py`, 문서 KOREAN_RENDERING / DEVICE_TESTING / HAPTICS
- GitHub Actions: 네이티브 단위 테스트·크로스 빌드, 수동 실행 Draft Release 워크플로(`test-apk-draft.yml`)

### 수정
- 문서의 FE.amct "ASTC" 표기 오류 → RGBA4444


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
