# Payback 3 v3.0.3 리소스 포맷 분석

분석 대상: `Payback-3-v3.0.3-mod-apkvision.apk`
(SHA-256 `08fbb6faca2d6a76e1dab21bbf99500e794ebcad0d56fe0c222769683cec4405`, 258,701,143 bytes)

모든 내용은 위 APK에서 실제로 추출한 파일을 기준으로 정적으로 확인했습니다. 네이티브 코드는 실행하지 않았습니다.
"확인됨"은 데이터/디컴파일 결과로 직접 검증한 항목, "추정"은 아직 검증하지 않은 항목입니다.

## 1. 번역 문자열: `assets/Data/Additional/Phrases_main.dat` + `Phrases_data.dat` (확인됨)

| 파일 | APK 내 크기 | 압축 해제 후 | SHA-256 (APK 내 파일) |
|---|---:|---:|---|
| Phrases_main.dat | 19,378 | 97,600 | `e72e9219eede88664978da350a076e1e551aebdfbbcccea873dd1f7036bb743a` |
| Phrases_data.dat | 114,191 | 342,365 | `5bc8d4053d0483922e935927404044f193e7896ed42033fa1df0dda41fddc339` |

두 파일은 APK 안에 **무압축(stored)** 으로 들어 있으며, 파일 자체가 LZMA로 압축되어 있습니다.

### 1.1 컨테이너: LZMA-alone (`.lzma`)

```
offset size  내용
0      1     properties = 0x5D  (lc=3, lp=0, pb=2)
1      4     dictionary size = 0x01000000 (16 MiB, LE)
5      8     uncompressed size (uint64 LE)
13     ...   LZMA1 스트림
```

엔진에 LZMA SDK 디코더(`LzmaDec_DecodeReal_3` 심볼)가 들어 있습니다. 체크섬 필드는 없습니다.
패치 도구는 같은 속성으로 재압축하고 크기 필드에 실제 크기를 기록합니다(liblzma가 붙이는 end marker는 LZMA SDK가 허용).

### 1.2 `Phrases_main` (압축 해제 후)

`uint32 LE` 오프셋 배열, `8 슬롯 × 3050 문구 = 24,400` 개, 슬롯 순서대로(slot-major) 배치.

```
offset(slot, id) = u32[slot * 3050 + id]
0xFFFFFFFF = 해당 언어에 문구 없음 → 영어(slot 1)로 대체 (데이터상 en-US 슬롯이 57개만 있는 것으로 확인)
```

| slot | 언어 | 문구 수 |
|---:|---|---:|
| 0 | 독일어 | 1,857 |
| 1 | 영어 (영국식, 기본/대체 언어) | 1,889 |
| 2 | 스페인어 | 1,857 |
| 3 | 프랑스어 | 1,857 |
| 4 | 이탈리아어 | 1,857 |
| 5 | 포르투갈어 | 1,857 |
| 6 | 인도네시아어 | 1,857 |
| 7 | 미국식 영어 덮어쓰기 (Colour→Color 등) | 57 |

3050개 ID 중 1,161개는 모든 슬롯이 비어 있습니다(미사용 ID).

### 1.3 `Phrases_data` (압축 해제 후)

NUL 종료 문자열 풀. 문자열 길이 필드는 없습니다. 오프셋이 다른 문자열의 **중간**을 가리킬 수 있습니다
(접미사 공유, 174개 확인). 따라서 단순 문자열 치환은 다른 문구를 함께 깨뜨립니다 — 패치 도구는 테이블 전체를 다시 생성합니다.

### 1.4 문자 인코딩

* **단일 바이트, Windows-1252**. 0x8C(Œ), 0x92(’), 0x9C(œ) 사용 확인.
  `libpayback3.so`의 Java 전달 코드(`FUN_00215218`)가 0x80–0x9F를 표(`DAT_0016bafc`)로 유니코드 변환한 뒤
  UTF-8로 인코딩하는 것을 확인 → CP1252가 맞습니다.
