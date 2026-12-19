# 실기기 테스트 방법 (Galaxy A07 / Android 16 기준)

이 저장소의 빌드 과정은 **기기에서 실행해 본 적이 없습니다.** 아래 순서로 확인하고 결과(로그)를 알려 주세요.

## 1. 준비
- PC에 Android Platform-Tools(`adb`) 설치, 휴대폰에서 개발자 옵션 → USB 디버깅 켜기.
- 연결 확인: `adb devices`
- 테스트 APK와 SHA-256(Draft Release 본문 또는 `SHA256SUMS.txt`) 확인:
  - Windows PowerShell: `Get-FileHash .\Payback3-KoPatch-*.apk -Algorithm SHA256`
  - Linux/macOS/Termux: `sha256sum Payback3-KoPatch-*.apk`

## 2. 설치
서명이 기존 설치본과 다르므로 **먼저 삭제**해야 합니다(로컬 저장 데이터가 지워질 수 있으니 필요하면 백업).

```sh
adb uninstall net.apex_designs.pb3
adb install -r Payback3-KoPatch-<버전>.apk
```

### "앱이 설치되지 않음"이 뜰 때
휴대폰 설치 화면은 원인을 알려 주지 않습니다. 가장 흔한 원인은 **같은 패키지(`net.apex_designs.pb3`)가 다른 서명으로 이미 설치된 경우**입니다
(Play 스토어판, APKVision판, 이전 테스트 빌드 — CI 빌드는 키가 매번 달라 이전 테스트판과도 충돌).
1. 설정 → 애플리케이션 → Payback 3 → **삭제**(보관 앱이 있으면 그것도 삭제), 그 뒤 다시 설치.
   `adb shell pm list packages | grep pb3`로 남아 있는지 확인할 수 있습니다(다른 사용자/보안 폴더 포함 시 `adb uninstall --user all …` 또는 해당 공간에서도 삭제).
2. 내려받은 파일의 SHA-256이 릴리스 값과 같은지 확인(받다가 잘린 파일도 같은 메시지가 뜹니다).
3. 갤럭시 **자동 차단(Auto Blocker)**, Play 프로텍트가 켜져 있으면 끄거나 "무시하고 설치"를 선택.
4. 그래도 안 되면 PC에서 `adb install -r Payback3-KoPatch-<버전>.apk`를 실행해 `INSTALL_FAILED_…` 코드를 알려 주세요.
   - `INSTALL_FAILED_UPDATE_INCOMPATIBLE` → 1번(기존 앱 삭제)
   - `INSTALL_PARSE_FAILED_NO_CERTIFICATES` / `…INCONSISTENT_CERTIFICATES` → 파일 손상 또는 서명 문제(SHA-256 확인 후 알려 주세요)
   - `INSTALL_FAILED_NO_MATCHING_ABIS` → ARM64 기기가 아님

## 3. 로그 수집
게임을 켜기 **전에** 로그를 비우고, 실행 후 메인 메뉴 → 옵션(설정) 화면까지 이동한 뒤 저장합니다.

```sh
adb logcat -c
adb shell monkey -p net.apex_designs.pb3 -c android.intent.category.LAUNCHER 1   # 또는 아이콘으로 실행
# 메뉴를 열어 본 뒤:
adb logcat -d -v time -s pb3ko:* > pb3ko.log
adb logcat -d -v time *:W > warn.log
adb logcat -d -b crash > crash.log
adb shell pidof net.apex_designs.pb3        # 실행 중이면 PID가 나옴
```

정상이라면 `pb3ko.log`에 다음과 비슷한 줄이 있습니다.
```
I pb3ko: text layer on: 2437 glyphs, atlas 2048x3584
I pb3ko: pb3ko 0.2.0a3 ready (text=1 haptics=1 touch=1 events=1 strength=50)
I pb3ko: haptics ready (amplitude control: 1)
```

