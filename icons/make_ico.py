"""Generates the Subh Whisper Windows .ico and Pillow icons matching the Ubuntu SVG design."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def draw_app_icon(size: int = 256) -> Image.Image:
    """Render the matte-black rounded squircle with geometric straight-line 'S' and 3-bar wave."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = size / 256.0

    # Matte-black rounded squircle with subtle border
    pad = int(12 * s)
    radius = int(54 * s)
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(14, 16, 22, 255),
        outline=(43, 49, 66, 255),
        width=max(1, int(4 * s)),
    )

    # Compact straight-line geometric 'S' (horizontal & vertical segments only)
    sw = max(2, int(11 * s))
    s_color = (241, 245, 249, 255)
    pts = [
        (int(90 * s), int(94 * s)),
        (int(50 * s), int(94 * s)),
        (int(50 * s), int(128 * s)),
        (int(90 * s), int(128 * s)),
        (int(90 * s), int(162 * s)),
        (int(50 * s), int(162 * s)),
    ]
    # Draw crisp square-capped bars so corners match SVG miter/square look
    half = sw // 2
    draw.rectangle([pts[1][0] - half, pts[1][1] - half, pts[0][0] + half, pts[0][1] + half], fill=s_color)
    draw.rectangle([pts[1][0] - half, pts[1][1] - half, pts[2][0] + half, pts[2][1] + half], fill=s_color)
    draw.rectangle([pts[2][0] - half, pts[2][1] - half, pts[3][0] + half, pts[3][1] + half], fill=s_color)
    draw.rectangle([pts[3][0] - half, pts[3][1] - half, pts[4][0] + half, pts[4][1] + half], fill=s_color)
    draw.rectangle([pts[5][0] - half, pts[5][1] - half, pts[4][0] + half, pts[4][1] + half], fill=s_color)

    # 3-bar Whisper soundwave logo matching top-bar proportions
    bar_color = (96, 165, 250, 255)
    mid_color = (59, 130, 246, 255)
    r_bar = max(1, int(8 * s))
    draw.rounded_rectangle([int(126 * s), int(105 * s), int(142 * s), int(151 * s)], radius=r_bar, fill=bar_color)
    draw.rounded_rectangle([int(160 * s), int(79 * s), int(176 * s), int(177 * s)], radius=r_bar, fill=mid_color)
    draw.rounded_rectangle([int(194 * s), int(105 * s), int(210 * s), int(151 * s)], radius=r_bar, fill=bar_color)
    return img


def draw_tray_wave_icon(mode: str, size: int = 64) -> Image.Image:
    """Render the 3-bar propagating soundwave icon (idle=white, direct=blue, ui=deep red)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = size / 24.0

    if mode == "direct":
        outer_c = (59, 130, 246, 255)
        mid_c = (96, 165, 250, 255)
        y_out, h_out, y_mid, h_mid = 5.5, 13.0, 2.0, 20.0
    elif mode == "ui":
        outer_c = (153, 27, 27, 255)
        mid_c = (185, 28, 28, 255)
        y_out, h_out, y_mid, h_mid = 5.5, 13.0, 2.0, 20.0
    else:
        outer_c = (243, 244, 246, 255)
        mid_c = (243, 244, 246, 255)
        y_out, h_out, y_mid, h_mid = 7.5, 9.0, 2.5, 19.0

    r = max(1, int(1.75 * s))
    draw.rounded_rectangle(
        [int(3.5 * s), int(y_out * s), int(7.0 * s), int((y_out + h_out) * s)],
        radius=r,
        fill=outer_c,
    )
    draw.rounded_rectangle(
        [int(10.25 * s), int(y_mid * s), int(13.75 * s), int((y_mid + h_mid) * s)],
        radius=r,
        fill=mid_c,
    )
    draw.rounded_rectangle(
        [int(17.0 * s), int(y_out * s), int(20.5 * s), int((y_out + h_out) * s)],
        radius=r,
        fill=outer_c,
    )
    return img


def save_windows_ico(target: Path) -> None:
    """Save multi-size Windows .ico file."""
    base = draw_app_icon(256)
    target.parent.mkdir(parents=True, exist_ok=True)
    base.save(
        target,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )


if __name__ == "__main__":
    save_windows_ico(Path(__file__).resolve().parent / "subh-whisper.ico")
