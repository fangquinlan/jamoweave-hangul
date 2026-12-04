# JamoWeave Hangul

[简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md) · **한국어**

**JamoWeave Hangul은 옛한글과 현대 한글을 함께 조판할 수 있는 오픈 소스 가변 글꼴입니다.** 낱자로 풀어 입력한 옛한글을 한 음절로 모아 쓰고, 한 점과 두 점 방점을 음절 왼쪽에 놓습니다. 옛 문헌의 표기를 그대로 유지하면서 글자의 굵기와 너비, 높이를 조절할 수 있습니다.

![굵기·너비·높이를 세 축으로 삼은 정육면체 안에서 점이 곡선을 그린다. 점이 움직이면 달과 별, 자모가 촘촘히 모인 한양 옛한글 두 음절의 글자꼴이 함께 바뀐다.](docs/images/old-hangul-axes.gif)

점의 세 좌표는 굵기(`wght`), 너비(`wdth`), 높이(`HGHT`)를 나타냅니다. 매 프레임마다 네 음절에 같은 값이 적용됩니다. 오른쪽 아래 `U+F267`의 받침에는 자음 셋이 들어 있습니다. 점이 움직일 때 받침의 획 굵기와 가로세로 비율이 어떻게 달라지는지 살펴보세요.

아랫줄은 한양 사용자 영역(PUA)의 옛 코드를 직접 사용합니다. `U+E9F8`을 낱자로 풀면 **초성 2자, 중성 3자, 종성 2자**입니다. `U+F267`은 **3자·2자·3자**로, 대응표에서 가장 길게 풀리는 음절입니다. 두 음절 모두 표준 유니코드 자모열로도 적을 수 있습니다. [KTUG 한양 자모 분해표](data/hypua2jamodecomposed.txt)

## 내려받기

| 글꼴 가족 | 가변 축 | v1.0.1 내려받기 |
| --- | --- | --- |
| JamoWeave Hangul | 굵기 `wght` 100–900, 너비 `wdth` 75–125, 높이 `HGHT` 80–120 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangul-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangul-VF.woff2) |
| JamoWeave Hangul Weight | 굵기 `wght` 100–900 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangulWeight-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangulWeight-VF.woff2) |