### 실패 유형별 확인
| 증상 | 볼 곳 |
|---|---|
| 바로 종료 | `crash.log`, `warn.log`에서 `dlopen failed`, `cannot locate symbol`, `libpb3ko` |
| `cannot locate symbol "slCreateEngine"` 등 | DT_NEEDED 교체 방식 문제 → 로그 전달 부탁 (다른 주입 방식으로 바꿈) |
| `unexpected code at …` | 게임 버전이 3.0.3 arm64와 다름 — 후킹 안 함(게임은 영어로 정상 실행되어야 함) |
| 한글 자리가 `?` | `pb3ko.log`의 `without glyph` 경고 |
| 한글이 깨진 기호(Ã, ê 등) | 텍스트 레이어가 꺼짐 → `pb3ko.log` 전체 |

테스트 문자열(`--test-strings`) 빌드에서는 메인/옵션 화면의 "Play, Options, Controls, Graphics, Multiplayer, Settings"
자리에 "플레이 테스트", "옵션 테스트" 등이 보여야 합니다. 화면 사진과 함께 정렬(가운데/오른쪽), 줄바꿈, 크기가 어색한 곳을 알려 주세요.

## 4. 햅틱 설정 (pb3ko.ini)
기본값은 빌드할 때 정해지고(`--haptics`, `--touch-haptics`, `--event-haptics`, `--haptic-strength`),
아래 파일이 있으면 게임 시작 시 덮어씁니다(설정 변경 후 게임 재시작).

```ini
# /storage/emulated/0/Android/data/net.apex_designs.pb3/files/pb3ko.ini
haptics=1        # 전체 on/off
touch=1          # 0=끔, 1=메뉴·UI 버튼만(기본, 조작 버튼 제외), 2=모든 터치
events=1         # 게임 이벤트(사격/피격/충돌) 진동
strength=60      # 0~100
touch_ms=12
shoot_ms=25
hit_ms=45
crash_ms=70
min_interval_ms=40
min_vol3d=30     # 이 값(%)보다 작은 3D 효과음은 무시
log_sounds=0     # 1이면 효과음 번호를 logcat에 기록
shoot=           # 사격 효과음 번호 목록 (예: shoot=12,13)
hit=
crash=
text=1           # 0이면 한글 레이어 끔(문제 분리용)
```

PC에서 넣기:
```sh
adb shell mkdir -p /storage/emulated/0/Android/data/net.apex_designs.pb3/files
adb push pb3ko.ini /storage/emulated/0/Android/data/net.apex_designs.pb3/files/pb3ko.ini
```

### 게임 이벤트 햅틱용 효과음 번호 찾기
엔진에는 진동 기능이 없고, 사격·피격·충돌을 직접 알리는 함수도 아직 특정하지 못했습니다. 그래서 효과음 재생 함수
(`PlaySound`, `_AddSound`)를 후킹해 **효과음 번호 → 진동 종류**로 연결합니다. 번호표가 APK에 없으므로(효과음 데이터는 별도 에셋) 기기에서 찾습니다.

1. `log_sounds=1`로 ini를 넣고 게임 실행.
2. `adb logcat -c` 후 총을 몇 번 쏘고 `adb logcat -d -s pb3ko:* > shoot.log` 처럼 상황별로 저장(맞기, 차량 충돌도 각각).
3. 로그의 `sound3d sample=N`/`sound2d sample=N` 중 그 동작 때만 나온 번호를 `shoot=`, `hit=`, `crash=`에 적고 `log_sounds=0`.
4. 로그 파일을 보내 주시면 기본값으로 넣어 드리겠습니다.

## 5. 멀티플레이 로그인 (참고)
Play 게임즈 로그인 실패 여부를 확인하려면:
```sh
adb logcat -d -v time | grep -iE "Play Games|SignIn|GamesSignIn|DEVELOPER_ERROR|status 10|PaybackActivity"
```
`status 10 (DEVELOPER_ERROR)` 또는 `SIGN_IN_REQUIRED`가 보이면 서명 불일치가 원인입니다(KNOWN_ISSUES 참고 — 패치로 해결할 수 없음).
