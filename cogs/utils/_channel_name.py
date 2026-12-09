"""Normalize decorative Discord channel labels for card rendering."""

import unicodedata


_CHANNEL_DECORATIONS = {
    0xFFFD: None,  # replacement character
    0x00A6: "|",  # broken bar
    0x30FB: "·",  # katakana middle dot
    0xFF65: "·",  # halfwidth katakana middle dot
    0x301C: "~",  # wave dash
    0x3030: "~",  # wavy dash
    0x3008: "<",
    0x3009: ">",
    0x300A: "<",
    0x300B: ">",
    0x300C: "[",  # 「
    0x300D: "]",
    0x300E: "[",
    0x300F: "]",
    0x3010: "[",  # 【
    0x3011: "]",
    0x3014: "[",
    0x3015: "]",
    0x3016: "[",
    0x3017: "]",
    0x3018: "[",
    0x3019: "]",
    0x301A: "[",
    0x301B: "]",
    0xFE31: "|",
    0xFE33: "|",
    0xFF62: "[",  # ｢
    0xFF63: "]",
}


def _box_drawing_aliases() -> dict[int, str]:
    table = {}
    for codepoint in range(0x2500, 0x2580):
        name = unicodedata.name(chr(codepoint), "")
        has_vertical = "VERTICAL" in name
        has_horizontal = "HORIZONTAL" in name
        if has_vertical and not has_horizontal:
            table[codepoint] = "|"
        elif has_horizontal and not has_vertical:
            table[codepoint] = "-"
        else:
            table[codepoint] = "+"
    return table


_CHANNEL_NAME_TRANSLATION = _CHANNEL_DECORATIONS | _box_drawing_aliases()


def normalize_channel_name_text(text: str, *, preserve_box_drawing: bool = False) -> str:
    """Fold compatibility forms and replace unsupported channel decorations."""
    # Translate first so NFKC preserves the orientation of vertical dash forms.
    translation = _CHANNEL_DECORATIONS if preserve_box_drawing else _CHANNEL_NAME_TRANSLATION
    text = text.translate(translation)
    return unicodedata.normalize("NFKC", text).translate(translation)
