"""Generate the app icon (build/icon.png, 1024x1024). electron-builder derives .icns/.ico from it.

Run: uv run --with pillow python scripts/make-icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 1024
SS = 4  # supersampling for smooth edges
W = S * SS


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b, strict=True))


def main() -> None:
    top, bottom = (79, 140, 255), (88, 70, 214)
    grad = Image.new("RGB", (1, W))
    for y in range(W):
        grad.putpixel((0, y), lerp(top, bottom, y / (W - 1)))
    grad = grad.resize((W, W))

    # macOS-style rounded square with margin and soft shadow.
    margin, radius = round(W * 0.09), round(W * 0.2)
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle((margin, margin, W - margin, W - margin), radius, fill=255)
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (margin, margin + W * 0.012, W - margin, W - margin + W * 0.012), radius, fill=(0, 0, 0, 90)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(W * 0.012))
    icon = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    icon.alpha_composite(shadow)
    icon.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(icon)
    # Play triangle (slightly right of centre for optical balance).
    cx, cy, r = W * 0.48, W * 0.47, W * 0.22
    tri = [(cx - r * 0.75, cy - r), (cx - r * 0.75, cy + r), (cx + r * 1.05, cy)]
    d.polygon(tri, fill=(255, 255, 255, 255))
    # "Ready" badge: green circle with a white check.
    bx, by, br = W * 0.69, W * 0.69, W * 0.13
    d.ellipse((bx - br - W * 0.012, by - br - W * 0.012, bx + br + W * 0.012, by + br + W * 0.012),
              fill=(255, 255, 255, 255))
    d.ellipse((bx - br, by - br, bx + br, by + br), fill=(62, 207, 142, 255))
    check = [(bx - br * 0.48, by + br * 0.02), (bx - br * 0.12, by + br * 0.38),
             (bx + br * 0.5, by - br * 0.32)]
    d.line(check, fill=(255, 255, 255, 255), width=round(br * 0.24), joint="curve")

    out = Path(__file__).resolve().parents[1] / "build" / "icon.png"
    icon.resize((S, S), Image.LANCZOS).save(out)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
