# 테스트 결과

**정적 검사**(이 저장소/분석 환경에서 실제로 실행한 것)와 **실기기 검사**(Galaxy A07 등에서 실행해야 하는 것)를 구분합니다.
실행하지 않은 항목은 "미실행"으로 표기합니다.

## v0.2.0-alpha.1 (2026-12-18) — 한글 렌더링 레이어 + 햅틱

### A. 정적 검사 (실행함)

| 항목 | 결과 | 근거 |
|---|---|---|
| libpb3ko.so arm64 빌드 | ✅ | clang 18.1.3 + lld, `native/pb3ko/build.sh`. NEEDED: libOpenSLES/liblog/libdl/libc, PT_LOAD 16 KiB 정렬 |
| libpb3ko.so 재현성 | ✅ | 2회 빌드 동일 SHA-256 (`36f4ae2b…2cfa`, 패치 전 원본 상태) |
| 후킹 지점 프롤로그 확인 | ✅ | 6곳 모두 PC-상대 명령 없음(트램펄린 이동 안전). 런타임에도 같은 값인지 검사 후 패치 |
| 트램펄린 디스어셈블 | ✅ | 원래 명령 4개 + `adrp/ldr/br x16` (llvm-objdump) |
| 텍스트 변환 C 단위 테스트 | ✅ | `test_kotext.c` (ASan/UBSan): 감지, 변환, 슬롯 교체/복원, font 1, 대소문자 풀, 조각 나누기(300자 → 3조각, 색 유지), 잘린 UTF-8 |
| Python 테스트 | ✅ | `pytest` 22개 통과 (아틀라스, 글리프 맵, ELF DT_NEEDED 교체, 설정 블롭, `--korean` 전체 패치 재현성) |
| DT_NEEDED 교체 | ✅ | `libOpenSLES.so` → `libpb3ko.so` (llvm-readelf). VERNEED(libc/libdl/libm)와 문자열 공유 시 거부 테스트 |
| FE.amct 확장 | ✅ | 2048×2048 → 2048×3584, 기존 영역 바이트 동일, 글리프 2,437자 |
| 오프라인 렌더링 미리보기 | ✅ | `scripts/preview_text.py` — 실제 C 변환 코드로 font 0/1에 한글·라틴 혼합 문자열을 그려 기준선/크기/간격 확인 (실기기 렌더링 아님) |
| 실제 입력으로 테스트 APK 빌드 | ✅ | `Payback3-KoPatch-v0.2.0-alpha.1-test.apk` 259,110,064 B, SHA-256 `0714c960ea9633aef078f3322faa2a7333abbe968a2e20842c11f87f4f22d824` (로컬 테스트 키) |
| 테스트 APK 재현성 | ✅ | 같은 입력·키로 2회 빌드 동일 SHA-256 |
| 변경 엔트리 | ✅ | FE.amct, Phrases 2개, libpayback3.so 변경 + libpb3ko.so 추가 + 서명 파일 |
| 서명 검증 (Google apksig 2.3.0, minSdk 18) | ✅ | `verified=true v1=true v2=true` |

### B. 실기기 검사 (미실행)

| 항목 | 상태 |
|---|---|
| 설치·실행, `pb3ko` 로그의 "text layer on" | 미실행 |
| 메뉴의 테스트 문자열(플레이 테스트 등) 표시·정렬·크기 | 미실행 |
| 영어/독일어 등 기존 문구 회귀 | 미실행 |
| 터치 햅틱 / 세기 설정 / pb3ko.ini 적용 | 미실행 |
| 효과음 번호 수집(`log_sounds`) → 이벤트 햅틱 | 미실행 (번호 매핑 자체가 기기 필요) |

방법: docs/DEVICE_TESTING.md

## v0.1.0-alpha (2026-12-18)

### A. 정적 검사 (실행함)

| 항목 | 결과 | 근거 |
|---|---|---|
| 입력 APK SHA-256 기록 | ✅ | `08fbb6faca2d6a76e1dab21bbf99500e794ebcad0d56fe0c222769683cec4405` |
| 버전 검사 (package/versionName) | ✅ | `pb3kpatch info` → net.apex_designs.pb3 / 3.0.3 / 20 |
| Phrases 디코드 → 재인코드 → 디코드 일치 | ✅ | 8개 슬롯 × 3050 ID 전부 동일 |
| Phrases_main 크기 고정(97,600 B) 유지 | ✅ | 엔진 로더의 고정 memcpy 크기와 일치 |
| 패치 결과 APK에서 변경된 엔트리 | ✅ | Phrases 2개 + 서명 파일만 변경, 나머지 935개 엔트리 CRC 동일 |
| zipalign (4 B / .so 16 KiB) | ✅ | `pb3kpatch verify` alignment_problems = [] |
| v2 서명 검증 (자체 구현) | ✅ | `pb3kpatch verify` |
| v1 + v2 서명 검증 (Google apksig 2.3.0) | ✅ | `verified=true v1=true v2=true` |
| 재현성 (같은 입력 2회 빌드 → 동일 SHA-256) | ✅ | `100a155f…797e` 두 번 동일 |
| 단위 테스트 | ✅ | `pytest` 13개 통과 (합성 APK 사용, 게임 데이터 불필요) |
| 번역 데이터 lint | ✅ | 1,889 엔트리, 오류 0 |
| APK 용량 변화 | ✅ | 258,701,143 → 258,700,307 B (−836 B) |
| 한국어(한글) 인코딩 | ❌ 불가(당시) | 엔진이 CP1252 1바이트 전용 → v0.2.0에서 `--korean`으로 해결 |

### B. 실기기 검사 (미실행)

이 환경에는 Android 기기/에뮬레이터가 없어 아래 항목은 **하나도 실행하지 않았습니다.**
테스트 APK: `Payback3-KoPatch-v0.1.0-alpha-pseudo-test.apk` (SHA-256 `100a155fbbe8e28424c6d4955fd59586144c89f1ede2b2109a4698fab8b5797e`)
— 모든 영어 문구를 `[Play]`처럼 대괄호로 감싼 **의사(pseudo) 현지화 빌드**로, 텍스트 교체 경로가 기기에서 동작하는지 확인하는 용도입니다.

| 항목 | 상태 | 확인 방법 |
|---|---|---|
| APK 설치 | 미실행 | 원본(다른 서명) 제거 후 설치. `adb install` 또는 파일 관리자 |
| 실행 및 초기 로딩 | 미실행 | libstub/PairIP 서명 검사로 종료되는지 확인 |
| 메인 메뉴 진입 | 미실행 | |
| 텍스트 교체 확인 | 미실행 | 기기 언어 한국어/영어에서 메뉴가 `[Play]` `[Options]`로 보이는지 |
| 글자 깨짐 / UI 잘림 | 미실행 | 대괄호 2글자 추가로 긴 문구 잘림 여부 |
| 미션 진입 / 게임 플레이 | 미실행 | |
| 설정 저장 | 미실행 | 설정 변경 → 재실행 후 유지 |
| 기존 기능 회귀 | 미실행 | 독일어 등 다른 언어는 원문 유지 확인 |
| 한국어 출력 | 해당 없음 | 한글 렌더링 엔진 패치 미구현 |
