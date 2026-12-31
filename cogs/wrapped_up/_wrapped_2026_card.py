"""Render the Wrapped 2026 pages as original portrait cards."""

from calendar import monthrange
from collections.abc import Mapping, Sequence
from datetime import date
from functools import cached_property
from io import BytesIO
from math import ceil
from pathlib import Path
from typing import Any
from unicodedata import category, normalize

import emoji
from PIL import Image, ImageDraw, ImageFont, ImageOps

from cogs.utils._channel_name import normalize_channel_name_text
from cogs.utils._quote_card import (
    BUNDLED_SYMBOL_FONT_PATH,
    BUNDLED_SYMBOLS2_FONT_PATH,
    _FallbackFont,
    _UNSUPPORTED_GLYPH,
)
from cogs.wrapped_up._wrapped_2026_data import (
    BOOK_PAGE_BASIS,
    NO_CONTENT_TOTALS,
    content_totals,
    emoji_display_label,
    format_book_pages,
    format_message_share,
)


CARD_SIZE = (800, 1024)
_FONT_PATH = Path(__file__).resolve().parents[2] / "fonts" / "NotoSans-Variable.ttf"
_EMOJI_FONT_PATH = _FONT_PATH.with_name("NotoEmoji-Variable.ttf")
_COLOR_EMOJI_FONT_PATH = _FONT_PATH.with_name("NotoColorEmoji.ttf")
_COLOR_EMOJI_FONT_SIZE = 109  # The bitmap font has one native strike.
_CHANNEL_SYMBOL_FONTS = (
    BUNDLED_SYMBOL_FONT_PATH, BUNDLED_SYMBOLS2_FONT_PATH, _FONT_PATH.with_name("DejaVuSans.ttf"),
)
_PALETTES = (
    ("#F7AAC2", "#C83966", "#FFACCA"),
    ("#FFC696", "#CF623C", "#FFBF84"),
    ("#DFB8F4", "#9E53BA", "#E4ADF9"),
    ("#B9AFF7", "#6554C3", "#C8B8FF"),
    ("#C6D1FC", "#6279C7", "#C4D4FF"),
    ("#99E1E3", "#378C9D", "#A5F5E8"),
    ("#D7EB92", "#779945", "#DEF593"),
    ("#AEE3CB", "#508A79", "#A4F3C9"),
    ("#F9D47F", "#C88436", "#FFD97D"),
    ("#A9D6FF", "#4769B3", "#A7DBFF"),
    ("#FFBBD3", "#B85574", "#FFC6D9"),
    ("#BAE9F4", "#4D89A1", "#B5EDFB"),
    ("#FFD1A5", "#B8694E", "#FFD6B0"),
    ("#CFC1FF", "#6954AF", "#D4C4FF"),
)
_WEEKDAYS = ("Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy", "Chủ nhật")
_INK = "#211930"
_PAPER = "#FFF7EE"
_MUTED = "#CCBDD8"
_TRACK = "#4E405C"
_LEFT = 93
_RIGHT = 707
_BODY_WIDTH = _RIGHT - _LEFT


def _number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _date(value: str) -> str:
    return date.fromisoformat(value).strftime("%d/%m/%Y")


def _label(value: str, fallback: str, *, keep_emoji_sequences: bool = False) -> str:
    printable = "".join(
        char for char in value
        if not category(char).startswith("C") or (
            keep_emoji_sequences and (char == "\u200d" or "\U000e0020" <= char <= "\U000e007f")
        )
    )
    return " ".join(normalize("NFC", printable).split())[:100] or fallback


