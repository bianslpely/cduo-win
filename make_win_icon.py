"""生成 Windows 版 Cduo 图标（assets/cduo.ico 与 assets/cduo.png）。"""
from __future__ import annotations

import pathlib
from PIL import Image, ImageDraw


def render_icon(size: int = 256) -> Image.Image:
    """高倍超采样绘制双环交叠圆角图标，风格与原版 Cduo 一致。"""
    scale = 4
    S = size * scale
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 暖陶土渐变圆角底
    margin = int(S * 0.04)
    radius = int(S * 0.24)
    grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    top_col = (212, 118, 86)
    bot_col = (168, 76, 52)
    for y in range(margin, S - margin):
        t = (y - margin) / max(1, S - 2 * margin - 1)
        r = int(top_col[0] + (bot_col[0] - top_col[0]) * t)
        g = int(top_col[1] + (bot_col[1] - top_col[1]) * t)
        b = int(top_col[2] + (bot_col[2] - top_col[2]) * t)
        gdraw.line([(margin, y), (S - margin, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (S, S), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([margin, margin, S - margin, S - margin], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # 两个交叠的白色圆环
    stroke = max(4, int(S * 0.072))
    ring_r = int(S * 0.205)
    offset = int(S * 0.135)
    cy = S // 2
    cx1 = S // 2 - offset
    cx2 = S // 2 + offset

    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    # 左环（纯白）
    odraw.ellipse([cx1 - ring_r, cy - ring_r, cx1 + ring_r, cy + ring_r],
                  outline=(255, 255, 255, 248), width=stroke)
    # 右环（略柔白）
    odraw.ellipse([cx2 - ring_r, cy - ring_r, cx2 + ring_r, cy + ring_r],
                  outline=(255, 255, 255, 195), width=stroke)
    img = Image.alpha_composite(img, overlay)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    root = pathlib.Path(__file__).resolve().parent
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    png_path = assets / "cduo.png"
    ico_path = assets / "cduo.ico"

    img = render_icon(256)
    img.save(png_path, format="PNG")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(ico_path, format="ICO", sizes=sizes)
    print(f"Generated {ico_path} and {png_path}")


if __name__ == "__main__":
    main()
