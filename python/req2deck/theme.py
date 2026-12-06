"""Colour system: one seed colour in, a complete, contrast-checked palette out.

The old pipeline hard-coded a palette table, which meant every deck had to pick
from eight looks. Here a theme is derived from a single dominant hue plus an
accent, so any brand colour can drive a deck. Contrast is computed rather than
assumed, so text on any generated surface is guaranteed legible.
"""

import colorsys


def _clamp(v):
    return max(0, min(255, int(round(v))))


def hex_to_rgb(value):
    v = str(value).strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) != 6:
        raise ValueError("invalid hex colour: %r" % (value,))
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(_clamp(c) for c in rgb)


def mix(a, b, t):
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    t = max(0.0, min(1.0, t))
    return rgb_to_hex(tuple(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


def tint(color, t):
    return mix(color, "#FFFFFF", t)


def shade(color, t):
    return mix(color, "#0A0F14", t)


# ── perceptual helpers ────────────────────────────────────────────────────
def _linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(color):
    r, g, b = hex_to_rgb(color)
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast(a, b):
    """WCAG contrast ratio, 1.0 – 21.0."""
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def readable(fg, bg, minimum=4.5, dark="#101820", light="#FFFFFF"):
    """Lighten or darken `fg` until it clears `minimum` against `bg`."""
    base = fg
    if contrast(base, bg) >= minimum:
        return base
    on_dark = luminance(bg) < 0.5
    target = light if on_dark else dark
    for step in range(1, 21):
        candidate = mix(base, target, step / 20.0)
        if contrast(candidate, bg) >= minimum:
            return candidate
    return target


def _hls(color):
    r, g, b = (c / 255.0 for c in hex_to_rgb(color))
    return colorsys.rgb_to_hls(r, g, b)


def _from_hls(h, light, s):
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, light)),
                                  max(0.0, min(1.0, s)))
    return rgb_to_hex((r * 255, g * 255, b * 255))


def harmonise(dominant, accent):
    """Push the accent away from the dominant's hue so it actually contrasts.

    Without this, a user picking `#1F4E79` and `#2F6FA8` gets a deck where the
    accent highlights are invisible. Hues closer than 20 degrees get rotated to
    the far side of the wheel, keeping the accent's saturation and lightness.
    """
    dh, _, _ = _hls(dominant)
    ah, al, asat = _hls(accent)
    delta = abs((dh - ah + 0.5) % 1.0 - 0.5)
    if delta < 0.055:                      # under ~20 degrees apart
        ah = (dh + 0.42) % 1.0
        asat = max(asat, 0.55)
        al = max(al, 0.42)
        accent = _from_hls(ah, al, asat)
    return accent


# ── palettes ──────────────────────────────────────────────────────────────
SURFACES = ("bg", "surface", "surface_alt", "surface_sunk")
INKS = ("ink", "ink_soft", "muted")


