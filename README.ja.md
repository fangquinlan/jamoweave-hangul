# JamoWeave Hangul

[简体中文](README.md) · [English](README.en.md) · **日本語** · [한국어](README.ko.md)

**JamoWeave Hangul は、古ハングル（옛한글）と現代ハングルの両方を組めるオープンソースのバリアブルフォントです。** 個別に入力した字母を一つの音節に組み、声調を示す一点・二点の傍点をその左に配置します。古い綴りのまま、ウェイト・字幅・字高を調整できます。

![『訓民正音』に見える「月」と「星」。月の字には古い母音 ㆍ があり、音節の左に色を変えた傍点が一つ、星の字には二つある。](docs/images/moon-and-star.png)

*『訓民正音』の「用字例」では、`ᄃᆞᆯ〮` は「月」、`별〯` は「星」を表します。見本では、傍点の位置が分かるように、その部分だけ色を変えています。[原文を読む](https://zh.wikisource.org/wiki/訓民正音#用字例)*

## ダウンロード

| ファミリー | 可変軸 | v1.0.0 |
| --- | --- | --- |
| JamoWeave Hangul | ウェイト `wght` 100–900、字幅 `wdth` 75–125、字高 `HGHT` 80–120 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.0/JamoWeaveHangul-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.0/JamoWeaveHangul-VF.woff2) |
| JamoWeave Hangul Weight | ウェイト `wght` 100–900 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.0/JamoWeaveHangulWeight-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.0/JamoWeaveHangulWeight-VF.woff2) |

デスクトップには TTF、ウェブには WOFF2 をお使いください。太さだけを変えたい場合は、古ハングルの組版機能をそのまま使える軽量なウェイト軸版（**WOFF2 で 3.89 MiB**）が適しています。両版とも標準ウェイトは 400 で、ウェイト軸版の字幅と字高は 100 に固定されています。[リリース一覧とチェックサム](https://github.com/fangquinlan/jamoweave-hangul/releases)

## 「月」と「星」で見る三つの軸

![月と星の字が同じベースライン上で、順に細く・太く、狭く・広く、低く・高く変化する。下に三つの軸の値を表示。](docs/images/old-hangul-axes.gif)

アニメーションは三軸版の配布フォントで描画しています。一度に動かす軸は一つで、残りの二軸は標準値のままです。「月」の中央にある母音字 `ㆍ` と、各音節の左にある傍点の位置を見比べてみてください。

## 収録文字

| 分類 | 収録範囲 |
| --- | --- |
| 現代ハングル | 合成済み音節 11,172 字すべて |
| 古ハングル | 初声・中声・終声の結合用字母、字母拡張 A・B、フィラー、声調点 `U+302E 〮` と `U+302F 〯` |
| 互換形 | 互換字母、半角字母 52 字、`U+3200–321E` と `U+3260–327F` の括弧付き文字・丸囲み文字・規格記号など計 63 字（`㉠` など） |
| 旧漢陽 PUA | 対応表にある 5,299 音節と、元フォントに収録され KTUG の対応表でも確認できる私用領域の字母 24 字 |
| 組版補助 | スペース、改行しないスペース、分けて入力した字母と傍点の処理に使う点線の円 `U+25CC ◌` |

各版とも **17,066 コードポイント**を収録し、Unicode 18 で `Script=Hangul` に分類される **11,739 字すべて**をカバーしています。二音節の記号 `㈝ ㈞ ㉼ ㉽` には、フォント内の囲み枠と音節の字形を使っています。ラテン文字、数字、漢字、仮名、一般の約物はフォントスタック内の別の書体で表示されます。[Unicode 18 の文字属性表](https://www.unicode.org/Public/18.0.0/ucd/Scripts.txt)

KTUG の対応表には、初声 129 通り、中声 118 通り、終声 181 通りの分け書きが記録されています。例えば `고ᅡ` は `과`、`갈ᆨ` は `갉` と組まれます。すべての字母を分けた `ᄀ고ᅡᆯᆨ〯` も、合成済みの `꽑〯` と字形・傍点の位置が一致します。漢陽 PUA には、同じ Unicode 字母列に対して複数の字形を区別する符号もあり、元の PUA 符号を使えばその区別を保てます。

## ウェブで使う

ダウンロードした WOFF2 をスタイルシートと同じディレクトリに置きます。独自の字高軸のタグ `HGHT` は大文字で指定します。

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

## ソースからビルドする

Python 3.11 以降を用意し、リポジトリのルートで次のコマンドを実行します。フルビルドでは、すべてのグリフについて補間可能なマスターを計算します。並列プロセス数は `JAMOWEAVE_WORKERS` で指定できます（既定の上限は 8）。マルチスレッドの BLAS を使う場合は `OPENBLAS_NUM_THREADS`、`MKL_NUM_THREADS`、`OMP_NUM_THREADS` をそれぞれ `1` に設定できます。

```sh
python -m pip install -r requirements.txt
python tools/build_designspace.py
python tools/package_fonts.py
python tools/verify_release.py
```

`dist/` に TTF 2 本、WOFF2 2 本と SHA-256 チェックサムが、`build/verification.json` に検証結果が出力されます。ブラウザーでの検証は、ルートで `python -m http.server --bind 127.0.0.1 8000` を起動し、`http://127.0.0.1:8000/tests/browser.html` で **Run checks** を選びます。

[アウトラインの計算と字間の式](ALGORITHM.md) · [v1.0.0 の検証結果とファイルサイズ](VERIFICATION.md) · [元フォントとデザイン](sources/README.md) · [漢陽の対応表](data/README.md)

## ライセンスとクレジット

フォントとアウトラインは **SIL Open Font License 1.1** で提供しています。字形は FONTRIX がデザインした NAVER / NHN の NanumBarunGothic YetHangul に由来します。独自のビルド・検証スクリプトは **MIT ライセンス**、KTUG の対応表はパブリックドメインです。

[フォントのライセンス](OFL.txt) · [コードのライセンス](LICENSE-MIT.txt)
