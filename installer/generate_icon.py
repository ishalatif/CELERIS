"""Generates a crisp multi-resolution Windows icon for Celeris."""

from pathlib import Path

from PIL import Image, ImageDraw

CANVAS_SIZE = 256
ICON_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
START_COLOR = (99, 102, 241)
END_COLOR = (6, 182, 212)
WHITE = (255, 255, 255, 255)
SOFT_GLOW = (255, 255, 255, 42)


def generate_icon(output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas = _create_gradient_tile()
    draw = ImageDraw.Draw(canvas)
    _draw_subtle_ring(draw)
    _draw_celeris_bolt(draw)
    canvas.save(output_path, format="ICO", sizes=ICON_SIZES)


def _create_gradient_tile() -> Image.Image:
    gradient = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    pixels = gradient.load()
    span = float(CANVAS_SIZE * 2 - 2)

    for y in range(CANVAS_SIZE):
        for x in range(CANVAS_SIZE):
            ratio = (x + y) / span
            red = int(START_COLOR[0] + (END_COLOR[0] - START_COLOR[0]) * ratio)
            green = int(START_COLOR[1] + (END_COLOR[1] - START_COLOR[1]) * ratio)
            blue = int(START_COLOR[2] + (END_COLOR[2] - START_COLOR[2]) * ratio)
            pixels[x, y] = (red, green, blue, 255)

    mask = Image.new("L", (CANVAS_SIZE, CANVAS_SIZE), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([10, 10, 246, 246], radius=56, fill=255)

    rounded = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    rounded.paste(gradient, (0, 0), mask)
    return rounded


def _draw_subtle_ring(draw: ImageDraw.ImageDraw) -> None:
    draw.rounded_rectangle([22, 22, 234, 234], radius=46, outline=SOFT_GLOW, width=4)


def _draw_celeris_bolt(draw: ImageDraw.ImageDraw) -> None:
    bolt_points = [
        (148, 42),
        (68, 138),
        (124, 138),
        (108, 214),
        (188, 118),
        (132, 118),
    ]
    draw.polygon(bolt_points, fill=WHITE)


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    generate_icon(project_root / "assets" / "icon.ico")
