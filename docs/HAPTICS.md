# 햅틱(진동) 피드백

상태: **구현(정적 검증) / 실기기 미검증.** `libpb3ko.so`의 선택 모듈입니다. 설정 방법은 docs/DEVICE_TESTING.md §4를 보세요.

## 구성
| 종류 | 감지 방법 | 기본값 |
|---|---|---|
| 터치 | GameActivity의 JNI 진입점 `onTouchEventNative`(libpayback3 `JNINativeMethod` 표, ELF `0x5c6f68`) 함수 포인터를 감싸 `ACTION_DOWN`/`ACTION_POINTER_DOWN`에서 진동 | 켜짐, 12 ms |
| 사격·피격·차량 충돌 | 효과음 재생 함수 `PlaySound`(`0x1c9028`, 2D), `_AddSound`(`0x1c9ec0`, 3D)를 후킹해 **효과음 번호 → 종류** 매핑 | 켜짐, 매핑은 비어 있음 |
| 세기 | `VibrationEffect.createOneShot(ms, amplitude)`; 진폭 제어가 없는 기기는 길이로 세기 표현 | 50 % |

- 진동 호출은 별도 스레드(JavaVM에 데몬으로 attach)에서 하므로 게임·오디오·입력 스레드를 막지 않습니다. 최소 간격(기본 40 ms)으로 과도한 진동을 막습니다.
- 진동 권한(`android.permission.VIBRATE`)은 원래 매니페스트에 있습니다. 게임 자체에는 진동 코드가 없습니다.
- 켜기/끄기와 세기: 빌드 옵션(`--haptics on|off`, `--touch-haptics`, `--event-haptics`, `--haptic-strength 0-100`, `--haptics-config JSON`)
  또는 기기의 `pb3ko.ini`. 게임 내 설정 메뉴에 항목을 추가하는 것은 메뉴 코드 분석이 더 필요해 이번 범위에서 제외했습니다.

## 한계 (정직하게)
- 효과음 데이터(SoundData.dat)가 이 APK에 없어 **효과음 번호의 의미를 정적으로 알 수 없습니다.** 그래서 사격/피격/충돌 매핑의 기본값이 비어 있으며,
  `log_sounds=1`로 기기에서 번호를 찾아야 이벤트 진동이 동작합니다(DEVICE_TESTING §4).
- 3D 효과음은 다른 캐릭터의 총소리도 포함하므로 `min_vol3d`로 작은(먼) 소리를 거릅니다. 플레이어 본인 사격만 고르려면 무기 발사 함수 분석이 더 필요합니다.
- 멀티플레이 판정·안티치트와 관련된 함수는 후킹하지 않습니다(읽기 전용 감지).
