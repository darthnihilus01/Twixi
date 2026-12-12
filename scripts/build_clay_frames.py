"""Slice the 3x2 yellow triangle clay sprite sheet into transparent stop-motion PNG frames."""

from __future__ import annotations

import shutil
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

POSES = [
    ("idle", 0, 0),
    ("listening", 1, 0),
    ("thinking", 2, 0),
    ("working", 0, 1),
    ("needs_approval", 1, 1),
    ("done", 2, 1),
]

TARGET_SIZE = 160


def remove_white_bg_floodfill(img: Image.Image, white_thresh: int = 242) -> Image.Image:
    """Flood-fill background from edges so internal highlights (eye shine) stay opaque."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    h, w, _ = arr.shape
    rgb = arr[:, :, :3].astype(np.int16)

    # Background candidate: bright near-neutral pixels
    is_bg_cand = (
        (rgb[:, :, 0] >= white_thresh)
        & (rgb[:, :, 1] >= white_thresh)
        & (rgb[:, :, 2] >= white_thresh)
        & ((rgb.max(axis=2) - rgb.min(axis=2)) <= 18)
    )

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    for x in range(w):
        if is_bg_cand[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_bg_cand[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_bg_cand[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_bg_cand[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg_cand[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    alpha = np.where(visited, 0, 255).astype(np.uint8)

    # Anti-alias & de-fringe 1px border touching background
    bg_mask = Image.fromarray(visited.astype(np.uint8) * 255, mode="L")
    near_bg = np.array(bg_mask.filter(ImageFilter.MaxFilter(3))) > 0
    edge_px = (~visited) & near_bg
    lum = rgb.mean(axis=2)
    # Soften bright edge fringe pixels into partial transparency and un-premultiply white
    bright_edge = edge_px & (lum > 180)
    soft_alpha = np.clip((255.0 - lum[bright_edge]) / (255.0 - 150.0) * 255.0, 0, 255).astype(np.uint8)
    alpha[bright_edge] = soft_alpha

    # Un-whiten semi-transparent edge pixels to avoid white halo on dark wallpapers
    for c in range(3):
        a_f = np.maximum(alpha[bright_edge] / 255.0, 0.15)
        unmixed = (arr[:, :, c][bright_edge].astype(np.float32) - 255.0 * (1.0 - a_f)) / a_f
        arr[:, :, c][bright_edge] = np.clip(unmixed, 0, 255).astype(np.uint8)

    arr[:, :, 3] = alpha
    return Image.fromarray(arr, mode="RGBA")


def normalize_pose(rgba: Image.Image, box_size: int = TARGET_SIZE) -> Image.Image:
    """Crop tightly and bottom-center onto a square TARGET_SIZE canvas."""
    bbox = rgba.getbbox()
    if not bbox:
        return Image.new("RGBA", (box_size, box_size), (0, 0, 0, 0))
    cropped = rgba.crop(bbox)
    cw, ch = cropped.size
    usable = int(box_size * 0.82)
    scale = min(usable / cw, usable / ch)
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (box_size, box_size), (0, 0, 0, 0))
    ox = (box_size - nw) // 2
    oy = box_size - nh - int(box_size * 0.06)  # align feet near bottom
    canvas.paste(resized, (ox, oy), resized)
    return canvas


def transform_frame(
    base: Image.Image,
    *,
    sx: float = 1.0,
    sy: float = 1.0,
    angle: float = 0.0,
    dx: int = 0,
    dy: int = 0,
) -> Image.Image:
    """Apply subtle stop-motion squash/stretch/tilt anchored near the bottom feet."""
    w, h = base.size
    nw = max(1, int(round(w * sx)))
    nh = max(1, int(round(h * sy)))
    scaled = base.resize((nw, nh), Image.Resampling.BICUBIC)
    rotated = scaled.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False)

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ox = (w - nw) // 2 + dx
    oy = (h - nh) + dy
    canvas.paste(rotated, (ox, oy), rotated)
    return canvas


def build_frames(sheet_path: Path, out_dirs: list[Path]) -> None:
    sheet = Image.open(sheet_path).convert("RGB")
    sw, sh = sheet.size
    cell_w = sw // 3
    cell_h = sh // 2

    base_poses: dict[str, Image.Image] = {}
    for name, col, row in POSES:
        pad_x = int(cell_w * 0.03)
        pad_y = int(cell_h * 0.03)
        crop_box = (
            col * cell_w + pad_x,
            row * cell_h + pad_y,
            (col + 1) * cell_w - pad_x,
            (row + 1) * cell_h - pad_y,
        )
        cell = sheet.crop(crop_box)
        clean = remove_white_bg_floodfill(cell)
        base_poses[name] = normalize_pose(clean)

    # Build stop-motion claymation sequences per state (4 frames each)
    sequences: dict[str, list[Image.Image]] = {
        "idle": [
            transform_frame(base_poses["idle"], sx=1.00, sy=1.00, angle=0.0, dy=0),
            transform_frame(base_poses["idle"], sx=1.02, sy=0.98, angle=-1.2, dy=1),
            transform_frame(base_poses["idle"], sx=0.99, sy=1.01, angle=0.8, dy=-1),
            transform_frame(base_poses["idle"], sx=1.01, sy=0.99, angle=-0.5, dy=0),
        ],
        "listening": [
            transform_frame(base_poses["listening"], sx=1.00, sy=1.00, angle=0.0, dy=0),
            transform_frame(base_poses["listening"], sx=1.03, sy=0.98, angle=2.2, dy=-2),
            transform_frame(base_poses["listening"], sx=0.99, sy=1.02, angle=-1.5, dy=-3),
            transform_frame(base_poses["listening"], sx=1.02, sy=0.99, angle=1.5, dy=-1),
        ],
        "thinking": [
            transform_frame(base_poses["thinking"], sx=1.00, sy=1.00, angle=0.0, dy=0),
            transform_frame(base_poses["thinking"], sx=0.99, sy=1.01, angle=-2.5, dy=-2),
            transform_frame(base_poses["thinking"], sx=1.01, sy=0.99, angle=2.0, dy=-1),
            transform_frame(base_poses["thinking"], sx=0.99, sy=1.01, angle=-1.5, dy=-2),
        ],
        "working": [
            transform_frame(base_poses["working"], sx=1.03, sy=0.97, angle=-4.0, dx=-3, dy=1),
            transform_frame(base_poses["working"], sx=0.98, sy=1.03, angle=3.5, dx=2, dy=-4),
            transform_frame(base_poses["working"], sx=1.04, sy=0.96, angle=-3.0, dx=-2, dy=2),
            transform_frame(base_poses["working"], sx=0.99, sy=1.02, angle=4.0, dx=3, dy=-3),
        ],
        "needs_approval": [
            transform_frame(base_poses["needs_approval"], sx=1.00, sy=1.00, angle=0.0, dy=0),
            transform_frame(base_poses["needs_approval"], sx=1.03, sy=0.97, angle=-2.0, dy=1),
            transform_frame(base_poses["needs_approval"], sx=0.98, sy=1.04, angle=2.0, dy=-5),
            transform_frame(base_poses["needs_approval"], sx=1.02, sy=0.98, angle=-1.0, dy=0),
        ],
        "done": [
            transform_frame(base_poses["done"], sx=1.03, sy=0.96, angle=-2.0, dy=2),
            transform_frame(base_poses["done"], sx=0.97, sy=1.05, angle=3.0, dy=-8),
            transform_frame(base_poses["done"], sx=1.02, sy=0.98, angle=-2.5, dy=-4),
            transform_frame(base_poses["done"], sx=0.98, sy=1.03, angle=2.0, dy=-6),
        ],
        "error": [
            transform_frame(base_poses["needs_approval"], sx=1.05, sy=0.95, angle=-6.0, dx=-5, dy=1),
            transform_frame(base_poses["needs_approval"], sx=0.97, sy=1.03, angle=6.0, dx=5, dy=-2),
            transform_frame(base_poses["needs_approval"], sx=1.04, sy=0.96, angle=-4.0, dx=-3, dy=1),
            transform_frame(base_poses["needs_approval"], sx=1.00, sy=1.00, angle=3.0, dx=3, dy=0),
        ],
    }

    for out_dir in out_dirs:
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for state, frames in sequences.items():
            for idx, frame in enumerate(frames):
                frame.save(out_dir / f"{state}_{idx}.png", format="PNG")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    sheet = Path(
        "/home/tinchu/.gemini/antigravity/brain/3be2725c-f3c8-42e2-9b32-76ee9a8d84ad/twixi_yellow_triangle_sheet_1797066854916.jpg"
    )
    targets = [
        root / "twixi" / "assets" / "frames",
        root / "gnome-extension" / "twixi@local" / "assets" / "frames",
    ]
    build_frames(sheet, targets)
    print("Built claymation frames in:", ", ".join(str(t) for t in targets))
