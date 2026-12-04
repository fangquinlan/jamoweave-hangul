# JamoWeave Hangul

**简体中文** · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

**JamoWeave Hangul 是一款支持古韩文（옛한글）的开源韩文可变字体。** 它可以把拆开输入的古韩文字母组合成音节，并把单、双旁点排在音节左侧。现代韩文和古韩文共用字重、字宽、字高三个可变轴。

![左侧光点在字重、字宽和字高构成的立方体中沿曲线移动。右上是月与星，右下是两个结构密集的汉阳古韩文音节，四个字随光点同步变形。](docs/images/old-hangul-axes.gif)

左侧光点的三个坐标就是字重 `wght`、字宽 `wdth` 和字高 `HGHT`。右边四个字在每一帧都用这组轴值渲染。看下排两个字，尤其是右下角 `U+F267` 的终声，三个辅音挤在同一格里，笔画会随光点一起变粗、收窄或拉高。

下排直接使用汉阳私用区（PUA）的两个旧码。`U+E9F8` 可拆为 **2 个初声 + 3 个中声 + 2 个终声**，`U+F267` 是 **3 + 2 + 3**，也是表中拆写最长的音节。两者都能用标准 Unicode 字母序列表示。[KTUG 汉阳字母拆分表](data/hypua2jamodecomposed.txt)

## 下载

| 字体家族 | 可变轴 | 下载 v1.0.1 |
| --- | --- | --- |
| JamoWeave Hangul | 字重 `wght` 100–900、字宽 `wdth` 75–125、字高 `HGHT` 80–120 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangul-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangul-VF.woff2) |
| JamoWeave Hangul Weight | 字重 `wght` 100–900 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangulWeight-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangulWeight-VF.woff2) |

TTF 用于系统安装和设计软件，WOFF2 用于网页。只需要调字重时，可选单轴版，其 WOFF2 为 **3.88 MiB**，古韩文组字能力与三轴版相同。两款默认字重均为 400，单轴版将字宽和字高固定为 100。[所有发行版本与校验文件](https://github.com/fangquinlan/jamoweave-hangul/releases)

![《训民正音》中的月与星。月字使用古元音 ㆍ，左边有一个朱色旁点，星字左边有两个。](docs/images/moon-and-star.png)

*《训民正音·用字例》用 `ᄃᆞᆯ〮` 表示“月”，用 `별〯` 表示“星”。图中给旁点单独上色，方便看清它与音节的位置。[查看原文](https://zh.wikisource.org/wiki/訓民正音#用字例)*

## 韩文覆盖

| 字符 | 覆盖 |
| --- | --- |
| 现代韩文 | 全部 11,172 个预组音节 |
| 古韩文 | 组合初声、中声、终声，扩展 A/B，填充符，以及 `U+302E 〮` 和 `U+302F 〯` |
| 兼容形式 | 韩文兼容字母、52 个半宽韩文字母；`U+3200–321E` 和 `U+3260–327F` 共 63 个带括号、带圈或标准标志字符 |
| 汉阳旧码 | 5,299 个已映射的旧音节，另有 24 个输入字体已有且能在 KTUG 表中核对的私用字母编码 |
| 排版辅助字符 | 普通空格、不换行空格、虚线圆 `U+25CC ◌`。古韩文拆写带旁点时，排版引擎和字体规则会用到虚线圆。 |

总计 **17,066 个码位**，覆盖 Unicode 18 中 `Script=Hangul` 的全部 **11,739** 个字符。拉丁字母、数字、汉字、日文假名和普通标点交给字体栈中的其他字体显示。四个双音节符号 `㈝ ㈞ ㉼ ㉽` 用本字体已有的括号、圆框和韩文音节补绘。[Unicode 18 字符属性表](https://www.unicode.org/Public/18.0.0/ucd/Scripts.txt)

KTUG 表收录了 129 种初声、118 种中声、181 种终声拆写。比如 `고ᅡ` 排成 `과`，`갈ᆨ` 排成 `갉`，`ᄀ고ᅡᆯᆨ〯` 和 `꽑〯` 使用相同的字形和旁点位置。部分旧码分别指定同一 Unicode 字母串的不同字形，直接使用旧码可以保留这种选形。

## 网页使用

自行部署下载的 WOFF2 后，可按以下方式声明字体。`HGHT` 是自定义字高轴，使用区分大小写的四字母标签。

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

## 从源码构建

使用 Python 3.11 或更新版本。在仓库根目录执行以下命令。完整编译会为每个字形计算兼容主版，运行时间取决于 CPU。`JAMOWEAVE_WORKERS` 控制并行进程数，默认上限为 8。使用多线程 BLAS 时，可将 `OPENBLAS_NUM_THREADS`、`MKL_NUM_THREADS` 和 `OMP_NUM_THREADS` 分别设为 `1`。

```sh
python -m pip install -r requirements.txt
python tools/build_designspace.py
python tools/package_fonts.py
python tools/verify_release.py
```

`dist/` 包含两个 TTF、两个 WOFF2 和 SHA-256 校验文件。`build/verification.json` 记录实际运行的验证结果。要运行浏览器测试，从根目录执行 `python -m http.server --bind 127.0.0.1 8000`，在浏览器打开 `http://127.0.0.1:8000/tests/browser.html`，点击 **Run checks**。

[字形求解与间距公式](ALGORITHM.md) · [v1.0.1 实测与文件体积](VERIFICATION.md) · [输入字体与设计来源](sources/README.md) · [汉阳映射表](data/README.md)

## 许可

字体及轮廓采用 **SIL Open Font License 1.1**。上游字形源自 NAVER / NHN 的 NanumBarunGothic YetHangul，由 FONTRIX 设计。独立构建和验证脚本采用 **MIT**，KTUG 映射表为公有领域数据。

[字体许可](OFL.txt) · [代码许可](LICENSE-MIT.txt)