컴퓨터에 설치할 때는 TTF를, 웹에 올릴 때는 WOFF2를 사용하세요. 굵기만 조절한다면 같은 옛한글 조판 기능을 담은 **3.88 MiB WOFF2**를 사용할 수 있습니다. 두 글꼴의 기본 굵기는 400이며, 굵기 축만 있는 글꼴은 너비와 높이가 100으로 고정됩니다. [전체 릴리스 및 체크섬](https://github.com/fangquinlan/jamoweave-hangul/releases)

![훈민정음에 나오는 달과 별. 달의 옛 표기에는 아래아가 있고 음절 왼쪽에 방점 한 점이 있다. 별 왼쪽에는 방점 두 점이 있다.](docs/images/moon-and-star.png)

*『훈민정음』 「용자례」에는 달을 `ᄃᆞᆯ〮`, 별을 `별〯`로 적었습니다. 글꼴 보기에서는 방점의 위치를 알아보기 쉽도록 방점에만 다른 색을 입혔습니다. [원문 보기](https://zh.wikisource.org/wiki/訓民正音#用字例)*

## 지원 문자

| 구분 | 지원 범위 |
| --- | --- |
| 현대 한글 | 완성형 음절 11,172자 전체 |
| 옛한글 | 조합용 초성·중성·종성 자모, 한글 자모 확장 A·B, 채움 문자, 방점 `U+302E 〮`와 `U+302F 〯` |
| 호환 문자 | 한글 호환 자모, 반각 자모 52자, `㉠`을 비롯해 `U+3200–321E`와 `U+3260–327F`에 속하는 괄호 문자·원 문자·표준 기호 등 63자 |
| 한양 사용자 영역(PUA) | 대응표에 실린 옛한글 음절 5,299개와, 원본 글꼴에 들어 있고 KTUG 대응표에서도 확인된 사용자 영역 자모 24자 |
| 조판 보조 문자 | 공백, 줄 바꿈 없는 공백, 풀어 쓴 자모와 방점을 조판할 때 쓰는 점선 원 `U+25CC ◌` |

두 글꼴에는 각각 **17,066개 코드 포인트**가 들어 있으며, 유니코드 18에서 `Script=Hangul`로 분류하는 **11,739자 전체**를 지원합니다. 두 음절이 들어간 기호 `㈝ ㈞ ㉼ ㉽`은 이 글꼴의 괄호·원과 한글 음절로 구성했습니다. 라틴 문자, 숫자, 한자, 가나와 일반 문장 부호는 글꼴 목록에서 해당 문자를 지원하는 다음 글꼴로 표시됩니다. [유니코드 18 문자 속성표](https://www.unicode.org/Public/18.0.0/ucd/Scripts.txt)

KTUG 대응표에는 초성 129가지, 중성 118가지, 종성 181가지의 자모 분해 방식이 실려 있습니다. 예를 들어 `고ᅡ`를 입력하면 `과`, `갈ᆨ`을 입력하면 `갉`으로 조합됩니다. 모두 풀어 쓴 `ᄀ고ᅡᆯᆨ〯`과 완성형으로 쓴 `꽑〯`도 글자 모양과 방점 위치가 같습니다. 한양 PUA에는 같은 유니코드 자모열에 서로 다른 글자꼴을 지정하는 코드도 있습니다. 원래 PUA 코드를 사용하면 문헌의 글자꼴 구분을 살릴 수 있습니다.

## 웹에서 사용하기

내려받은 WOFF2 파일을 스타일시트와 같은 디렉터리에 둡니다. 높이 축은 이 글꼴에서 정의한 축으로, 태그 `HGHT`를 대문자로 입력합니다.

```css
@font-face {
  font-family: "JamoWeave Hangul";
  src: url("./JamoWeaveHangul-VF.woff2") format("woff2");
  font-weight: 100 900;
  font-stretch: 75% 125%;
}

:lang(ko) {
  font-family: "JamoWeave Hangul", sans-serif;
}

.condensed-korean {
  font-weight: 650;
  font-stretch: 85%;
  font-variation-settings: "HGHT" 105;
}
```

## 소스에서 빌드하기

Python 3.11 이상을 설치한 뒤 저장소 루트에서 다음 명령을 실행하세요. 전체 빌드에서는 각 글리프의 마스터를 서로 보간할 수 있도록 계산합니다. 병렬 프로세스 수는 `JAMOWEAVE_WORKERS`로 조절하며 기본 상한은 8입니다. 멀티스레드 BLAS를 쓸 때는 `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `OMP_NUM_THREADS`를 각각 `1`로 설정할 수 있습니다.

```sh
python -m pip install -r requirements.txt
python tools/build_designspace.py
python tools/package_fonts.py
python tools/verify_release.py
```

`dist/`에는 TTF 두 개, WOFF2 두 개와 SHA-256 체크섬이 생성됩니다. 검증 결과는 `build/verification.json`에 기록됩니다. 브라우저에서 확인하려면 저장소 루트에서 `python -m http.server --bind 127.0.0.1 8000`을 실행한 뒤 `http://127.0.0.1:8000/tests/browser.html`을 열고 **Run checks**를 누르세요.

[윤곽선 생성 알고리즘과 간격 계산식](ALGORITHM.md) · [v1.0.1 검증 결과와 파일 크기](VERIFICATION.md) · [원본 글꼴과 디자인 출처](sources/README.md) · [한양 코드 대응표](data/README.md)

## 라이선스와 제작 정보

글꼴과 윤곽선에는 **SIL Open Font License 1.1**이 적용됩니다. 글자꼴은 FONTRIX가 디자인한 NAVER / NHN의 나눔바른고딕 옛한글(NanumBarunGothic YetHangul)을 바탕으로 합니다. 별도로 작성한 빌드·검증 스크립트에는 **MIT 라이선스**가 적용되며 KTUG 대응표는 퍼블릭 도메인입니다.

[글꼴 라이선스](OFL.txt) · [코드 라이선스](LICENSE-MIT.txt)
