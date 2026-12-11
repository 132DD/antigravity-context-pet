"""Per-pixel alpha Win32 layered floating pet window with 120fps cv2/DIBSection rendering."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np
from PIL import Image, ImageFilter

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
winmm = ctypes.windll.winmm

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t

WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, WPARAM, LPARAM)

WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_CAPTURECHANGED = 0x0215
WM_DISPLAYCHANGE = 0x007E
WM_DPICHANGED = 0x02E0

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0
HWND_TOP = wt.HWND(0)
HWND_TOPMOST = wt.HWND(-1)
HWND_NOTOPMOST = wt.HWND(-2)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
GWL_EXSTYLE = -20
GW_HWNDPREV = 3


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HANDLE),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE

winmm.timeBeginPeriod.argtypes = [wt.UINT]
winmm.timeBeginPeriod.restype = wt.UINT
winmm.timeEndPeriod.argtypes = [wt.UINT]
winmm.timeEndPeriod.restype = wt.UINT

user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
]
user32.CreateWindowExW.restype = wt.HWND
user32.DestroyWindow.argtypes = [wt.HWND]
user32.DestroyWindow.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ShowWindow.restype = wt.BOOL
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.SetWindowPos.argtypes = [
    wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
]
user32.SetWindowPos.restype = wt.BOOL
user32.UpdateLayeredWindow.argtypes = [
    wt.HWND, wt.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
    wt.HDC, ctypes.POINTER(POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD,
]
user32.UpdateLayeredWindow.restype = wt.BOOL
user32.SetCapture.argtypes = [wt.HWND]
user32.SetCapture.restype = wt.HWND
user32.ReleaseCapture.argtypes = []
user32.ReleaseCapture.restype = wt.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wt.BOOL
user32.LoadCursorW.argtypes = [wt.HINSTANCE, wt.LPVOID]
user32.LoadCursorW.restype = wt.HANDLE
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t

gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.DeleteDC.restype = wt.BOOL
gdi32.CreateDIBSection.argtypes = [
    wt.HDC, ctypes.POINTER(BITMAPINFOHEADER), wt.UINT,
    ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD,
]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteObject.restype = wt.BOOL


def _ease_out_cubic(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


def _to_premultiplied_bgra(rgba: Image.Image) -> np.ndarray:
    """Convert PIL RGBA image into premultiplied uint8 BGRA array."""
    arr = np.array(rgba, dtype=np.uint16)
    alpha = arr[:, :, 3:4]
    rgb_pre = (arr[:, :, :3] * alpha + 127) // 255
    bgra = np.empty((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    bgra[:, :, 0] = rgb_pre[:, :, 2]
    bgra[:, :, 1] = rgb_pre[:, :, 1]
    bgra[:, :, 2] = rgb_pre[:, :, 0]
    bgra[:, :, 3] = arr[:, :, 3]
    return np.ascontiguousarray(bgra)


@dataclass
class _SpriteEntry:
    lit_1x: np.ndarray
    lit_hd: np.ndarray
    aura_1x: np.ndarray
    w: int
    h: int


def _apply_sheen_premultiplied(rgba: Image.Image) -> np.ndarray:
    """Apply subtle upper-left lighting sheen and convert RGBA image to premultiplied BGRA."""
    w, h = rgba.size
    arr = np.array(rgba, dtype=np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    grad = np.clip(1.0 - (0.65 * (xx / max(w - 1, 1)) + 0.85 * (yy / max(h - 1, 1))), 0.0, 1.0)
    lum = (arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114) / 255.0
    sheen_mask = (grad ** 1.6) * np.clip((lum - 0.18) * 1.4, 0.0, 1.0) * 26.0
    arr[:, :, 0] = np.clip(arr[:, :, 0] + sheen_mask * 0.85, 0, 255)
    arr[:, :, 1] = np.clip(arr[:, :, 1] + sheen_mask * 0.92, 0, 255)
    arr[:, :, 2] = np.clip(arr[:, :, 2] + sheen_mask * 1.00, 0, 255)

    lit = Image.fromarray(arr.astype(np.uint8), mode="RGBA")
    return _to_premultiplied_bgra(lit)


def _make_lit_layers(rgba: Image.Image, glow_rgb: tuple[int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Create premultiplied BGRA (lit_sprite, soft_aura_glow) arrays."""
    w, h = rgba.size
    alpha = rgba.split()[3]

    aura_inner = Image.new("RGBA", (w, h), (*glow_rgb, 0))
    aura_inner.putalpha(alpha.point(lambda a: int(a * 0.48)))
    aura_inner = aura_inner.filter(ImageFilter.GaussianBlur(radius=7.0))

    aura_outer = Image.new("RGBA", (w, h), (195, 215, 255, 0))
    aura_outer.putalpha(alpha.point(lambda a: int(a * 0.26)))
    aura_outer = aura_outer.filter(ImageFilter.GaussianBlur(radius=12.0))

    aura = Image.alpha_composite(aura_outer, aura_inner)
    return _apply_sheen_premultiplied(rgba), _to_premultiplied_bgra(aura)