* 제어 바이트
  * `0x0A` 줄바꿈
  * `0x01` 색상 초기화, `0x02`–`0x06` 색상(빨강/파랑/흰색/노랑/초록 — 문맥상 추정)
  * `0x07`–`0x15` 인라인 아이콘(코인, 보스, 경찰, 기지, 별, 상점 등 — 문맥상 추정)
* 포맷 문자열: `%d`, `%s`, `%02d`, `%.2f`, `%.1f`, `%%`

**결론: 현재 엔진의 문자열 경로는 1바이트 = 1글자이므로 한글(UTF-8 3바이트)을 그대로 넣으면 출력할 수 없습니다.**
번역 파일에서는 제어 바이트를 `{01}`…`{15}` 토큰으로 표기합니다.

### 1.5 언어 선택 (확인됨)

`FUN_00215218`(libpayback3.so)이 Java `PaybackActivity.ANDROID_getLanguage()`
(`Locale.getDefault().getLanguage()`)의 앞 2글자를 5개 코드와 비교해 언어 인덱스를 정합니다.
목록에 없는 언어(한국어 `ko` 포함)는 영어를 사용합니다.
→ **영어 슬롯(slot 1)을 한국어로 교체하면 한국어 로캘 기기에서 별도 코드 수정 없이 해당 슬롯이 선택됩니다.**
(미국 영어 로캘 기기를 위해 slot 7 덮어쓰기도 함께 제거합니다.)

## 2. UI 아틀라스: `FE.amct` + `FE.dat` (부분 확인)

* `FE.dat` (6,391 bytes, 비압축): 9바이트 레코드 `u16 x, u16 y, u16 w, u16 h, i8 y-offset`.
  레코드 후반부에 10×22 등 글리프 크기의 사각형이 있어 폰트 글리프도 이 아틀라스에 있는 것으로 보입니다. (추정)
* `FE.amct`: 자체 텍스처 컨테이너 `AMCT`.

```
0   4  magic "TCMA"
4   4  0
8   4  payload size (= file size - 20)
12  1  픽셀 포맷 (3 = RGBA4444 R4G4B4A4_UNORM_PACK16: FE / 5 = 다른 텍스처, 블록 압축 계열)
13  1  ?
14  1  ?
15  1  밉 개수 (FE: 1)
16  2  width  (FE: 2048)
18  2  height (FE: 2048)
20 ...  LZMA-alone 스트림 (13바이트 헤더 + 데이터). FE: props 0x3B(lc=5, lp=1, pb=1), 해제 후 2048×2048×2 = 8,388,608바이트
```

**FE.amct는 RGBA4444 무압축 픽셀을 LZMA로 감싼 것**으로 확인했습니다(이전의 "ASTC" 추정은 오류). 16비트 리틀엔디언 워드에서 R이 상위 니블,
A가 하위 니블이며 글리프는 흰색(RGB=F) + 알파입니다. liblzma는 lc+lp>4인 props 0x3B를 거부하므로 `tools/pb3kpatch/lzmadec.py`(순수 파이썬 LZMA 디코더)로 풉니다.
읽기/쓰기는 `tools/pb3kpatch/formats/amct.py`. format 5 텍스처는 분석하지 않았습니다.

## 3. 기타 에셋 (확인됨)

| 경로 | 내용 |
|---|---|
| `assets/data0` (79.9 MB) | ZIP. Play Asset Delivery `hqtextures` 팩을 APKVision이 APK 안으로 옮긴 것. 텍스트 없음 |
| `assets/Data/Additional/*.dat` | 대부분 LZMA-alone 압축된 지오메트리/애니메이션/사운드 데이터 |
| `assets/Data/Music/*.ama`, `Ambient/*.ama` | 오디오 (`_Playlist.txt`에 곡 목록) |
| `assets/Data/Speech.pack` | 음성 (28.5 MB). 자막 텍스트는 Phrases에 포함 |
| `assets/Shaders_SPIRV/*.pack` | Vulkan SPIR-V 셰이더 |
| `resources.arsc`, `res/` | Android 리소스(광고/SDK UI). 게임 UI 문자열 없음 |
