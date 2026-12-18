# Payback 3 v3.0.3 (Android ARM64) 게임 엔진 분석 보고서

- 분석일: 2026-12-18
- 입력: `Payback-3-v3.0.3-mod-apkvision.apk` (SHA-256 `08fbb6fa…4405`, Release `v0.0.0-input`)
- 방법: 정적 분석만 수행 (Python, readelf/strings, JADX 1.5.1, Ghidra 11.4.2 headless 디컴파일).
  **어떤 네이티브 코드도 실행하지 않았습니다.**
- 함수 이름(`FUN_xxxxxxxx`)은 stripped 바이너리에서 Ghidra가 붙인 주소 기반 이름입니다.

## 1. 패키지 / 매니페스트 (확인됨)

| 항목 | 값 |
|---|---|
| package | `net.apex_designs.pb3` |
| versionName / versionCode | 3.0.3 / 20 |
| minSdk / targetSdk | 28 / 36 |
| ABI | arm64-v8a 만 포함 |
| extractNativeLibs | true |
| 메인 액티비티 | `net.apex_designs.pb3.PaybackActivity` (Android Game SDK `GameActivity` 상속) |
| 권한(발췌) | `VIBRATE`, `INTERNET`, `BILLING`, `CHECK_LICENSE`, `WAKE_LOCK`, `AD_ID` … |
| 라이선스 검사 | `com.pairip.licensecheck.LicenseActivity` 선언됨 (패치는 건드리지 않음) |

## 2. 엔진 구조 (확인됨)

- **자체 C++ 엔진** (Apex Designs). Unity/Unreal 아님. 메인 바이너리 `lib/arm64-v8a/libpayback3.so` (6.1 MB, stripped).
- 렌더링: **Vulkan** (`libvulkan.so` NEEDED, `assets/Shaders_SPIRV/*.pack`). OpenGL ES 없음.
- 오디오: OpenSL ES. 멀티플레이: Photon (`ExitGames::LoadBalancing` 심볼).
- 입력/텍스트 입력: Android Game SDK `GameActivity` + `GameTextInput`.
- 압축: LZMA SDK (`LzmaDec_*`) — 대부분의 `.dat` 에셋이 LZMA-alone.
- 텍스처: 자체 `AMCT` 컨테이너(LZMA). UI 아틀라스 FE는 RGBA4444, 그 외 format 5(블록 압축 계열, `NumASTCBlockSizes`). 로더는 `FUN_0027ac24` 계열.

### 2.1 JNI 인터페이스 (확인됨)

`PaybackActivity`의 `native` 메서드: `GAME_AdsMode`, `GAME_CloudSaveComplete`, `GAME_GetMergedData`,
`GAME_MergeData`, `GAME_SetHQPack`, `GAME_SetPhotonAuth`, `GAME_SetRefreshRate`, `GAME_SetRotation`,
`GAME_SetStableInsets`, `GAME_Vsync` 등 24개 (전체 목록은 `readelf --dyn-syms`의 `Java_net_apex_1designs_pb3_*`).
네이티브 → Java 호출은 `ANDROID_*` 메서드 (`ANDROID_getLanguage`, `ANDROID_ResetPhrases` 등).

## 3. 현지화 시스템 (확인됨)

| 함수 | 역할 |
|---|---|
| `FUN_00366768` | `Phrases_data.dat`/`Phrases_main.dat` 로드. LZMA 해제 후 main은 **고정 0x17D40 바이트 memcpy** |
| `FUN_003fc988` | 문구 조회: `id - 0x547`, 3050개 범위, `slot * 0x2FA8` 오프셋, 없으면 slot 1(영어)로 대체 |
| `FUN_00215218` | `ANDROID_getLanguage()` 앞 2글자로 언어 인덱스 결정, 일부 문구를 CP1252→UTF-8로 변환해 Java(`mPhrases`)로 전달 |

- 지원 언어: 독/영/스/프/이/포/인니 + 미국 영어 덮어쓰기. **한국어 없음.** 한국어 로캘은 영어 슬롯 사용.
- 문자열은 **CP1252 1바이트**. 엔진 텍스트 경로에 UTF-8/UTF-16 디코딩 없음.
  (Photon 채팅용 `UTF8String` 클래스는 있으나 게임 UI 렌더러와 별개)
- 상세 포맷: [RESOURCE_FORMAT.md](RESOURCE_FORMAT.md)

## 4. 폰트 렌더링 (확인됨 / 일부 추정)

`FUN_00346694`가 `Data/Additional/FE.amct`(텍스처)와 `FE.dat`(사각형 테이블)을 로드합니다.

