# 햅틱(진동) 피드백 추가 가능성 검토

결론: **가능합니다.** 다만 "언제" 진동시킬지(사격, 피격, 충돌 등)를 알아내려면 게임 이벤트에 접근해야 해서,
방식에 따라 난이도가 크게 다릅니다.

## 확인된 사실

- `AndroidManifest.xml`에 `android.permission.VIBRATE`가 **이미 선언**되어 있습니다. 권한 추가가 필요 없습니다.
- 대상 기기(Galaxy A07, Android 16)는 `VibrationEffect` / `HapticFeedbackConstants` API를 모두 지원합니다.
- `libpayback3.so`에 `vibrator` 문자열이 있으나 게임 로직에서 실제로 쓰는지는 확인되지 않았습니다.

## 방법

| 방식 | 할 수 있는 것 | 작업 | 위험 |
|---|---|---|---|
| 1. Java(smali) 패치 | 화면 터치, 버튼 누름에 짧은 진동 | `PaybackActivity`에 `dispatchTouchEvent` 재정의 추가 → `performHapticFeedback` 호출 | 낮음~중간. NP Manager 보호(`libstub.so`)가 DEX 변경을 검사하면 실행 실패 가능 — 실기기 확인 필요 |
| 2. 네이티브 후킹 | 사격·피격·폭발·차량 충돌 등 게임 이벤트별 진동 | 해당 엔진 함수 식별 후 후킹 라이브러리에서 JNI로 Vibrator 호출 | 중간. 한국어 렌더링용 후킹 라이브러리(ENGINE_ANALYSIS §4.1 B안)를 만들면 같은 구조에 얹을 수 있음 |

권장 순서: 한국어 패치용 후킹 라이브러리를 먼저 만들고, 같은 라이브러리에 햅틱 모듈을 옵션으로 추가하는 방식이 가장 효율적입니다.
멀티플레이 판정이나 안티치트에 영향을 주는 함수는 후킹 대상에서 제외합니다(진동은 읽기 전용 이벤트 감지만 필요).
