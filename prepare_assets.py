"""Prepare transparent RGBA character sprites for the Antigravity floating context widget."""

from __future__ import annotations

import os
from collections import deque
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"

DEFAULT_IDLE_SRC = ASSETS_DIR / "raw" / "idle_src.jpg"
DEFAULT_IDLE_PRESS_SRC = ASSETS_DIR / "raw" / "idle_press_src.jpg"
DEFAULT_HISS_SRC = ASSETS_DIR / "raw" / "hiss_src.jpg"
DEFAULT_HISS_PRESS_SRC = ASSETS_DIR / "raw" / "hiss_press_src.jpg"
HD_SUPERSAMPLE = 3


def _is_white_bg_mask(rgb: np.ndarray, lum_thresh: int = 236, sat_thresh: int = 24) -> np.ndarray:
    """Return boolean mask of near-white low-saturation pixels."""
    max_c = rgb.max(axis=2).astype(np.int16)
    min_c = rgb.min(axis=2).astype(np.int16)
    sat = max_c - min_c
    return (min_c >= lum_thresh) & (sat <= sat_thresh)


def _flood_from_borders(candidate: np.ndarray, seal_puff_roi: bool = False) -> np.ndarray:
    """Find exterior background while sealing tiny lineart gaps (like steam puffs)."""
    h, w = candidate.shape
    fg = (~candidate).astype(np.uint8)
    # Temporarily thicken foreground barrier by 2px so unclosed outlines seal cleanly
    fg_barrier = cv2.dilate(fg, np.ones((5, 5), np.uint8), iterations=1)
    if seal_puff_roi:
        # Seal the wider opening on the top-left steam puff cloud
        y0, y1 = int(0.08 * h), int(0.24 * h)
        x0, x1 = int(0.12 * w), int(0.29 * w)
        fg_barrier[y0:y1, x0:x1] = cv2.dilate(fg[y0:y1, x0:x1], np.ones((15, 15), np.uint8), iterations=1)
    open_bg = (fg_barrier == 0)
    num_labels, labels = cv2.connectedComponents(open_bg.astype(np.uint8), connectivity=4)
    border_labels = set()
    border_labels.update(np.unique(labels[0, :]).tolist())
    border_labels.update(np.unique(labels[h - 1, :]).tolist())
    border_labels.update(np.unique(labels[:, 0]).tolist())
    border_labels.update(np.unique(labels[:, w - 1]).tolist())
    border_labels.discard(0)
    if not border_labels:
        return np.zeros((h, w), dtype=bool)
    core_bg = np.isin(labels, list(border_labels))
    # Expand exterior bg back into adjacent white candidate pixels up to the actual 1px lineart edge
    expanded = cv2.dilate(core_bg.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
    if seal_puff_roi:
        y0, y1 = int(0.08 * h), int(0.24 * h)
        x0, x1 = int(0.12 * w), int(0.29 * w)
        expanded_big = cv2.dilate(core_bg.astype(np.uint8), np.ones((15, 15), np.uint8), iterations=1) > 0
        # Only expand up to exterior dark outline, not inside the cloud
        puff_fill = cv2.morphologyEx(fg[y0:y1, x0:x1], cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        # Floodfill from borders of puff_fill to keep interior white cloud
        _, p_lbl = cv2.connectedComponents((puff_fill == 0).astype(np.uint8), connectivity=4)
        pb = set()
        pb.update(np.unique(p_lbl[0, :]).tolist())
        pb.update(np.unique(p_lbl[-1, :]).tolist())
        pb.update(np.unique(p_lbl[:, 0]).tolist())
        pb.update(np.unique(p_lbl[:, -1]).tolist())
        pb.discard(0)
        puff_ext = np.isin(p_lbl, list(pb))
        expanded[y0:y1, x0:x1] = cv2.dilate(puff_ext.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    return expanded & candidate


def _find_enclosed_bg_pockets(
    rgb: np.ndarray,
    exterior_bg: np.ndarray,
    extra_seed_points: list[tuple[float, float]] | None = None,
) -> np.ndarray:
    """Optionally remove specific normalized (x, y) seed white pockets enclosed by ribbons/legs/hair."""
    if not extra_seed_points:
        return exterior_bg
    h, w = exterior_bg.shape
    candidate = _is_white_bg_mask(rgb, lum_thresh=240, sat_thresh=22)
    num_labels, labels = cv2.connectedComponents(candidate.astype(np.uint8), connectivity=4)
    result = exterior_bg.copy()
    for nx, ny in extra_seed_points:
        px = min(max(int(nx * w), 0), w - 1)
        py = min(max(int(ny * h), 0), h - 1)
        lbl = int(labels[py, px])
        if lbl > 0:
            result |= labels == lbl
    return result


def remove_white_background(
    src_path: Path,
    extra_seed_points: list[tuple[float, float]] | None = None,
    seal_puff_roi: bool = False,
) -> Image.Image:
    """Cut out character from pure-white background with soft anti-aliased edges."""
    img = Image.open(src_path).convert("RGB")
    rgb = np.array(img, dtype=np.uint8)

    candidate = _is_white_bg_mask(rgb, lum_thresh=236, sat_thresh=26)
    bg_mask = _flood_from_borders(candidate, seal_puff_roi=seal_puff_roi)
    bg_mask = _find_enclosed_bg_pockets(rgb, bg_mask, extra_seed_points=extra_seed_points)

    # Dilate background slightly into anti-aliased fringe pixels that are bright & unsaturated
    kernel = np.ones((3, 3), np.uint8)
    near_bg = cv2.dilate(bg_mask.astype(np.uint8), kernel, iterations=2) > 0
    fringe_candidates = near_bg & (~bg_mask)

    alpha = np.where(bg_mask, 0, 255).astype(np.float32)

    # Soft alpha ramp on near-white anti-aliased outer edge pixels
    min_c = rgb.min(axis=2).astype(np.float32)
    max_c = rgb.max(axis=2).astype(np.float32)
    sat = max_c - min_c
    # Only feather pixels that are quite bright and low-chroma on the outer outline fringe
    fringe_bright = fringe_candidates & (min_c >= 185) & (sat <= 35)
    # Map brightness 185..245 -> alpha 255..0
    ramp = np.clip((245.0 - min_c) / (245.0 - 185.0), 0.0, 1.0) * 255.0
    alpha = np.where(fringe_bright, np.minimum(alpha, ramp), alpha)

    # Color decontamination on semi-transparent fringe pixels (un-premultiply against white)
    rgb_f = rgb.astype(np.float32)
    semi = (alpha > 8) & (alpha < 245)
    a_norm = np.clip(alpha / 255.0, 0.08, 1.0)[..., None]
    decontam = np.clip((rgb_f - 255.0 * (1.0 - a_norm)) / a_norm, 0.0, 255.0)
    rgb_clean = np.where(semi[..., None], decontam, rgb_f).astype(np.uint8)

    # Smooth 1px micro-jaggies gently while keeping lineart crisp
    alpha_u8 = np.clip(alpha, 0, 255).astype(np.uint8)
    rgba = np.dstack([rgb_clean, alpha_u8])
    return Image.fromarray(rgba, mode="RGBA")


def _opaque_bbox(rgba: Image.Image) -> tuple[int, int, int, int] | None:
    arr = np.array(rgba)
    ys, xs = np.where(arr[:, :, 3] > 12)
    if len(xs) == 0 or len(ys) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def _union_bbox(b1: tuple[int, int, int, int] | None, b2: tuple[int, int, int, int] | None) -> tuple[int, int, int, int] | None:
    if b1 is None:
        return b2
    if b2 is None:
        return b1
    return (min(b1[0], b2[0]), min(b1[1], b2[1]), max(b1[2], b2[2]), max(b1[3], b2[3]))


def crop_and_resize(
    rgba: Image.Image,
    target_max_dim: int = 236,
    pad: int = 16,
    crop_box: tuple[int, int, int, int] | None = None,
) -> Image.Image:
    """Crop tightly to non-transparent character bounds, resize cleanly, and add glow padding."""
    box = crop_box or _opaque_bbox(rgba)
    if box is None:
        return rgba
    cropped = rgba.crop(box)

    cw, ch = cropped.size
    inner_max = max(32, target_max_dim - pad * 2)
    scale = inner_max / max(cw, ch)
    nw = max(1, round(cw * scale))
    nh = max(1, round(ch * scale))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (nw + pad * 2, nh + pad * 2), (0, 0, 0, 0))
    canvas.paste(resized, (pad, pad), resized)
    return canvas


def _resolve_src(name: str, default_path: Path) -> Path:
    for ext in ("png", "jpg"):
        cand = ASSETS_DIR / f"{name}.{ext}"
        if cand.exists():
            return cand
    return default_path


def build_assets(target_max_dim: int = 236) -> dict[str, Path]:
    """Generate 1x and HD supersampled transparent PNG sprites in assets/."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    idle_src = _resolve_src("custom_idle", DEFAULT_IDLE_SRC)
    idle_press_src = _resolve_src("custom_idle_press", DEFAULT_IDLE_PRESS_SRC)
    hiss_src = _resolve_src("custom_hiss", DEFAULT_HISS_SRC)
    hiss_press_src = _resolve_src("custom_hiss_press", DEFAULT_HISS_PRESS_SRC)

    idle_pockets = [
        (0.530, 0.225),
        (0.618, 0.242),
        (0.716, 0.211),
        (0.169, 0.683),
        (0.220, 0.764),
        (0.178, 0.763),
        (0.191, 0.664),
    ]
    hiss_pockets = [
        (0.268, 0.794), # left pocket between ribbon and thigh/leg
        (0.75, 0.78),   # right pocket between ribbon and shoe
        (0.219, 0.385), # left hair curl pocket
        (0.214, 0.483),
        (0.146, 0.512),
        (0.798, 0.356), # right hair curl pocket
        (0.814, 0.466),
        (0.885, 0.491),
    ]

    idle_rgba = remove_white_background(
        idle_src,
        extra_seed_points=idle_pockets if idle_src == DEFAULT_IDLE_SRC else None,
    )
    idle_press_rgba = remove_white_background(
        idle_press_src,
        extra_seed_points=idle_pockets if idle_press_src == DEFAULT_IDLE_PRESS_SRC else None,
    )
    hiss_rgba = remove_white_background(
        hiss_src,
        extra_seed_points=hiss_pockets if hiss_src == DEFAULT_HISS_SRC else None,
        seal_puff_roi=(hiss_src == DEFAULT_HISS_SRC),
    )
    hiss_press_rgba = remove_white_background(
        hiss_press_src,
        extra_seed_points=hiss_pockets if hiss_press_src == DEFAULT_HISS_PRESS_SRC else None,
        seal_puff_roi=False,
    )

    # Lock crop alignment across (idle, idle_press) and (hiss, hiss_press) pairs when raw sizes match
    idle_box = (
        _union_bbox(_opaque_bbox(idle_rgba), _opaque_bbox(idle_press_rgba))
        if idle_rgba.size == idle_press_rgba.size
        else _opaque_bbox(idle_rgba)
    )
    idle_press_box = idle_box if idle_rgba.size == idle_press_rgba.size else _opaque_bbox(idle_press_rgba)

    hiss_box = (
        _union_bbox(_opaque_bbox(hiss_rgba), _opaque_bbox(hiss_press_rgba))
        if hiss_rgba.size == hiss_press_rgba.size
        else _opaque_bbox(hiss_rgba)
    )
    hiss_press_box = hiss_box if hiss_rgba.size == hiss_press_rgba.size else _opaque_bbox(hiss_press_rgba)

    outputs: dict[str, Path] = {}
    hiss_dim = int(target_max_dim * 1.05)
    specs = [
        ("idle", idle_rgba, target_max_dim, idle_box),
        ("idle_press", idle_press_rgba, target_max_dim, idle_press_box),
        ("hiss", hiss_rgba, hiss_dim, hiss_box),
        ("hiss_press", hiss_press_rgba, hiss_dim, hiss_press_box),
    ]
    for name, rgba, dim, box in specs:
        out_1x = ASSETS_DIR / f"{name}.png"
        crop_and_resize(rgba, target_max_dim=dim, pad=16, crop_box=box).save(out_1x, "PNG")
        outputs[name] = out_1x

        out_hd = ASSETS_DIR / f"{name}_hd.png"
        crop_and_resize(
            rgba,
            target_max_dim=dim * HD_SUPERSAMPLE,
            pad=16 * HD_SUPERSAMPLE,
            crop_box=box,
        ).save(out_hd, "PNG")
        outputs[f"{name}_hd"] = out_hd

    return outputs


if __name__ == "__main__":
    paths = build_assets()
    for k, p in paths.items():
        im = Image.open(p)
        print(f"{k}: {p} ({im.size[0]}x{im.size[1]})")
