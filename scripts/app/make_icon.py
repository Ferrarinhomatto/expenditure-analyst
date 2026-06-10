#!/usr/bin/env python3
"""make_icon.py — genera l'icona di Spese.app: € bianco su quadrato arrotondato verde.
Produce spese_1024.png nella cartella di questo script (poi build_app.sh la converte in .icns).
"""
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# Quadrato arrotondato stile macOS (con margine, raggio ~22%).
margin = int(S * 0.08)
d.rounded_rectangle([margin, margin, S - margin, S - margin],
                    radius=int(S * 0.22), fill=(22, 122, 79, 255))  # verde scuro

# Simbolo € centrato.
font = None
for path in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "/System/Library/Fonts/Helvetica.ttc",
             "/System/Library/Fonts/SFNS.ttf"):
    if os.path.exists(path):
        font = ImageFont.truetype(path, int(S * 0.55))
        break
if font is None:
    font = ImageFont.load_default()

bbox = d.textbbox((0, 0), "€", font=font)
w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
d.text(((S - w) / 2 - bbox[0], (S - h) / 2 - bbox[1]), "€", font=font, fill="white")

out = os.path.join(HERE, "spese_1024.png")
img.save(out)
print(out)
