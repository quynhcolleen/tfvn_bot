# Bundled fonts

The card renderers load these fonts directly from this directory so local
Python runs and Docker deployments can use the same glyphs. The original four
Noto fonts were downloaded from Google Fonts on 2026-08-01.

| Bundled file | Source | SHA-256 | License |
| --- | --- | --- | --- |
| `NotoSans-Variable.ttf` | [`NotoSans[wdth,wght].ttf`](https://github.com/google/fonts/tree/main/ofl/notosans) | `BFB7BB691513F12E734DC346C03A03F784912432D7E3FA8E56EFCF906FE86B3D` | [OFL.txt](OFL.txt) |
| `NotoEmoji-Variable.ttf` | [`NotoEmoji[wght].ttf`](https://github.com/google/fonts/tree/main/ofl/notoemoji) | `DE6C18832938AFC99CAF132B39D6A30A19BAC7F2E812E28DB2535B4608D27551` | [NotoEmoji-OFL.txt](NotoEmoji-OFL.txt) |
| `NotoSansSymbols-Variable.ttf` | [`NotoSansSymbols[wght].ttf`](https://github.com/google/fonts/tree/main/ofl/notosanssymbols) | `F7E7E04B4A24B6C78893D50CBFD2B2F6CAE49617AB047BFEF668D252ADB128F7` | [NotoSansSymbols-OFL.txt](NotoSansSymbols-OFL.txt) |
| `NotoSansSymbols2-Regular.ttf` | [`NotoSansSymbols2-Regular.ttf`](https://github.com/google/fonts/tree/main/ofl/notosanssymbols2) | `7D5FB73B7CA67A6798101741F5D280A3D016A56A197AFCD4199DBB57B4B82A21` | [NotoSansSymbols2-OFL.txt](NotoSansSymbols2-OFL.txt) |
| `NotoColorEmoji.ttf` | [Noto Color Emoji v2.051](https://github.com/googlefonts/noto-emoji/blob/v2.051/fonts/NotoColorEmoji.ttf) | `72A635CB3D2F3524C51620CDDE406B217204E8A6A06C6A096FF8ED4B5FD6E27B` | [NotoColorEmoji-OFL.txt](NotoColorEmoji-OFL.txt) |
| `DejaVuSans.ttf` | [DejaVu Sans 2.37](https://dejavu-fonts.github.io/), packaged as `fonts-dejavu-core` 2.37-8 | `AE7B7855E115A5966D8B1B3F80F254CCC117EC86F9965E202EE2940453837280` | [DejaVuSans-LICENSE.txt](DejaVuSans-LICENSE.txt) |

All Noto fonts use the SIL Open Font License 1.1. Noto Sans is the primary
Vietnamese-capable text font. Quote cards and highlight chat mockups share this
same bundled set. Noto Emoji and both Noto Sans Symbols fonts are offline fallbacks for emoji,
music marks, dingbats, and decorative symbols that would otherwise render as
blank rectangles. Quote cards draw supported single-glyph emoji with Noto
Emoji and convert complex or newer unsupported sequences to readable
`:shortcode:` text so output stays consistent without a system shaping engine.
Highlight cards preserve Unicode emoji and draw meter blocks (`█`, `░`) and the
rainbow flag directly, including on systems without a text shaping engine.

The Wrapped channel rankings use Noto Color Emoji for full-color emoji and
DejaVu Sans for box-drawing characters when the Noto text fonts lack them.

Glyph coverage checks use Pillow's BASIC layout so unsupported combining marks
and variation selectors are detected consistently on Windows and Linux. Drawing
and measurement keep the original layout engine, including RAQM when available.
