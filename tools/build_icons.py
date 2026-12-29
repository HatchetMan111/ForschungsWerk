#!/usr/bin/env python3
"""Erzeugt die PWA-Icons für ForschungsWerk (ausführen: python3 tools/build_icons.py)."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "app" / "frontend" / "public" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

BG = (16, 27, 36, 255)
CREAM = (244, 241, 234, 255)
AMBER = (224, 163, 60, 255)
TEAL = (45, 160, 148, 255)


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = int(s * 0.22) if not maskable else 0
    if radius:
        d.rounded_rectangle([0, 0, s, s], radius=radius, fill=BG)
    else:
        d.rectangle([0, 0, s, s], fill=BG)

    # Motiv innerhalb einer sicheren Zone (maskable: 60 %)
    m = s * (0.20 if maskable else 0.16)
    w, h = s - 2 * m, s - 2 * m

    # Ideen-Punkt (Amber) oben
    cx = s / 2
    cy = m + h * 0.10
    r = w * 0.10
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=AMBER)
    # kleine Umlaufbahn
    orb_r = w * 0.20
    d.arc([cx - orb_r, cy - orb_r * 0.55, cx + orb_r, cy + orb_r * 0.55], start=200, end=340, fill=TEAL, width=max(2, int(s * 0.022)))

    # Offenes Buch: zwei Seiten als Polygonflächen
    top = m + h * 0.36
    bottom = m + h * 0.86
    mid = cx
    gap = w * 0.035
    # linke Seite
    d.polygon(
        [
            (mid - gap, top + h * 0.06),
            (m + w * 0.06, top),
            (m + w * 0.06, bottom - h * 0.05),
            (mid - gap, bottom),
        ],
        fill=CREAM,
    )
    # rechte Seite
    d.polygon(
        [
            (mid + gap, top + h * 0.06),
            (m + w * 0.94, top),
            (m + w * 0.94, bottom - h * 0.05),
            (mid + gap, bottom),
        ],
        fill=CREAM,
    )
    # Buchrücken / Mittellinie
    lw = max(2, int(s * 0.022))
    d.line([(mid, top + h * 0.08), (mid, bottom)], fill=BG, width=lw)
    # Zeilen auf den Seiten
    line_color = (120, 132, 140, 255)
    for i in range(3):
        y = top + h * (0.24 + i * 0.16)
        d.line([(m + w * 0.15, y), (mid - gap - w * 0.07, y - h * 0.015)], fill=line_color, width=max(2, int(s * 0.017)))
        d.line([(mid + gap + w * 0.07, y - h * 0.015), (m + w * 0.85, y)], fill=line_color, width=max(2, int(s * 0.017)))

    # Teal Unterstrich
    d.rounded_rectangle(
        [m + w * 0.18, m + h * 0.93, m + w * 0.82, m + h * 0.93 + s * 0.025],
        radius=int(s * 0.012),
        fill=TEAL,
    )
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    draw_icon(192).save(OUT / "icon-192.png")
    draw_icon(512).save(OUT / "icon-512.png")
    draw_icon(512, maskable=True).save(OUT / "icon-maskable-512.png")
    draw_icon(180).save(OUT / "apple-touch-icon-180.png")
    print("Icons geschrieben:", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