- `FE.dat`는 **0x311(785)개 고정 엔트리**를 정적 배열(`DAT_03096e10`, 엔트리당 float 7개)에 읽습니다.
  - 레코드: `u16 w, u16 h` → `w == 0xFFFF`이면 `h`번 엔트리의 별칭, `w>0 && h>0`이면 이어서 `i8 y오프셋, u16 x, u16 y`.
  - **엔트리 `0x211 + 바이트값`이 그 바이트의 글리프** (확인: `0x211+'A'` = 21×21 @ (2024,988), `0x211+0xDF(ß)` = 18×27).
    256개 슬롯 중 213개 사용, 제어 바이트 슬롯은 비어 있음.
  - 이어지는 섹션: `u16 count` + 7바이트 메트릭 레코드 (`u16 index, u16, u16, i8`), 12개.
- 글리프는 2048×2048 UI 아틀라스(`FE.amct`)에 UI 스프라이트와 함께 배치된 **비트맵 폰트**입니다.
- 글자 간격 = 글리프 너비 기반(스페이스는 빈 엔트리의 w=7). 줄바꿈은 `0x0A`, 자동 줄바꿈은 `FUN_0040d414`(공백 기준, KOREAN_RENDERING §1).

> 구현된 한글 렌더링 레이어의 상세 분석·설계는 **docs/KOREAN_RENDERING.md**에 있습니다.

### 4.1 한국어 출력에 필요한 것 (결론)

1. **문자 → 글리프 매핑 확장**: 현재 256개(1바이트) 고정. 한글은 최소 2,350자(KS X 1001), 목표 11,172자.
   `0x311` 크기의 정적 배열을 쓰므로 **데이터 수정만으로는 불가능** — 네이티브 코드 수정 필요.
2. **멀티바이트 디코딩**: 텍스트 측정/그리기/줄바꿈 함수가 1바이트 단위로 동작 → UTF-8(또는 2바이트 코드) 디코딩 추가 필요.
3. **한글 글리프 텍스처**: FE 아틀라스에는 여유 공간이 부족. 별도 텍스처 필요.
   AMCT 인코더를 만들거나, 런타임에 엔진의 텍스처 생성 함수(`FUN_00264a4c`로 추정)로 RGBA 텍스처를 만드는 방식.

검토한 대안:

| 방식 | 코드 수정 | 품질 | 비고 |
|---|---|---|---|
| A. 1바이트 슬롯에 자모 조합형 배치 | 없음 | 낮음 | 빈 슬롯 43개 + 악센트 슬롯 재사용. 겹쳐 그리기(advance 0) 가능 여부 미확인, AMCT 인코더 필요 |
| B. 후킹 라이브러리 (권장) | 있음 | 높음 | 별도 `.so`에서 텍스트 함수 후킹 → UTF-8 디코딩 + 한글 아틀라스. 실기기 반복 테스트 필수 |
| C. libpayback3.so 직접 바이너리 패치 | 있음 | 높음 | 함수 크기 제약으로 사실상 B와 동일한 작업량 + 원본 바이너리 배포 문제 |

B 방식은 원본 바이너리를 저장소에 넣지 않고 패치 도구가 사용자의 APK에 후킹 라이브러리만 추가하는 구조로 만들 수 있습니다.
→ **B 방식으로 구현했습니다** (v0.2.0-alpha.1, docs/KOREAN_RENDERING.md).

## 5. APKVision이 추가한 코드 (확인됨)

| 구성요소 | 내용 |
|---|---|
| `com.android.support.{Main,Menu,Launcher,…}` + `lib/arm64-v8a/libAPKVISION.so` | 떠 있는 오버레이 **모드 메뉴**. 네이티브에 **Dobby 인라인 후킹** 라이브러리 포함 → 런타임에 게임 함수 변조 |
| `np.dcc.protect.EntryPoint` + `libstub.so` | NP Manager의 DEX→네이티브 보호. `PaybackActivity.onCreate`가 `native`로 바뀌어 `libstub.so`에서 실행 |
| `assets/data0` | Play Asset Delivery HQ 텍스처 팩(ZIP)을 APK 내부로 이동 |
| 서명 | 원작사 서명이 아닌 제3자 서명 (`META-INF/CERT.RSA`) |

- 이 코드들은 검증되지 않은 제3자 네이티브 코드이며 실행하지 않았습니다.
- 한국어 패치는 이 구성요소를 **수정하거나 우회하지 않습니다.** 다만 패치 결과물에도 그대로 남습니다.
- 권장: 원작사의 정식 APK(Play 스토어 v3.0.3)를 입력으로 사용. 패치 도구는 Phrases 파일 해시로 호환성을 판단하므로
  정식 APK도 Phrases가 동일하면 그대로 동작합니다(정식 APK 미확보로 **미검증**).
- `libstub.so`/PairIP가 APK 서명을 검사할 가능성이 있습니다. 재서명 후 실행 여부는 **실기기에서 확인 필요**.

## 6. 기타

- 진동: `VIBRATE` 권한은 이미 선언되어 있음. `libpayback3.so`에 `vibrator` 문자열이 있으나 게임 로직에서의 사용처는 미확인
  (Android Game SDK 컨트롤러 진동일 가능성). → [HAPTICS.md](HAPTICS.md)