class _Card:
    def __init__(self, page: int) -> None:
        base, self.ribbon, self.accent = _PALETTES[page]
        self.image = Image.new("RGB", CARD_SIZE, base)
        self.draw = ImageDraw.Draw(self.image)
        self._fonts: dict[tuple[int, str], ImageFont.FreeTypeFont] = {}
        self._channel_fonts: dict[int, _FallbackFont] = {}

    def _font(self, size: int, weight: str) -> ImageFont.FreeTypeFont:
        key = (size, weight)
        if key not in self._fonts:
            font = ImageFont.truetype(_FONT_PATH, size=size)
            font.set_variation_by_name(weight)
            self._fonts[key] = font
        return self._fonts[key]

    def text(
        self,
        value: str,
        x: int,
        y: int,
        *,
        size: int,
        color: str = _PAPER,
        weight: str = "Bold",
        width: int = _BODY_WIDTH,
        anchor: str = "lt",
    ) -> None:
        font = self._font(size, weight)
        length = font.getlength(value)
        if length > width:
            size = max(16, int(size * width / length))
            font = self._font(size, weight)
            # Glyph advances can round differently at the resized font size.
            while size > 16 and font.getlength(value) > width:
                size -= 1
                font = self._font(size, weight)
            if font.getlength(value) > width:
                value = value.rstrip()
                while value and font.getlength(value + "…") > width:
                    value = value[:-1]
                value = value.rstrip() + "…"
        self.draw.text((x, y), value, font=font, fill=color, anchor=anchor)

    def chrome(
        self, *, page: int, pages: int, title: str, display_name: str,
        data_through: date, is_final: bool,
    ) -> None:
        draw = self.draw
        for offset in range(0, 88, 22):
            draw.polygon(
                [(737 + offset, 0), (756 + offset, 0), (800, 126 - offset),
                 (800, 155 - offset)],
                fill=self.ribbon,
            )
        draw.arc((689, 101, 857, 269), 40, 279, fill=_INK, width=4)
        draw.arc((705, 117, 841, 253), 40, 279, fill=_INK, width=4)
        draw.arc((721, 133, 825, 237), 40, 279, fill=_INK, width=4)
        draw.ellipse((743, 166, 758, 181), fill=_INK)

        self.text("TFVN WRAPPED 2026", 56, 46, size=24, color=_INK, weight="Black")
        self.text(f"{page + 1:02d} / {pages:02d}", 744, 46, size=23, color=_INK, anchor="rt")
        self.text(_label(display_name, "Thành viên"), 56, 116, size=29, color=_INK, width=620)
        self.text(title, 56, 166, size=66, color=_INK, weight="Black", width=627)

        draw.rounded_rectangle((56, 269, 744, 909), radius=34, fill=_INK)
        draw.line((56, 937, 744, 937), fill=_INK, width=2)
        cutoff = data_through.strftime("%d/%m/%Y")
        status = "Bản tổng kết" if is_final else "Bản xem trước"
        self.text(f"{status} · Đến hết {cutoff}", 56, 955, size=23, color=_INK)
        if pages > 1:
            gap = 7
            width = (688 - gap * (pages - 1)) / pages
            for index in range(pages):
                x = round(56 + index * (width + gap))
                draw.rounded_rectangle(
                    (x, 994, round(x + width), 1002), radius=4,
                    fill=_INK if index <= page else self.ribbon,
                )

    def hero(self, value: str, label: str, detail: str = "") -> None:
        self.text(value, _LEFT, 344, size=193, color=self.accent, weight="Black")
        self.text(label, _LEFT, 552, size=49, weight="Black")
        if detail:
            self.draw.line((_LEFT, 700, _RIGHT, 700), fill=_TRACK, width=2)
            self.text(detail, _LEFT, 741, size=42, color=self.accent, weight="ExtraBold")

    def dates(self, first: str, last: str) -> None:
        self.text("Ngày hoạt động đầu tiên", _LEFT, 339, size=30, color=_MUTED)
        self.text(first, _LEFT, 397, size=91, color=self.accent, weight="Black")
        self.draw.line((_LEFT, 560, _RIGHT, 560), fill=_TRACK, width=2)
        self.text("Ngày hoạt động gần nhất", _LEFT, 620, size=30, color=_MUTED)
        self.text(last, _LEFT, 678, size=91, weight="Black")

    def writing(self, stats: Mapping[str, Any]) -> None:
        rows = content_totals(stats)
        if not rows:
            self.ranking((), NO_CONTENT_TOTALS)
            return

        characters = stats.get("character_count")
        center = 489 if characters is not None else 589
        row_step = 126
        start = center - (len(rows) - 1) * row_step // 2
        for index, (label, count) in enumerate(rows):
            y = start + index * row_step
            self.text(label, _LEFT, y, size=34, anchor="lm")
            self.text(_number(count), _RIGHT, y, size=76, color=self.accent,
                      weight="Black", width=435, anchor="rm")
        if characters is not None:
            self.draw.line((_LEFT, 700, _RIGHT, 700), fill=_TRACK, width=2)
            self.text(format_book_pages(characters), _LEFT, 742, size=46, weight="Black")
            self.text(BOOK_PAGE_BASIS, _LEFT, 822, size=26, color=_MUTED)

    def chart(
        self,
        labels: Sequence[str],
        counts: Sequence[int | None],
        *,
        row_step: int,
        detail: str = "",
    ) -> None:
        peak = max(count for count in counts if count is not None)
        busiest = counts.index(peak)
        self.text(f"{labels[busiest]} · {_number(peak)} tin nhắn", _LEFT, 320, size=37,
                  color=self.accent, weight="Black")
        start = 405
        bar_left = _LEFT + 145
        bar_width = 313
        for index, (label, count) in enumerate(zip(labels, counts, strict=True)):
            y = start + index * row_step
            marker = self.accent if index == busiest else _PAPER
            self.text(label, _LEFT, y, size=23, color=marker, width=130)
            if count is not None:
                self.draw.rounded_rectangle(
                    (bar_left, y + 5, bar_left + bar_width, y + 17), radius=6, fill=_TRACK,
                )
                if count:
                    end = bar_left + max(4, count * bar_width // peak)
                    self.draw.rounded_rectangle(
                        (bar_left, y + 5, end, y + 17), radius=6, fill=marker,
                    )
            value = _number(count) if count is not None else "—"
            self.text(value, _RIGHT, y, size=23, color=marker, width=145, anchor="rt")
        if detail:
            self.text(detail, _LEFT, 866, size=22, color=_MUTED)

    def time(self, hour: int) -> None:
        end_hour = (hour + 1) % 24
        self.text(f"{hour:02d}:00–{end_hour:02d}:00", _LEFT, 387,
                  size=111, color=self.accent, weight="Black")
        self.text("Giờ Việt Nam", _LEFT, 535, size=32, color=_MUTED)
        step = _BODY_WIDTH / 24
        for index in range(24):
            x = round(_LEFT + index * step)
            self.draw.rounded_rectangle(
                (x, 678, round(x + step - 4), 736), radius=5,
                fill=self.accent if index == hour else _TRACK,
            )
        for index in range(0, 24, 6):
            self.text(f"{index:02d}h", round(_LEFT + index * step), 766, size=20, color=_MUTED)
        self.text("24h", _RIGHT, 766, size=20, color=_MUTED, anchor="rt")

    @cached_property
    def _color_emoji_font(self) -> ImageFont.FreeTypeFont | None:
        try:
            return ImageFont.truetype(_COLOR_EMOJI_FONT_PATH, size=_COLOR_EMOJI_FONT_SIZE)
        except OSError:
            return None

    def _emoji_run(
        self, token: str, font: ImageFont.FreeTypeFont,
        color_font: ImageFont.FreeTypeFont | None = None,
    ) -> tuple[str, ImageFont.FreeTypeFont]:
        base = token.replace("\ufe0e", "").replace("\ufe0f", "")
        glyph = base if len(base) == 1 else token
        if (
            color_font is not None
            and color_font.getlength(glyph) == color_font.getlength("😀")
            and color_font.getmask(glyph, "RGBA").getbbox()
        ):
            return glyph, color_font

        key = (font.size, "Emoji")
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(_EMOJI_FONT_PATH, size=font.size)
        icons = self._fonts[key]
        # Noto Emoji uses one fixed advance for supported emoji glyphs. Missing
        # glyphs and sequences that fail to shape into one glyph have other widths.
        if icons.getlength(glyph) == icons.getlength("😀"):
            return glyph, icons
        return emoji.demojize(token), font

    def _channel_runs(
        self, segments: Sequence[tuple[str, bool]], font: ImageFont.FreeTypeFont,
        color_font: ImageFont.FreeTypeFont | None,
    ) -> list[tuple[str, ImageFont.FreeTypeFont]]:
        if font.size not in self._channel_fonts:
            symbols = tuple(
                ImageFont.truetype(path, size=font.size) for path in _CHANNEL_SYMBOL_FONTS
            )
            self._channel_fonts[font.size] = _FallbackFont(font, symbols)
        fallback = self._channel_fonts[font.size]
        runs = []
        for part, is_emoji in segments:
            if is_emoji:
                runs.append(self._emoji_run(part, font, color_font))
                continue
            plain = normalize_channel_name_text(part, preserve_box_drawing=True)
            for text, run_font in fallback._font_runs(plain):
                text = text.replace(_UNSUPPORTED_GLYPH, "")
                if text:
                    runs.append((text, run_font))
        return runs

    def _channel_label(self, label: str, x: int, y: int, width: int) -> None:
        matches = emoji.emoji_list(label)
        segments = []
        cursor = 0
        for match in matches:
            start, end = match["match_start"], match["match_end"]
            if start > cursor:
                segments.append((label[cursor:start], False))
            segments.append((match["emoji"], True))
            cursor = end
        if cursor < len(label):
            segments.append((label[cursor:], False))

        # Render the full line at the color font's native size so text and emoji
        # share a baseline. Resize the line to fit the card after drawing it.
        color_font = self._color_emoji_font if matches else None
        font = self._font(_COLOR_EMOJI_FONT_SIZE, "Black")
        runs = self._channel_runs(segments, font, color_font)
        if "".join(part for part, _ in runs).strip() == "#":
            runs = [("#Kênh", font)]
        length = sum(run_font.getlength(part) for part, run_font in runs)
        max_line_width = width * font.size / 16
        line_width = min(length, max_line_width)
        scale = min(46 / font.size, width / line_width)
        boxes = [run_font.getbbox(part, anchor="ls") for part, run_font in runs]
        baseline = -min(top for _, top, _, _ in boxes)
        height = baseline + max(bottom for _, _, _, bottom in boxes)
        line = Image.new("RGBA", (ceil(line_width), height))
        draw = ImageDraw.Draw(line)

        limit = line_width
        if length > line_width:
            limit -= font.getlength("…")
        offset = 0.0
        fallback_emoji_font = self._fonts.get((font.size, "Emoji"))
        for part, run_font in runs:
            advance = run_font.getlength(part)
            if length > line_width and offset + advance > limit:
                if run_font is color_font or run_font is fallback_emoji_font:
                    part = ""
                while part and offset + run_font.getlength(part) > limit:
                    part = part[:-1].rstrip()
                draw.text((offset, baseline), part, font=run_font, fill=_PAPER, anchor="ls")
                draw.text((offset + run_font.getlength(part), baseline), "…",
                          font=font, fill=_PAPER, anchor="ls")
                break
            draw.text((offset, baseline), part, font=run_font, fill=_PAPER, anchor="ls",
                      embedded_color=run_font is color_font)
            offset += advance
        line = line.resize(
            (round(line_width * scale), round(height * scale)), Image.Resampling.LANCZOS,
        )
        self.image.paste(line, (x, y), line)

    def _emoji_label(self, token: str, x: int, y: int, width: int, artwork: bytes | None) -> None:
        if artwork:
            try:
                with Image.open(BytesIO(artwork), formats=("WEBP", "PNG", "GIF")) as source:
                    if max(source.size) <= 512:
                        icon = ImageOps.contain(source.convert("RGBA"), (54, 54))
                        self.image.paste(icon, (x, y + (54 - icon.height) // 2), icon)
                        return
            except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
                pass

        label = emoji_display_label(token)
        if label == token:
            font = self._font(52, "Black")
            label, run_font = self._emoji_run(token, font)
            if run_font is not font:
                self.draw.text((x, y), label, font=run_font, fill=_PAPER, anchor="lt")
                return
        self.text(label, x, y, size=46, weight="Black", width=width)

    def ranking(
        self, rows: Sequence[tuple[str, str]], empty: str, *,
        channel_labels: bool = False, emoji_images: Mapping[str, bytes] | None = None,
    ) -> None:
        if not rows:
            self.text(empty, _LEFT, 484, size=42, color=self.accent, weight="ExtraBold")
            return
        for index, (label, detail) in enumerate(rows, start=1):
            y = 325 + (index - 1) * 180
            self.draw.rounded_rectangle((_LEFT, y, _LEFT + 58, y + 58), radius=16, fill=self.accent)
            self.text(f"{index:02d}", _LEFT + 29, y + 18, size=25, color=_INK,
                      weight="Black", anchor="mt", width=48)
            x = _LEFT + 86
            width = _BODY_WIDTH - 86
            if emoji_images is not None:
                self._emoji_label(label, x, y + 2, width, emoji_images.get(label))
            elif channel_labels:
                self._channel_label(label, x, y + 2, width)
            else:
                self.text(label, x, y + 2, size=46, weight="Black", width=width)
            self.text(detail, x, y + 71, size=27, color=_MUTED, width=width)
            self.draw.line((_LEFT, y + 136, _RIGHT, y + 136), fill=_TRACK, width=2)


def render_wrapped_card(
    *,
    page: int,
    title: str,
    stats: Mapping[str, Any] | None,
    data_through: date,
    is_final: bool,
    display_name: str,
    channels: Sequence[tuple[str, int]],
    partners: Sequence[tuple[str, int]] = (),
    emoji_images: Mapping[str, bytes] | None = None,
) -> bytes:
    """Render one recap page using metrics and Discord-verified labels."""
    card = _Card(page)
    card.chrome(
        page=page, pages=len(_PALETTES) if stats is not None else 1, title=title,
        display_name=display_name, data_through=data_through, is_final=is_final,
    )
    if stats is None:
        card.hero("0", "Tin nhắn đã gửi", "Chưa có hoạt động trong kỳ này")
    else:
        match page:
            case 0:
                card.hero(
                    _number(stats["message_count"]), "Tin nhắn đã gửi",
                    f"{_number(stats['active_days'])} ngày hoạt động",
                )
            case 1:
                card.dates(_date(stats["first_active_date"]), _date(stats["last_active_date"]))
            case 2:
                card.hero(_number(stats["longest_streak_days"]), "Ngày liên tiếp", "Chuỗi dài nhất")
            case 3:
                month = data_through.month
                counts = [*stats["monthly_counts"][:month], *([None] * (12 - month))]
                partial = data_through.day < monthrange(data_through.year, month)[1]
                detail = f"Tháng {month:02d} chưa kết thúc" if partial else ""
                card.chart([f"Tháng {index:02d}" for index in range(1, 13)], counts,
                           row_step=36, detail=detail)
            case 4:
                card.chart(_WEEKDAYS, stats["weekday_counts"], row_step=62)
            case 5:
                card.time(stats["busiest_hour"])
            case 6:
                card.hero(_number(stats["peak_count"]), "Tin nhắn trong một ngày",
                          _date(stats["peak_date"]))
            case 7:
                rows = [(f"#{_label(name, 'Kênh', keep_emoji_sequences=True)}", f"{_number(count)} tin nhắn")
                        for name, count in channels]
                card.ranking(rows, "Chưa có kênh phù hợp để hiển thị.", channel_labels=True)
            case 8:
                rows = [(f"{_number(entry['character_count'])} ký tự", _date(entry["sent_date"]))
                        for entry in stats.get("longest_messages", ())]
                card.ranking(rows, "Chưa có dữ liệu độ dài tin nhắn.")
            case 9:
                photo_count = stats.get("photo_count")
                if photo_count is None:
                    card.ranking((), "Chưa có dữ liệu ảnh đã gửi.")
                else:
                    card.hero(_number(photo_count), "Ảnh đính kèm")
            case 10:
                replies = stats.get("reply_count")
                if replies is None:
                    card.ranking((), "Chưa có dữ liệu tin nhắn trả lời.")
                else:
                    share = format_message_share(replies, stats["message_count"])
                    card.hero(_number(replies), "Tin nhắn trả lời", f"{share} tổng số tin nhắn")
            case 11:
                entries = stats.get("top_emojis")
                if entries is None:
                    card.ranking((), "Chưa có dữ liệu emoji.")
                else:
                    rows = [(entry["emoji"], f"{_number(entry['count'])} lần") for entry in entries]
                    card.ranking(rows, "Bạn chưa gửi emoji trong kỳ này.", emoji_images=emoji_images or {})
            case 12:
                if "top_reply_partners" not in stats:
                    empty = "Chưa có dữ liệu người bạn trả lời."
                elif stats["top_reply_partners"]:
                    empty = "Chưa có thành viên phù hợp để hiển thị."
                else:
                    empty = "Chưa ghi nhận lượt trả lời thành viên khác."
                rows = [(_label(name, "Thành viên"), f"{_number(count)} lượt trả lời")
                        for name, count in partners]
                card.ranking(rows, empty)
            case 13:
                card.writing(stats)

    output = BytesIO()
    card.image.save(output, format="PNG", compress_level=4)
    return output.getvalue()
