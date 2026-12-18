# SHA-256 체크섬

| 파일 | 크기 (B) | SHA-256 |
|---|---:|---|
| 입력: Payback-3-v3.0.3-mod-apkvision.apk | 258,701,143 | `08fbb6faca2d6a76e1dab21bbf99500e794ebcad0d56fe0c222769683cec4405` |
| 입력 내 Phrases_main.dat | 19,378 | `e72e9219eede88664978da350a076e1e551aebdfbbcccea873dd1f7036bb743a` |
| 입력 내 Phrases_data.dat | 114,191 | `5bc8d4053d0483922e935927404044f193e7896ed42033fa1df0dda41fddc339` |
| 테스트 APK: Payback3-KoPatch-v0.1.0-alpha-pseudo-test.apk ¹ | 258,700,307 | `100a155fbbe8e28424c6d4955fd59586144c89f1ede2b2109a4698fab8b5797e` |

¹ 개발 환경의 로컬 테스트 키(인증서 SHA-256 `4b581108…8a50`)로 서명. 다른 키로 빌드하면 해시가 달라집니다.
같은 입력·같은 키·같은 번역 파일이면 항상 같은 해시가 나옵니다(재현성 검사 통과).