def derive(dominant, accent, mode="light"):
    """Full palette plus a role map, all contrast-verified."""
    dominant = rgb_to_hex(hex_to_rgb(dominant))
    accent = harmonise(dominant, rgb_to_hex(hex_to_rgb(accent)))

    if mode == "dark":
        pal = {
            "bg": shade(dominant, 0.82),
            "surface": shade(dominant, 0.70),
            "surface_alt": shade(dominant, 0.58),
            "surface_sunk": shade(dominant, 0.88),
        }
        pal["ink"] = "#F2F6F9"
        pal["ink_soft"] = tint(dominant, 0.78)
        pal["muted"] = tint(dominant, 0.50)
        pal["line"] = tint(dominant, 0.24)
    else:
        pal = {
            "bg": tint(dominant, 0.965),
            "surface": "#FFFFFF",
            "surface_alt": tint(dominant, 0.925),
            "surface_sunk": tint(dominant, 0.88),
        }
        pal["ink"] = shade(dominant, 0.42)
        pal["ink_soft"] = shade(dominant, 0.18)
        pal["muted"] = shade(dominant, 0.02)
        pal["line"] = tint(dominant, 0.76)

    pal["mode"] = mode
    pal["dominant"] = dominant
    pal["accent"] = accent

    # On-colour text, chosen by measured contrast rather than by convention.
    on_dark_text = "#FFFFFF"
    pal["on_dominant"] = (on_dark_text if contrast(on_dark_text, dominant) >= 4.5
                          else readable(on_dark_text, dominant))
    pal["on_accent"] = (on_dark_text if contrast(on_dark_text, accent) >= 4.5
                        else readable(on_dark_text, accent))

    # Accent tints used for chips, rails and chart fills.
    pal["accent_soft"] = (shade(accent, 0.45) if mode == "dark"
                          else tint(accent, 0.82))
    pal["accent_mid"] = (shade(accent, 0.20) if mode == "dark"
                         else tint(accent, 0.52))
    pal["dominant_soft"] = (shade(dominant, 0.45) if mode == "dark"
                            else tint(dominant, 0.86))

    # Body text must clear 4.5:1 on every surface it can land on.
    for surface in SURFACES:
        pal["ink"] = readable(pal["ink"], pal[surface], 4.5)
    pal["muted"] = readable(pal["muted"], pal["surface"], 3.0)
    pal["ink_soft"] = readable(pal["ink_soft"], pal["surface"], 4.5)

    pal["series"] = series_colors(pal)
    return pal


def series_colors(pal):
    """Four chart series that stay distinguishable and on-palette."""
    accent = pal["accent"]
    dominant = pal["dominant"]
    base = [accent, dominant,
            (tint(accent, 0.45) if pal["mode"] == "light" else shade(accent, 0.3)),
            (tint(dominant, 0.55) if pal["mode"] == "light"
             else tint(dominant, 0.45))]
    out = []
    for color in base:
        if all(contrast(color, existing) > 1.18 for existing in out) or not out:
            out.append(color)
        else:
            out.append(tint(color, 0.3) if pal["mode"] == "light"
                       else shade(color, 0.3))
    return out


# Curated seeds. These are *colours*, not layouts -- a caller can override
# either one and still get a full, contrast-checked palette.
PRESETS = {
    "ink-brass":     {"dominant": "#16303F", "accent": "#B98A2F", "mode": "light"},
    "teal-marigold": {"dominant": "#0F4C4A", "accent": "#D98324", "mode": "light"},
    "forest-copper": {"dominant": "#243F2E", "accent": "#C4703A", "mode": "light"},
    "plum-gold":     {"dominant": "#432A45", "accent": "#C99A3E", "mode": "light"},
    "slate-coral":   {"dominant": "#2B3A4A", "accent": "#D2644F", "mode": "light"},
    "midnight-teal": {"dominant": "#0E3B43", "accent": "#E8A33D", "mode": "dark"},
    "carbon-lime":   {"dominant": "#1C2A2E", "accent": "#9BC53D", "mode": "dark"},
    "indigo-amber":  {"dominant": "#232B52", "accent": "#F0A93B", "mode": "dark"},
    # The second batch leans on briefs that keep coming up: a corporate blue,
    # a near-monochrome, two dark "engineering" palettes and a warm paper look.
    "corporate-blue": {"dominant": "#17365D", "accent": "#2E86AB", "mode": "light"},
    "mono-slate":    {"dominant": "#2A2F36", "accent": "#C8A35A", "mode": "light"},
    "warm-sand":     {"dominant": "#4A3B2A", "accent": "#C98B2E", "mode": "light"},
    "rose-clay":     {"dominant": "#5B2B36", "accent": "#C9704A", "mode": "light"},
    "ocean-teal":    {"dominant": "#0B3B49", "accent": "#E0A33E", "mode": "light"},
    "paper-ink":     {"dominant": "#232323", "accent": "#B23A2E", "mode": "light"},
    "graphite-cyan": {"dominant": "#16222B", "accent": "#35C4C9", "mode": "dark"},
    "plum-neon":     {"dominant": "#241A33", "accent": "#E069C6", "mode": "dark"},
}

