#!/usr/bin/env python3
"""Генерация favicon.ico для сайта (один раз, результат кладётся в site_assets)."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
BG = (11, 11, 14, 255)
BLUE = (91, 141, 255)
PINK = (244, 114, 168)

OUT = Path(__file__).resolve().parent / "site_assets" / "favicon.ico"


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def main() -> None:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # фон — скруглённый квадрат
    draw.rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=int(SIZE * 0.24), fill=BG)

    # градиентная буква D
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    left, top, right, bottom = int(SIZE * 0.26), int(SIZE * 0.22), int(SIZE * 0.76), int(SIZE * 0.78)
    stem = int(SIZE * 0.11)
    ld.rectangle((left, top, left + stem, bottom), fill=(255, 255, 255, 255))
    ld.ellipse((left + stem - 4, top, right, bottom), fill=(255, 255, 255, 255))
    ld.ellipse(
        (left + stem + int(SIZE * 0.10), top + int(SIZE * 0.14), right - int(SIZE * 0.09), bottom - int(SIZE * 0.14)),
        fill=(0, 0, 0, 0),
    )

    # вертикальный градиент
    grad = Image.new("RGBA", (SIZE, SIZE))
    gd = ImageDraw.Draw(grad)
    for y in range(SIZE):
        gd.line([(0, y), (SIZE, y)], fill=lerp(BLUE, PINK, y / (SIZE - 1)) + (255,))
    img.paste(grad, (0, 0), layer)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"готово: {OUT}")


if __name__ == "__main__":
    main()
