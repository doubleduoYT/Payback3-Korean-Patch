# Payback 3 Korean Patch

Payback 3 v3.0.3 (Android, ARM64-v8a)용 **비공식** 한국어 현지화 패치 도구입니다.

- 개발: HGSoft / DoubDu
- 버전: v0.1.0-alpha (미배포)
- 이 저장소에는 게임 APK, 네이티브 바이너리, 원작 에셋이 포함되지 않습니다. 사용자가 보유한 APK에 패치를 적용합니다.
- 인증·결제·광고·라이선스 검사·안티치트·멀티플레이 보안은 수정하지 않습니다.

> ⚠️ **현재 상태**: 번역 원문 추출, 번역 데이터 관리, 패치·재서명 파이프라인은 동작이 확인되었습니다.
> 하지만 **게임 엔진이 1바이트(CP1252) 비트맵 폰트만 지원해서 한글은 아직 화면에 표시되지 않습니다.**
> 한글 출력에는 네이티브 렌더링 패치가 필요합니다 — [docs/ENGINE_ANALYSIS.md](docs/ENGINE_ANALYSIS.md) §4.1,
> [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md).

## 구성

```
tools/pb3kpatch/      패치 도구 (Python CLI)
translations/         ko-KR.json(번역 원본), ko-KR.csv(스프레드시트용), PROGRESS.md, untranslated.csv, glossary.json
docs/                 리소스 포맷, 엔진 분석, 테스트 결과, 알려진 문제, 햅틱 검토
tests/                단위 테스트 (합성 APK 사용)
scripts/              CI 보조 스크립트
fonts/                한글 폰트 (예정, OFL 라이선스 포함 예정)
```

## 설치 설명서

### 1. 준비

- Python 3.10 이상
- 패치할 APK: Payback 3 **v3.0.3** (`net.apex_designs.pb3`)

| 환경 | 설치 |
|---|---|
| Linux | `pip install cryptography` |
| Windows | [python.org](https://www.python.org/)에서 Python 설치 후 `py -m pip install cryptography` |
| Termux | `pkg install python python-cryptography` |

저장소를 받은 뒤 저장소 폴더에서 실행합니다 (`pip install -e .` 하면 `pb3kpatch` 명령으로도 실행 가능).

```bash
# Linux / Termux
export PYTHONPATH=tools
# Windows (PowerShell)
$env:PYTHONPATH="tools"
```

### 2. APK 확인

```bash
python -m pb3kpatch info Payback3.apk
```

버전, SHA-256, 언어별 문구 수를 출력합니다. Phrases 파일이 검증된 v3.0.3과 다르면 경고합니다.

### 3. 번역 파일 (번역자용)

번역 파일은 이미 `translations/ko-KR.json` / `translations/ko-KR.csv`에 있습니다 (1,889 문구, 그중 67개는 크레딧/기호라 `skip`).
다른 APK에서 원문을 다시 뽑으려면:

```bash
python -m pb3kpatch extract-text Payback3.apk -o translations/ko-KR.json --csv translations/ko-KR.csv
```

기존 번역(target)은 보존되고, 원문이 바뀐 문구는 `untranslated`로 되돌아갑니다.

**CSV로 번역하기** (엑셀/구글 시트):
`target` 열에 번역을 쓰고 UTF-8 CSV로 저장 → 아래 명령으로 JSON에 반영합니다. `target`을 채우면 `status`는 자동으로 `translated`가 됩니다.

```bash
python -m pb3kpatch import-csv translations/ko-KR.json translations/ko-KR.csv
python -m pb3kpatch lint translations/ko-KR.json        # 플레이스홀더/제어코드 검사
python -m pb3kpatch progress translations/ko-KR.json    # 진행률·미번역 목록 갱신
```

번역 규칙:
- `%d`, `%s`, `%.2f`, `%%` 같은 포맷 문자열은 그대로 둡니다 (순서 변경 불가).
- `{01}`~`{15}`는 엔진 제어 코드입니다. `{05}`…`{01}`처럼 색을 켜고 끄는 쌍과 아이콘 코드를 지우지 마세요.
- 줄바꿈은 원문 위치를 참고해 버튼 폭에 맞게 넣습니다.
- `source_us`는 미국식 영어 원문(참고용)입니다.

### 4. 패치 APK 만들기

```bash
python -m pb3kpatch patch Payback3.apk -t translations/ko-KR.json -o Payback3-ko.apk --report report.json
```

수행 단계: 버전·해시 검사 → 번역 검사 → Phrases 재생성 → 재패킹 → zipalign → v1+v2 서명 → 서명/정렬 검증.
서명 키는 처음 실행할 때 `~/.pb3kpatch/test-key/`에 자동으로 만들어집니다(개인 테스트용, 공유 금지).
본인 키를 쓰려면 `--key key.pem --cert cert.pem` 또는 `--p12 key.p12 --p12-pass 비밀번호`.

기기에서 텍스트 교체 경로만 먼저 확인하려면 의사 현지화 빌드를 사용합니다 (모든 문구가 `[Play]`처럼 표시됨):

```bash
python -m pb3kpatch patch Payback3.apk --pseudo -o Payback3-pseudo.apk
```

### 5. 기기에 설치

1. 서명이 다르므로 **기존 Payback 3를 먼저 삭제**해야 합니다. 로컬 저장 데이터가 지워질 수 있으니 클라우드 저장으로 백업하세요.
2. APK를 기기로 복사해 설치하거나 `adb install Payback3-ko.apk`.
3. 기기 언어가 한국어(또는 지원 언어가 아닌 언어)이면 패치된 영어 슬롯이 사용됩니다.

## 개발

```bash
pip install cryptography pytest
python -m pytest -q
python scripts/selftest_apk.py build/selftest   # 재현성 검사
```

## 라이선스

도구와 문서: MIT ([LICENSE](LICENSE)). Payback 3와 게임 데이터의 권리는 Apex Designs Games LLP에 있습니다.