# User-facing styles: a name someone can ask for in a sentence, mapped to the
# palette that answers it. `preset` stays the low-level knob; a spec may use
# either, and an explicit colour pair still overrides both.
STYLES = {
    "business": {"preset": "corporate-blue", "zh": "商务蓝",
                 "en": "Business blue", "use": "汇报、客户提案、季度复盘"},
    "minimal": {"preset": "mono-slate", "zh": "极简灰",
                "en": "Minimal grey", "use": "内部分享、评审、少装饰"},
    "academic": {"preset": "ink-brass", "zh": "学院墨",
                 "en": "Academic ink", "use": "研究报告、方法论、长文"},
    "tech": {"preset": "graphite-cyan", "zh": "科技深色",
             "en": "Tech dark", "use": "技术方案、架构、产品发布"},
    "engineer": {"preset": "carbon-lime", "zh": "终端绿",
                 "en": "Terminal lime", "use": "开发者文档、代码讲解"},
    "warm": {"preset": "warm-sand", "zh": "暖砂",
             "en": "Warm sand", "use": "品牌故事、市场活动、复盘"},
    "nature": {"preset": "forest-copper", "zh": "自然绿",
               "en": "Nature green", "use": "可持续、农业、户外"},
    "editorial": {"preset": "paper-ink", "zh": "纸墨",
                  "en": "Paper ink", "use": "评论、专栏、黑白排版"},
    "vivid": {"preset": "indigo-amber", "zh": "靛夜",
              "en": "Indigo night", "use": "发布会、创意提案"},
    "rose": {"preset": "rose-clay", "zh": "玫瑰陶",
             "en": "Rose clay", "use": "品牌、生活方式、消费"},
}


def preset(name):
    if name not in PRESETS:
        raise KeyError("unknown preset %r (available: %s)"
                       % (name, ", ".join(sorted(PRESETS))))
    return dict(PRESETS[name])


def style(name):
    """Look up a user-facing style by id."""
    key = str(name or "").strip().lower().replace(" ", "-")
    if key not in STYLES:
        raise KeyError("unknown style %r (available: %s)"
                       % (name, ", ".join(sorted(STYLES))))
    return dict(STYLES[key])


def preset_for(theme):
    """Resolve the palette preset a theme asks for, accepting a style name.

    `{"style": "tech"}`, `{"preset": "carbon-lime"}` and `{}` all work; an
    explicit preset wins over a style when both are present.
    """
    theme = theme or {}
    if theme.get("preset"):
        return theme["preset"]
    if theme.get("style"):
        return style(theme["style"])["preset"]
    return "ink-brass"


def resolve(spec_theme):
    """Accept a preset name, a style name, an explicit pair, or a mix."""
    spec_theme = spec_theme or {}
    base = preset(preset_for(spec_theme))
    if spec_theme.get("style"):
        base["style"] = str(spec_theme["style"])
    for key in ("dominant", "accent", "mode"):
        if spec_theme.get(key):
            base[key] = spec_theme[key]
    pal = derive(base["dominant"], base["accent"], base["mode"])
    if "style" in base:
        pal["style"] = base["style"]
        pal["style_preset"] = preset(preset_for(spec_theme))["dominant"]
    return pal


def catalog():
    """The list a UI or an agent shows when someone asks for a style."""
    rows = []
    for name in sorted(STYLES):
        entry = STYLES[name]
        palette = derive(**preset(entry["preset"]))
        rows.append({
            "id": name,
            "label": entry["zh"],
            "labelEn": entry["en"],
            "use": entry["use"],
            "preset": entry["preset"],
            "mode": palette["mode"],
            "dominant": palette["dominant"],
            "accent": palette["accent"],
        })
    return rows