class PetWindow:
    """Floating desktop pet with high-FPS squash-hold on press, 1.0s spring stretch, and edge half-tuck."""

    SQUASH_SY = 0.865
    SQUASH_SX = 1.088
    PRESS_DURATION = 0.065
    RELEASE_DURATION = 1.000
    DRAG_CLICK_THRESHOLD = 6
    EDGE_SNAP_DIST = 44
    TUCK_ANIM_DURATION = 0.28
    VISIBLE_HEAD_FRAC = 0.54

    def __init__(
        self,
        idle_path: Path,
        hiss_path: Path,
        on_toggle: Callable[[bool], None],
        on_move: Callable[[int, int, int, int], None],
        on_right_click: Callable[[int, int], None],
        start_x: int = 2300,
        start_y: int = 1200,
        on_drag_end: Optional[Callable[[], None]] = None,
        idle_press_path: Optional[Path] = None,
        hiss_press_path: Optional[Path] = None,
        on_display_change: Optional[Callable[[], None]] = None,
    ) -> None:
        self.idle_path = idle_path
        self.hiss_path = hiss_path
        self.idle_press_path = idle_press_path or idle_path.with_name("idle_press.png")
        self.hiss_press_path = hiss_press_path or hiss_path.with_name("hiss_press.png")
        self.on_toggle = on_toggle
        self.on_move = on_move
        self.on_right_click = on_right_click
        self.on_drag_end = on_drag_end
        self.on_display_change = on_display_change

        self.x = start_x
        self.y = start_y
        self.visible = False
        self.is_awake = False
        self.locked = False
        self._is_topmost = False
        self._bounds: Optional[tuple[int, int, int, int]] = None
        self.display_scale: float = 1.0
        self.base_canvas_w: int = 320
        self.base_canvas_h: int = 320

        self.dock_side: Optional[str] = None
        self._tuck_side: Optional[str] = None
        self._tuck_progress: float = 0.0
        self._tuck_target: float = 0.0
        self._tuck_anim_from: float = 0.0
        self._tuck_anim_start_t: Optional[float] = None
        self._tuck_dirty: bool = False
        self._drag_exceeded_click: bool = False
        self._pulling_from_dock: Optional[str] = None
        self._undocked_from: Optional[str] = None
        self._pending_drag_end: bool = False
        self._keep_flip_until_release: bool = False
        self._idle_split_frac: float = self.VISIBLE_HEAD_FRAC

        self._pressed = False
        self._dragging = False
        self._drag_start_cursor = (0, 0)
        self._drag_start_pos = (0, 0)
        self._press_start_t = 0.0
        self._release_anim_start_t: Optional[float] = None
        self._cur_sx = 1.0
        self._cur_sy = 1.0
        self._start_t = time.perf_counter()
        self._last_render_t = 0.0
        self._pressed_settled = False

        self._moved_dirty = False
        self._pending_toggle: Optional[bool] = None
        self._pending_rclick: Optional[tuple[int, int]] = None
        self._pending_display_change = False

        self._mem_dc = None
        self._hbmp = None
        self._old_bmp = None
        self._dib_buf: Optional[np.ndarray] = None
        self._screen_dc = user32.GetDC(None)
        self._blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)

        winmm.timeBeginPeriod(1)
        try:
            cv2.setNumThreads(1)
        except Exception:
            pass
        self._load_sprites()
        self._alloc_dib_surface()
        self._create_win32_window()

    @property
    def is_animating(self) -> bool:
        """True during press-squash, release spring, or edge tuck transitions."""
        if self._release_anim_start_t is not None:
            return True
        if self._tuck_anim_start_t is not None or self._tuck_dirty:
            return True
        if self._pressed and not self._pressed_settled:
            return True
        return False

    def _alloc_dib_surface(self) -> None:
        self._free_dib_surface()
        self._mem_dc = gdi32.CreateCompatibleDC(self._screen_dc)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = self.canvas_w
        bmi.biHeight = -self.canvas_h
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = DIB_RGB_COLORS

        bits_ptr = ctypes.c_void_p()
        self._hbmp = gdi32.CreateDIBSection(
            self._screen_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0
        )
        self._old_bmp = gdi32.SelectObject(self._mem_dc, self._hbmp)
        buf_type = ctypes.c_uint8 * (self.canvas_w * self.canvas_h * 4)
        self._dib_buf = np.ctypeslib.as_array(buf_type.from_address(bits_ptr.value)).reshape(
            (self.canvas_h, self.canvas_w, 4)
        )

    def _free_dib_surface(self) -> None:
        self._dib_buf = None
        if self._mem_dc and self._old_bmp:
            gdi32.SelectObject(self._mem_dc, self._old_bmp)
            self._old_bmp = None
        if self._hbmp:
            gdi32.DeleteObject(self._hbmp)
            self._hbmp = None
        if self._mem_dc:
            gdi32.DeleteDC(self._mem_dc)
            self._mem_dc = None

    def _load_hd_variant(self, base_path: Path, flip: bool, fallback_1x: np.ndarray) -> np.ndarray:
        hd_path = base_path.with_name(f"{base_path.stem}_hd{base_path.suffix}")
        if not hd_path.exists():
            return fallback_1x
        hd_img = Image.open(hd_path).convert("RGBA")
        if flip:
            hd_img = hd_img.transpose(Image.FLIP_LEFT_RIGHT)
        return _apply_sheen_premultiplied(hd_img)

    def _load_sprites(self) -> None:
        idle_raw = Image.open(self.idle_path).convert("RGBA")
        idle_flip_raw = idle_raw.transpose(Image.FLIP_LEFT_RIGHT)
        hiss_raw = Image.open(self.hiss_path).convert("RGBA")

        idle_press_src = self.idle_press_path if self.idle_press_path.exists() else self.idle_path
        hiss_press_src = self.hiss_press_path if self.hiss_press_path.exists() else self.hiss_path
        idle_press_raw = Image.open(idle_press_src).convert("RGBA")
        idle_press_flip_raw = idle_press_raw.transpose(Image.FLIP_LEFT_RIGHT)
        hiss_press_raw = Image.open(hiss_press_src).convert("RGBA")

        alpha_col = np.array(idle_raw)[:, :, 3].max(axis=0)
        xs = np.where(alpha_col > 10)[0]
        if len(xs) > 0:
            opaque_l = int(xs[0])
            opaque_r = int(xs[-1])
            opaque_w = opaque_r - opaque_l + 1
            self._idle_split_frac = (opaque_l + opaque_w * self.VISIBLE_HEAD_FRAC) / max(
                1, idle_raw.width
            )
        else:
            self._idle_split_frac = self.VISIBLE_HEAD_FRAC

        self.base_canvas_w = max(idle_raw.width, hiss_raw.width, idle_press_raw.width, hiss_press_raw.width) + 32
        self.base_canvas_h = max(idle_raw.height, hiss_raw.height, idle_press_raw.height, hiss_press_raw.height) + 32
        self.canvas_w = max(80, round(self.base_canvas_w * self.display_scale))
        self.canvas_h = max(80, round(self.base_canvas_h * self.display_scale))

        self.sprites: dict[str, _SpriteEntry] = {}
        for key, img, glow, src_path, flip in [
            ("idle", idle_raw, (138, 165, 255), self.idle_path, False),
            ("idle_flip", idle_flip_raw, (138, 165, 255), self.idle_path, True),
            ("idle_press", idle_press_raw, (138, 165, 255), idle_press_src, False),
            ("idle_press_flip", idle_press_flip_raw, (138, 165, 255), idle_press_src, True),
            ("hiss", hiss_raw, (235, 138, 255), self.hiss_path, False),
            ("hiss_press", hiss_press_raw, (235, 138, 255), hiss_press_src, False),
        ]:
            lit_1x, aura_1x = _make_lit_layers(img, glow)
            lit_hd = self._load_hd_variant(src_path, flip=flip, fallback_1x=lit_1x)
            self.sprites[key] = _SpriteEntry(
                lit_1x=lit_1x,
                lit_hd=lit_hd,
                aura_1x=aura_1x,
                w=img.width,
                h=img.height,
            )

    def _tuck_shift_distance(self, sw: int) -> int:
        px_base = (self.canvas_w - sw) // 2
        px_tucked_right = self.canvas_w - round(sw * self._idle_split_frac)
        return max(1, px_tucked_right - px_base)

    def set_dock_side(self, side: Optional[str], animate: bool = True) -> None:
        self.dock_side = side if side in ("left", "right") else None
        if self.dock_side is not None:
            self._tuck_side = self.dock_side
        target = 1.0 if (self.dock_side is not None and not self.is_awake) else 0.0
        self._set_tuck_target(target, animate=animate)

    def _set_tuck_target(self, target: float, animate: bool = True) -> None:
        self._tuck_target = target
        if not animate or abs(self._tuck_progress - target) < 0.002:
            self._tuck_progress = target
            self._tuck_anim_start_t = None
            self._tuck_dirty = True
            if self._tuck_progress <= 0.002 and self.dock_side is None:
                self._tuck_side = None
        else:
            self._tuck_anim_from = self._tuck_progress
            self._tuck_anim_start_t = time.perf_counter()
            self._tuck_dirty = True

    def _update_tuck_anim(self, now: float) -> float:
        if self._tuck_anim_start_t is not None:
            p = min(1.0, (now - self._tuck_anim_start_t) / self.TUCK_ANIM_DURATION)
            self._tuck_progress = (
                self._tuck_anim_from + (self._tuck_target - self._tuck_anim_from) * _ease_out_cubic(p)
            )
            if p >= 1.0:
                self._tuck_progress = self._tuck_target
                self._tuck_anim_start_t = None
                if self._tuck_progress <= 0.002 and self.dock_side is None:
                    self._tuck_side = None
        return self._tuck_progress

    @property
    def edge_snap_dist(self) -> int:
        return max(24, round(self.EDGE_SNAP_DIST * self.display_scale))

    def set_display_scale(self, scale: float, render: bool = True) -> bool:
        """Proportionally scale sprite & canvas (clamped to [0.30, 1.0]) using HD masters."""
        clamped = min(1.0, max(0.30, float(scale)))
        target_w = max(80, round(self.base_canvas_w * clamped))
        target_h = max(80, round(self.base_canvas_h * clamped))
        if abs(clamped - self.display_scale) < 0.015 and target_w == self.canvas_w and target_h == self.canvas_h:
            return False
        self.display_scale = clamped
        self.canvas_w = target_w
        self.canvas_h = target_h
        if getattr(self, "hwnd", None):
            self._alloc_dib_surface()
            if render:
                self._render_frame()
        return True

    def reload_sprites(self) -> None:
        self._load_sprites()
        self._alloc_dib_surface()
        self._pressed_settled = False
        target = 1.0 if (self.dock_side in ("left", "right") and not self.is_awake) else 0.0
        self._set_tuck_target(target, animate=False)
        self._render_frame()

    def set_bounds(self, min_x: int, min_y: int, max_x: int, max_y: int, apply_pos: bool = True) -> None:
        self._bounds = (min_x, min_y, max(min_x, max_x), max(min_y, max_y))
        cx, cy = self._clamp_pos(self.x, self.y)
        if cx != self.x or cy != self.y:
            self.x, self.y = cx, cy
            if apply_pos and self.visible:
                user32.SetWindowPos(
                    self.hwnd, None, self.x, self.y, 0, 0,
                    SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
                )

    def _clamp_pos(self, x: int, y: int) -> tuple[int, int]:
        if self._bounds is not None:
            min_x, min_y, max_x, max_y = self._bounds
            return min(max(x, min_x), max_x), min(max(y, min_y), max_y)
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        return (
            min(max(x, -16), sw - self.canvas_w + 16),
            min(max(y, -16), sh - self.canvas_h + 16),
        )

    def place_above(self, target_hwnd: int, allow_top_fallback: bool = True) -> None:
        if not self.hwnd or not self.visible:
            return
        prev = user32.GetWindow(wt.HWND(target_hwnd), GW_HWNDPREV)
        if prev:
            ok = user32.SetWindowPos(
                self.hwnd, prev, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
            if ok or not allow_top_fallback:
                return
        user32.SetWindowPos(
            self.hwnd, HWND_TOP, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )

    def _create_win32_window(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = f"AntigravityContextPet_{id(self)}"

        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            try:
                if msg == WM_LBUTTONDOWN:
                    self._handle_lbutton_down()
                    return 0
                if msg == WM_MOUSEMOVE:
                    self._handle_mouse_move()
                    return 0
                if msg == WM_LBUTTONUP:
                    self._handle_lbutton_up()
                    return 0
                if msg == WM_RBUTTONUP:
                    pt = POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    self._pending_rclick = (pt.x, pt.y)
                    return 0
                if msg == WM_CAPTURECHANGED:
                    if self._pressed:
                        self._pressed = False
                        self._dragging = False
                        self._pressed_settled = False
                        self._pulling_from_dock = None
                        self._undocked_from = None
                        self._keep_flip_until_release = False
                    return 0
                if msg in (WM_DISPLAYCHANGE, WM_DPICHANGED):
                    self._pending_display_change = True
                    return 0
            except Exception:
                pass
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wnd_proc_ref = WNDPROC(_wnd_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wnd_proc_ref
        wc.hInstance = hinst
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32649))
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        ex_style = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(
            ex_style,
            cls_name,
            "AntigravityPet",
            WS_POPUP,
            self.x,
            self.y,
            self.canvas_w,
            self.canvas_h,
            None,
            None,
            hinst,
            None,
        )

    def _handle_lbutton_down(self) -> None:
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        self._pressed = True
        self._pressed_settled = False
        self._dragging = True
        self._drag_exceeded_click = False
        self._undocked_from = None
        self._keep_flip_until_release = self.dock_side == "left" and not self.is_awake
        if self.dock_side in ("left", "right") and not self.is_awake and self._tuck_progress > 0.05:
            self._pulling_from_dock = self.dock_side
            self._tuck_anim_start_t = None
        else:
            self._pulling_from_dock = None
        self._drag_start_cursor = (pt.x, pt.y)
        self._drag_start_pos = (self.x, self.y)
        self._press_start_t = time.perf_counter()
        self._release_anim_start_t = None
        user32.SetCapture(self.hwnd)
        self._render_frame()

    def _handle_mouse_move(self) -> None:
        if not self._pressed or not self._dragging or self.locked:
            return
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        dx = pt.x - self._drag_start_cursor[0]
        dy = pt.y - self._drag_start_cursor[1]
        if not self._drag_exceeded_click:
            if abs(dx) <= self.DRAG_CLICK_THRESHOLD and abs(dy) <= self.DRAG_CLICK_THRESHOLD:
                return
            self._drag_exceeded_click = True

        if self._pulling_from_dock is not None:
            tuck_dist = self._tuck_shift_distance(max(1, round(self.sprites["idle"].w * self.display_scale)))
            _, ny = self._clamp_pos(self.x, self._drag_start_pos[1] + dy)
            pulled = -dx if self._pulling_from_dock == "right" else dx
            if pulled < tuck_dist:
                if ny != self.y:
                    self.y = ny
                    user32.SetWindowPos(
                        self.hwnd, None, self.x, ny, 0, 0,
                        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
                    )
                    self._moved_dirty = True
                self._tuck_progress = min(1.0, max(0.0, 1.0 - max(0, pulled) / float(tuck_dist)))
                self._tuck_dirty = True
                return
            # Pulled past tuck distance: undock cleanly into full sleeping body without jumping
            pulled_side = self._pulling_from_dock
            excess = pulled - tuck_dist
            rem_dx = -excess if pulled_side == "right" else excess
            self._undocked_from = pulled_side
            self.dock_side = None
            self._tuck_progress = 0.0
            self._tuck_target = 0.0
            self._tuck_anim_start_t = None
            self._pulling_from_dock = None
            self._tuck_dirty = True
            self._drag_start_cursor = (pt.x - rem_dx, pt.y)
            self._drag_start_pos = (self.x, ny)
            dx = rem_dx
            dy = 0

        nx, ny = self._clamp_pos(self._drag_start_pos[0] + dx, self._drag_start_pos[1] + dy)
        if nx != self.x or ny != self.y:
            self.x, self.y = nx, ny
            user32.SetWindowPos(
                self.hwnd, None, nx, ny, 0, 0,
                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
            )
            self._moved_dirty = True
            if self._bounds is not None:
                min_x, _, max_x, _ = self._bounds
                snap_d = self.edge_snap_dist
                if self._undocked_from == "left" and nx > min_x + snap_d + 16:
                    self._undocked_from = None
                elif self._undocked_from == "right" and nx < max_x - snap_d - 16:
                    self._undocked_from = None
            if self.dock_side is not None and self._bounds is not None:
                snap_d = self.edge_snap_dist
                if self.dock_side == "left" and nx > self._bounds[0] + snap_d:
                    self.dock_side = None
                elif self.dock_side == "right" and nx < self._bounds[2] - snap_d:
                    self.dock_side = None

    def _handle_lbutton_up(self) -> None:
        if not self._pressed:
            return
        self._pressed = False
        self._pressed_settled = False
        self._dragging = False
        self._keep_flip_until_release = False
        undocked_from = self._undocked_from
        self._undocked_from = None
        user32.ReleaseCapture()

        if not self._drag_exceeded_click:
            self._pulling_from_dock = None
            self.is_awake = not self.is_awake
            self._release_anim_start_t = time.perf_counter()
            self._pending_toggle = self.is_awake
            target = 1.0 if (self.dock_side in ("left", "right") and not self.is_awake) else 0.0
            self._set_tuck_target(target, animate=True)
        else:
            if self._pulling_from_dock is not None:
                if self._tuck_progress <= 0.45:
                    self.dock_side = None
                    self._set_tuck_target(0.0, animate=True)
                else:
                    self._set_tuck_target(1.0, animate=True)
                self._pulling_from_dock = None
            elif self._bounds is not None:
                min_x, _, max_x, _ = self._bounds
                snap_d = self.edge_snap_dist
                if self.x <= min_x + snap_d and undocked_from != "left":
                    self.x = min_x
                    user32.SetWindowPos(
                        self.hwnd, None, self.x, self.y, 0, 0,
                        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
                    )
                    self.set_dock_side("left", animate=True)
                elif self.x >= max_x - snap_d and undocked_from != "right":
                    self.x = max_x
                    user32.SetWindowPos(
                        self.hwnd, None, self.x, self.y, 0, 0,
                        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
                    )
                    self.set_dock_side("right", animate=True)
                else:
                    self.set_dock_side(None, animate=True)
            else:
                self.set_dock_side(None, animate=True)

            self._cur_sx = 1.0
            self._cur_sy = 1.0
            self._tuck_dirty = True
            self._moved_dirty = True
            self._pending_drag_end = True

        self._render_frame()

    def poll_events(self) -> None:
        if self._pending_display_change:
            self._pending_display_change = False
            if self.on_display_change is not None:
                self.on_display_change()
        if self._moved_dirty:
            self._moved_dirty = False
            self.on_move(self.x, self.y, self.canvas_w, self.canvas_h)
        if self._pending_toggle is not None:
            awake = self._pending_toggle
            self._pending_toggle = None
            self.on_toggle(awake)
        if self._pending_drag_end:
            self._pending_drag_end = False
            if self.on_drag_end is not None:
                self.on_drag_end()
        if self._pending_rclick is not None:
            rx, ry = self._pending_rclick
            self._pending_rclick = None
            self.on_right_click(rx, ry)

    def sync_window_pos(self) -> bool:
        """Ensure actual Win32 HWND origin/size still matches `(self.x, self.y)`."""
        if not self.hwnd or not self.visible:
            return False
        rect = wt.RECT()
        if not user32.GetWindowRect(self.hwnd, ctypes.byref(rect)):
            return False
        rw = rect.right - rect.left
        rh = rect.bottom - rect.top
        if (rect.left, rect.top) != (self.x, self.y) or rw != self.canvas_w or rh != self.canvas_h:
            self._render_frame()
            user32.SetWindowPos(
                self.hwnd, None, self.x, self.y, self.canvas_w, self.canvas_h,
                SWP_NOZORDER | SWP_NOACTIVATE,
            )
            return True
        return False

    def set_awake(self, awake: bool, animate: bool = True) -> None:
        if self.is_awake == awake:
            return
        self.is_awake = awake
        self._pressed_settled = False
        target = 1.0 if (self.dock_side in ("left", "right") and not self.is_awake) else 0.0
        self._set_tuck_target(target, animate=animate)
        if animate:
            self._cur_sx = self.SQUASH_SX
            self._cur_sy = self.SQUASH_SY
            self._release_anim_start_t = time.perf_counter()
        self.on_toggle(self.is_awake)

    def move_to(self, x: int, y: int) -> None:
        self.x, self.y = self._clamp_pos(x, y)

    def show(self) -> None:
        if not self.visible:
            self.visible = True
            self._render_frame()
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            user32.SetWindowPos(
                self.hwnd, HWND_TOP, self.x, self.y, self.canvas_w, self.canvas_h,
                SWP_NOACTIVATE,
            )

    def hide(self) -> None:
        if self.visible:
            self.visible = False
            user32.ShowWindow(self.hwnd, SW_HIDE)

    def _compute_anim(self, now: float) -> tuple[float, float, float, float]:
        """Return (scale_x, scale_y, glow_intensity, flash_boost)."""
        breath = 0.5 + 0.5 * math.sin((now - self._start_t) * 1.8)

        if self._pressed:
            elapsed = now - self._press_start_t
            p = min(1.0, elapsed / self.PRESS_DURATION)
            if p >= 1.0:
                self._pressed_settled = True
            e = _ease_out_cubic(p)
            sx = 1.0 + (self.SQUASH_SX - 1.0) * e
            sy = 1.0 + (self.SQUASH_SY - 1.0) * e
            self._cur_sx, self._cur_sy = sx, sy
            return sx, sy, 0.85 + 0.15 * e, 0.0

        if self._release_anim_start_t is not None:
            elapsed = now - self._release_anim_start_t
            t = elapsed / self.RELEASE_DURATION
            if t >= 1.0:
                self._release_anim_start_t = None
                self._cur_sx, self._cur_sy = 1.0, 1.0
                return 1.0, 1.0, (0.72 if self.is_awake else 0.58) + 0.22 * breath, 0.0

            # Continuous damped spring from sy=0.865 -> gentle ~1.072 peak -> 1.000
            raw = math.exp(-4.2 * t) * (-0.135 * math.cos(7.5 * t) + 0.195 * math.sin(7.5 * t))
            sy = 1.0 + raw * (1.0 - t ** 4)
            sx = 1.0 / (sy ** 0.56)
            bloom = 0.90 + 0.50 * math.sin(min(1.0, t / 0.55) * math.pi)
            flash = max(0.0, 1.0 - t / 0.75) * 0.14
            self._cur_sx, self._cur_sy = sx, sy
            return sx, sy, bloom, flash

        base_glow = (0.72 if self.is_awake else 0.58) + 0.22 * breath
        return 1.0, 1.0, base_glow, 0.0

    def tick(self) -> None:
        if not self.visible:
            return
        if self._pressed and self._pressed_settled and not self._tuck_dirty and self._tuck_anim_start_t is None:
            return
        now = time.perf_counter()
        if not self.is_animating and (now - self._last_render_t) < 0.055:
            return
        self._last_render_t = now
        self._render_frame()

    def _render_frame(self) -> None:
        if self._dib_buf is None:
            return
        self._tuck_dirty = False
        now = time.perf_counter()
        tuck = self._update_tuck_anim(now)
        sx, sy, glow_strength, flash = self._compute_anim(now)

        left_idle = (
            self.dock_side == "left"
            or (self._tuck_side == "left" and tuck > 0.002)
            or self._keep_flip_until_release
        )
        if self._pressed:
            if self.is_awake:
                key = "hiss_press"
            elif left_idle:
                key = "idle_press_flip"
            else:
                key = "idle_press"
        elif self.is_awake:
            key = "hiss"
        elif left_idle:
            key = "idle_flip"
        else:
            key = "idle"
        entry = self.sprites[key]
        base_w = max(1, round(entry.w * self.display_scale))
        base_h = max(1, round(entry.h * self.display_scale))

        sw = max(1, round(base_w * sx))
        sh = max(1, round(base_h * sy))

        if sw == entry.w and sh == entry.h:
            aura_s = entry.aura_1x
            lit_s = entry.lit_1x
        else:
            interp_aura = (
                cv2.INTER_AREA
                if (entry.aura_1x.shape[1] >= sw and entry.aura_1x.shape[0] >= sh)
                else cv2.INTER_LINEAR
            )
            aura_s = cv2.resize(entry.aura_1x, (sw, sh), interpolation=interp_aura)
            interp_lit = (
                cv2.INTER_AREA
                if (entry.lit_hd.shape[1] >= sw and entry.lit_hd.shape[0] >= sh)
                else cv2.INTER_CUBIC
            )
            lit_s = cv2.resize(entry.lit_hd, (sw, sh), interpolation=interp_lit)

        # Fast premultiplied over-blend: out = lit + aura * glow * (1 - lit_alpha)
        g = np.float32(glow_strength)
        a_lit = lit_s[:, :, 3:4].astype(np.float32) * (1.0 / 255.0)
        inv_a = 1.0 - a_lit
        aura_contrib = aura_s.astype(np.float32) * (g * inv_a)
        lit_f = lit_s.astype(np.float32)
        if flash > 0.005:
            lit_f[:, :, :3] = np.minimum(lit_f[:, :, :3] * (1.0 + flash), lit_f[:, :, 3:4])

        comp = np.clip(lit_f + aura_contrib, 0.0, 255.0).astype(np.uint8)

        px_base = (self.canvas_w - sw) // 2
        bottom_pad = round(10 * self.display_scale)
        py = max(0, min(self.canvas_h - sh, self.canvas_h - bottom_pad - sh))
        side = self.dock_side or self._tuck_side
        if tuck > 0.001 and side == "right":
            px_tucked = self.canvas_w - round(sw * self._idle_split_frac)
            px = round(px_base + tuck * (px_tucked - px_base))
        elif tuck > 0.001 and side == "left":
            px_tucked = -(sw - round(sw * self._idle_split_frac))
            px = round(px_base + tuck * (px_tucked - px_base))
        else:
            px = max(0, min(self.canvas_w - sw, px_base))

        src_x0 = max(0, -px)
        dst_x0 = max(0, px)
        copy_w = min(sw - src_x0, self.canvas_w - dst_x0)
        src_y0 = max(0, -py)
        dst_y0 = max(0, py)
        copy_h = min(sh - src_y0, self.canvas_h - dst_y0)

        self._dib_buf.fill(0)
        if copy_w > 0 and copy_h > 0:
            self._dib_buf[dst_y0 : dst_y0 + copy_h, dst_x0 : dst_x0 + copy_w] = (
                comp[src_y0 : src_y0 + copy_h, src_x0 : src_x0 + copy_w]
            )

        pt_dst = POINT(self.x, self.y)
        sz = SIZE(self.canvas_w, self.canvas_h)
        pt_src = POINT(0, 0)
        user32.UpdateLayeredWindow(
            self.hwnd,
            self._screen_dc,
            ctypes.byref(pt_dst),
            ctypes.byref(sz),
            self._mem_dc,
            ctypes.byref(pt_src),
            0,
            ctypes.byref(self._blend),
            ULW_ALPHA,
        )

    def destroy(self) -> None:
        try:
            winmm.timeEndPeriod(1)
        except Exception:
            pass
        self._free_dib_surface()
        if self._screen_dc:
            user32.ReleaseDC(None, self._screen_dc)
            self._screen_dc = None
        if getattr(self, "hwnd", None):
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
