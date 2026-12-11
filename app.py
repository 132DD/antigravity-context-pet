"""Main controller for the Antigravity floating context pet & monitor."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import faulthandler
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from typing import Optional

from context_reader import ContextReader, ConversationStats, DEFAULT_LIMIT
from monitor_panel import MonitorPanel
from pet_window import PetWindow
from prepare_assets import ASSETS_DIR, build_assets

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "widget.log"
PREV_LOG_PATH = BASE_DIR / "widget.prev.log"
PID_PATH = BASE_DIR / "widget.pid"
SUPERVISOR_PID_PATH = BASE_DIR / "supervisor.pid"
SUPERVISOR_LOG_PATH = BASE_DIR / "supervisor.log"


def dlog(msg: str) -> None:
    try:
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"{msg}\n")
    except OSError:
        pass

kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD
)
GW_HWNDPREV = 3
GW_OWNER = 4
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
MONITOR_DEFAULTTONEAREST = 2
EVENT_SYSTEM_MOVESIZESTART = 0x000A
EVENT_SYSTEM_MOVESIZEEND = 0x000B
EVENT_SYSTEM_MINIMIZESTART = 0x0016
EVENT_SYSTEM_MINIMIZEEND = 0x0017
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
WINEVENT_OUTOFCONTEXT = 0x0000
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wt.BOOL
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wt.DWORD
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
kernel32.TerminateProcess.restype = wt.BOOL
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.WaitForSingleObject.restype = wt.DWORD
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL

user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.IsIconic.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL
user32.IsWindow.argtypes = [wt.HWND]
user32.IsWindow.restype = wt.BOOL
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWinEventHook.argtypes = [
    wt.DWORD, wt.DWORD, wt.HMODULE, WINEVENTPROC, wt.DWORD, wt.DWORD, wt.DWORD
]
user32.SetWinEventHook.restype = wt.HANDLE
user32.UnhookWinEvent.argtypes = [wt.HANDLE]
user32.UnhookWinEvent.restype = wt.BOOL
user32.BeginDeferWindowPos.argtypes = [ctypes.c_int]
user32.BeginDeferWindowPos.restype = wt.HANDLE
user32.DeferWindowPos.argtypes = [
    wt.HANDLE, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
]
user32.DeferWindowPos.restype = wt.HANDLE
user32.EndDeferWindowPos.argtypes = [wt.HANDLE]
user32.EndDeferWindowPos.restype = wt.BOOL
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.MonitorFromWindow.restype = wt.HMONITOR
user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wt.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, wt.LPVOID, wt.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long


def get_window_height_scale(hwnd: Optional[int], ag_rect: tuple[int, int, int, int]) -> float:
    """Return proportional sprite scale `[0.30, 1.0]` from Antigravity height vs monitor work-area height."""
    work_h = 0
    if hwnd:
        hmon = user32.MonitorFromWindow(wt.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                work_h = mi.rcWork.bottom - mi.rcWork.top
    if work_h <= 0:
        work_h = max(300, user32.GetSystemMetrics(1))
    ag_h = max(1, ag_rect[3] - ag_rect[1])
    ratio = ag_h / float(work_h)
    if ratio >= 0.96:
        return 1.0
    return min(1.0, max(0.30, ratio))


def get_window_visible_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Return visible window bounds excluding invisible Windows 11 drop-shadow borders."""
    rect = wt.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        wt.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
    )
    if hr == 0 and (rect.right - rect.left) >= 300 and (rect.bottom - rect.top) >= 200:
        return (rect.left, rect.top, rect.right, rect.bottom)
    user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(rect))
    return (rect.left, rect.top, rect.right, rect.bottom)


def get_antigravity_pids() -> set[int]:
    """Return all active Antigravity.exe process IDs without spawning a subprocess."""
    pids: set[int] = set()
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE or not snap:
        return pids
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(pe)):
            return pids
        while True:
            if pe.szExeFile.lower() == "antigravity.exe":
                pids.add(int(pe.th32ProcessID))
            if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                break
        return pids
    finally:
        kernel32.CloseHandle(snap)


def _is_valid_antigravity_window(hwnd: int) -> Optional[tuple[int, bool]]:
    """Return `(area, is_iconic)` if `hwnd` is a primary visible non-cloaked Antigravity window."""
    if not user32.IsWindowVisible(hwnd):
        return None
    cloaked = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
    if cloaked.value != 0:
        return None
    ex_style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    if ex_style & WS_EX_TOOLWINDOW:
        return None
    if user32.GetWindow(wt.HWND(hwnd), GW_OWNER):
        return None
    if user32.GetWindowTextLengthW(hwnd) <= 0:
        return None

    iconic = bool(user32.IsIconic(hwnd))
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if not iconic and (w < 360 or h < 260):
        return None
    return (max(0, w * h), iconic)


def find_antigravity_windows(
    pids: set[int],
) -> tuple[Optional[int], set[int]]:
    """Return (primary_hwnd, all_valid_ag_hwnds)."""
    if not pids:
        return None, set()

    fg_hwnd = user32.GetForegroundWindow()
    candidates: list[tuple[int, int, bool]] = []  # (hwnd, area, is_iconic)
    all_hwnds: set[int] = set()

    def _cb(hwnd: int, _lparam: int) -> bool:
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        info = _is_valid_antigravity_window(hwnd)
        if info is None:
            return True
        area, iconic = info
        all_hwnds.add(hwnd)
        candidates.append((hwnd, area, iconic))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if not candidates:
        return None, all_hwnds

    # Prefer foreground Antigravity window if active
    for hwnd, _area, iconic in candidates:
        if hwnd == fg_hwnd and not iconic:
            return hwnd, all_hwnds

    # Next prefer largest restored Antigravity window
    restored = [c for c in candidates if not c[2]]
    if restored:
        restored.sort(key=lambda c: c[1], reverse=True)
        return restored[0][0], all_hwnds

    # All Antigravity windows are currently minimized
    return candidates[0][0], all_hwnds


def is_window_above(target_hwnd: int, base_hwnd: int) -> bool:
    """Return True if `target_hwnd` is higher in Win32 Z-order than `base_hwnd`."""
    cur = user32.GetWindow(base_hwnd, GW_HWNDPREV)
    visited: set[int] = set()
    steps = 0
    while cur and steps < 250:
        steps += 1
        if cur == target_hwnd:
            return True
        if cur in visited:
            break
        visited.add(cur)
        cur = user32.GetWindow(cur, GW_HWNDPREV)
    return False


def find_covering_window_above(
    ag_hwnd: int,
    ag_pids: set[int],
    own_hwnds: set[int],
    target_rects: list[tuple[int, int, int, int]],
) -> Optional[int]:
    """Return topmost visible non-cloaked 3rd-party window above `ag_hwnd` overlapping `target_rects`."""
    cur = user32.GetWindow(ag_hwnd, GW_HWNDPREV)
    visited: set[int] = set()
    steps = 0
    cls_buf = ctypes.create_unicode_buffer(128)
    ignored_classes = {
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "Progman",
        "WorkerW",
        "Windows.UI.Core.CoreWindow",
    }

    while cur and steps < 200:
        steps += 1
        if cur in visited:
            break
        visited.add(cur)

        if cur not in own_hwnds and user32.IsWindowVisible(cur) and not user32.IsIconic(cur):
            cloaked = ctypes.c_int(0)
            dwmapi.DwmGetWindowAttribute(cur, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
            if cloaked.value == 0:
                ex_style = user32.GetWindowLongPtrW(cur, GWL_EXSTYLE)
                if not (ex_style & WS_EX_TOOLWINDOW) and user32.GetWindowTextLengthW(cur) > 0:
                    pid = wt.DWORD()
                    user32.GetWindowThreadProcessId(cur, ctypes.byref(pid))
                    if pid.value not in ag_pids:
                        user32.GetClassNameW(cur, cls_buf, 128)
                        if cls_buf.value not in ignored_classes:
                            r = wt.RECT()
                            user32.GetWindowRect(cur, ctypes.byref(r))
                            if (r.right - r.left) >= 80 and (r.bottom - r.top) >= 80:
                                for tx0, ty0, tx1, ty1 in target_rects:
                                    if r.left < tx1 and r.right > tx0 and r.top < ty1 and r.bottom > ty0:
                                        return cur

        cur = user32.GetWindow(cur, GW_HWNDPREV)
    return None


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "context_limit": DEFAULT_LIMIT,
        "sprite_size": 280,
        "rel_right": None,
        "rel_bottom": None,
    }


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


class ContextPetApp:
    def __init__(self, watch_mode: bool = False) -> None:
        self.watch_mode = watch_mode
        self.cfg = load_config()
        self.reader = ContextReader()

        self._pending_panel_job: Optional[str] = None
        self._paused_until_restart = False
        self._last_ag_alive = False

        self._ag_pids: set[int] = set()
        self._ag_hwnd: Optional[int] = None
        self._ag_all_hwnds: set[int] = set()
        self._ag_rect: Optional[tuple[int, int, int, int]] = None
        self._last_cover_hwnd: Optional[int] = -1
        self._scan_tick_count = 0
        self._win_hook_sys = None
        self._win_hook_loc = None
        self._win_hook_hwnd: Optional[int] = None
        self._win_hook_cb = None
        self._ag_moving = False
        self._pending_tk_snap = False
        self._pending_sync_rescan = False
        self._in_anim_tick = False
        self._last_conv_id: Optional[str] = None
        self._latest_stats: Optional[ConversationStats] = None
        self._pending_stats: Optional[ConversationStats] = None
        self._stats_lock = threading.Lock()
        self._stats_wake_ev = threading.Event()
        self._stats_stop_ev = threading.Event()
        self._ag_alive_flag = False
        self._panel_visible_flag = False

        # Ensure assets exist at configured size (including press expressions and HD supersampled masters)
        sprite_size = int(self.cfg.get("sprite_size", 280))
        idle_png = ASSETS_DIR / "idle.png"
        idle_press_png = ASSETS_DIR / "idle_press.png"
        hiss_png = ASSETS_DIR / "hiss.png"
        hiss_press_png = ASSETS_DIR / "hiss_press.png"
        if not all(
            p.exists()
            for p in (
                idle_png,
                idle_press_png,
                hiss_png,
                hiss_press_png,
                ASSETS_DIR / "idle_hd.png",
                ASSETS_DIR / "idle_press_hd.png",
                ASSETS_DIR / "hiss_hd.png",
                ASSETS_DIR / "hiss_press_hd.png",
            )
        ):
            build_assets(target_max_dim=sprite_size)

        self.root = tk.Tk()
        self.root.withdraw()

        self.panel = MonitorPanel(
            root=self.root,
            context_limit=int(self.cfg.get("context_limit", DEFAULT_LIMIT)),
            on_limit_change=self._on_limit_change,
            on_collapse=self._on_collapse,
            on_drag_delta=self._on_panel_drag_delta,
        )

        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        self.pet = PetWindow(
            idle_path=idle_png,
            hiss_path=hiss_png,
            on_toggle=self._on_pet_toggle,
            on_move=self._on_pet_move,
            on_right_click=self._on_pet_right_click,
            start_x=max(20, sw - 280),
            start_y=max(20, sh - 260),
            on_drag_end=self._on_pet_drag_end,
            idle_press_path=idle_press_png,
            hiss_press_path=hiss_press_png,
            on_display_change=self._on_display_change,
        )

        self._menu = tk.Menu(self.root, tearoff=0)
        self._menu.add_command(label="打开 / 收起监视窗口", command=self._menu_toggle)
        self._locked_var = tk.BooleanVar(value=bool(self.cfg.get("locked", False)))
        self.pet.locked = self._locked_var.get()
        self._menu.add_checkbutton(
            label="锁定位置（防误拖）",
            variable=self._locked_var,
            command=self._menu_toggle_lock,
        )

        size_menu = tk.Menu(self._menu, tearoff=0)
        size_menu.add_command(label="小号 (160px)", command=lambda: self._change_sprite_size(160))
        size_menu.add_command(label="标准 (236px)", command=lambda: self._change_sprite_size(236))
        size_menu.add_command(label="大号 (280px · 默认)", command=lambda: self._change_sprite_size(280))
        size_menu.add_command(label="超大号 (320px)", command=lambda: self._change_sprite_size(320))
        self._menu.add_cascade(label="调整立绘大小", menu=size_menu)

        self._menu.add_command(label="重新生成并加载立绘", command=self._menu_reload_assets)
        self._menu.add_separator()
        self._menu.add_command(label="暂时隐藏（下次打开反重力恢复）", command=self._menu_pause)
        self._menu.add_command(label="完全退出挂件", command=self.quit)

        self._anim_job: Optional[str] = None
        self._stats_thread = threading.Thread(
            target=self._stats_worker_loop, name="ContextStatsWorker", daemon=True
        )
        self._stats_thread.start()
        self._sync_antigravity_window(force_rescan=True)
        self._window_sync_tick()
        self._anim_tick()
        self._stats_tick()

    def _compute_pet_bounds(self, ag_rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        l, t, r, b = ag_rect
        min_x = l
        max_x = max(min_x, r - self.pet.canvas_w)
        min_y = t + 28
        max_y = max(min_y, b - self.pet.canvas_h + 6)
        return (min_x, min_y, max_x, max_y)

    def _normalize_rel_offsets(self, ag_rect: tuple[int, int, int, int]) -> tuple[int, int]:
        """Convert current `(pet.x, pet.y)` inside `ag_rect` to 1x-normalized `(rel_right, rel_bottom)`."""
        _, _, r, b = ag_rect
        scale = max(0.1, self.pet.display_scale)
        rel_r_1x = self.pet.base_canvas_w + round((r - self.pet.x - self.pet.canvas_w) / scale)
        rel_b_1x = self.pet.base_canvas_h + round((b - self.pet.y - self.pet.canvas_h) / scale)
        return (rel_r_1x, rel_b_1x)

    def _apply_rel_pos_in_rect(
        self,
        ag_rect: tuple[int, int, int, int],
        apply_pos: bool = True,
        persist_clamped: bool = False,
    ) -> None:
        _, _, r, b = ag_rect
        bounds = self._compute_pet_bounds(ag_rect)
        min_x, _, max_x, _ = bounds
        self.pet.set_bounds(*bounds, apply_pos=apply_pos)

        scale = self.pet.display_scale
        rel_r = self.cfg.get("rel_right")
        rel_b = self.cfg.get("rel_bottom")

        if "dock_side" not in self.cfg:
            if rel_r is None:
                dock_side = "right"
            else:
                cand_x = r - self.pet.canvas_w - round((int(rel_r) - self.pet.base_canvas_w) * scale)
                snap_d = self.pet.edge_snap_dist
                if cand_x <= min_x + snap_d:
                    dock_side = "left"
                elif cand_x >= max_x - snap_d:
                    dock_side = "right"
                else:
                    dock_side = None
            self.cfg["dock_side"] = dock_side
        else:
            dock_side = self.cfg.get("dock_side")

        if dock_side == "left":
            target_x = min_x
        elif dock_side == "right":
            target_x = max_x
        elif rel_r is not None:
            target_x = r - self.pet.canvas_w - round((int(rel_r) - self.pet.base_canvas_w) * scale)
        else:
            target_x = max_x

        if rel_b is not None:
            target_y = b - self.pet.canvas_h - round((int(rel_b) - self.pet.base_canvas_h) * scale)
        else:
            target_y = b - self.pet.canvas_h + round(2 * scale)

        self.pet.move_to(target_x, target_y)
        if not self.pet._dragging and self.pet.dock_side != dock_side:
            self.pet.set_dock_side(dock_side, animate=False)
        rel_r_1x, rel_b_1x = self._normalize_rel_offsets(ag_rect)
        if persist_clamped or rel_r is None or dock_side in ("left", "right"):
            self.cfg["rel_right"] = rel_r_1x
        if persist_clamped or rel_b is None:
            self.cfg["rel_bottom"] = rel_b_1x

    def _uninstall_win_hook(self) -> None:
        if self._win_hook_sys:
            user32.UnhookWinEvent(self._win_hook_sys)
            self._win_hook_sys = None
        if self._win_hook_loc:
            user32.UnhookWinEvent(self._win_hook_loc)
            self._win_hook_loc = None
        self._win_hook_hwnd = None

    def _ensure_win_hook(self, ag_hwnd: int) -> None:
        if (self._win_hook_sys or self._win_hook_loc) and self._win_hook_hwnd == ag_hwnd:
            return
        self._uninstall_win_hook()
        pid = wt.DWORD()
        tid = user32.GetWindowThreadProcessId(ag_hwnd, ctypes.byref(pid))
        if not tid or not pid.value:
            return

        def _hook_cb(hook, event, hwnd, id_obj, id_child, ev_tid, ev_time) -> None:
            # IMPORTANT: Never call any Tkinter methods inside WINEVENTPROC!
            # Doing so re-enters Tcl's C event loop inside DispatchMessage and can panic/abort.
            if hwnd != self._ag_hwnd or id_obj != 0 or id_child != 0:
                return
            if event == EVENT_SYSTEM_MOVESIZESTART:
                self._ag_moving = True
            elif event == EVENT_SYSTEM_MOVESIZEEND:
                self._ag_moving = False
                self._pending_tk_snap = True
                self._snap_win32_only()
            elif event in (EVENT_SYSTEM_MINIMIZESTART, EVENT_SYSTEM_MINIMIZEEND):
                self._pending_sync_rescan = True
            elif event == EVENT_OBJECT_LOCATIONCHANGE:
                self._snap_win32_only()

        self._win_hook_cb = WINEVENTPROC(_hook_cb)
        self._win_hook_sys = user32.SetWinEventHook(
            EVENT_SYSTEM_MOVESIZESTART,
            EVENT_SYSTEM_MINIMIZEEND,
            None,
            self._win_hook_cb,
            pid.value,
            tid,
            WINEVENT_OUTOFCONTEXT,
        )
        self._win_hook_loc = user32.SetWinEventHook(
            EVENT_OBJECT_LOCATIONCHANGE,
            EVENT_OBJECT_LOCATIONCHANGE,
            None,
            self._win_hook_cb,
            pid.value,
            tid,
            WINEVENT_OUTOFCONTEXT,
        )
        if self._win_hook_sys or self._win_hook_loc:
            self._win_hook_hwnd = ag_hwnd

    def _snap_win32_only(self) -> Optional[tuple[int, int, int, int]]:
        """Pure Win32 atomic DeferWindowPos snap (safe inside WINEVENTPROC, zero Tkinter calls)."""
        if not self._ag_hwnd or not user32.IsWindow(self._ag_hwnd):
            self._pending_sync_rescan = True
            return None
        if user32.IsIconic(self._ag_hwnd) or not user32.IsWindowVisible(self._ag_hwnd):
            self._pending_sync_rescan = True
            return None

        new_rect = get_window_visible_rect(self._ag_hwnd)
        if (new_rect[2] - new_rect[0]) < 300 or (new_rect[3] - new_rect[1]) < 200:
            self._pending_sync_rescan = True
            return None

        if self._ag_rect == new_rect:
            return new_rect

        target_scale = get_window_height_scale(self._ag_hwnd, new_rect)
        scale_changed = self.pet.set_display_scale(target_scale, render=False)

        self._ag_rect = new_rect
        self._apply_rel_pos_in_rect(new_rect, apply_pos=False)
        if scale_changed and self.pet.visible:
            self.pet._render_frame()

        count = (1 if self.pet.visible else 0) + (1 if self.panel.visible else 0)
        if count > 0:
            hdwp = user32.BeginDeferWindowPos(count)
            pos_flags = SWP_NOZORDER | SWP_NOACTIVATE
            if hdwp:
                if self.pet.visible:
                    pet_flags = pos_flags if scale_changed else (SWP_NOSIZE | pos_flags)
                    hdwp = user32.DeferWindowPos(
                        hdwp,
                        self.pet.hwnd,
                        None,
                        self.pet.x,
                        self.pet.y,
                        self.pet.canvas_w if scale_changed else 0,
                        self.pet.canvas_h if scale_changed else 0,
                        pet_flags,
                    )
                if self.panel.visible and hdwp:
                    px, py, _pw, _ph = self.panel.compute_dock_rect(
                        self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=new_rect
                    )
                    hdwp = user32.DeferWindowPos(hdwp, self.panel.hwnd, None, px, py, 0, 0, SWP_NOSIZE | pos_flags)
                if hdwp:
                    user32.EndDeferWindowPos(hdwp)

        if self.pet.visible and not is_window_above(self.pet.hwnd, self._ag_hwnd):
            self.pet.place_above(self._ag_hwnd)
        if self.panel.visible and not is_window_above(self.panel.hwnd, self._ag_hwnd):
            self.panel.place_above(self._ag_hwnd)
        return new_rect

    def _snap_to_antigravity_rect(self, sync_tk: bool = False) -> None:
        """Main-thread snap including Tkinter geometry/hide updates."""
        if not self._ag_hwnd or not user32.IsWindow(self._ag_hwnd):
            return
        if user32.IsIconic(self._ag_hwnd) or not user32.IsWindowVisible(self._ag_hwnd):
            self._hide_all()
            return

        new_rect = self._snap_win32_only()
        if new_rect is None:
            return

        if sync_tk and self.panel.visible:
            self.panel.dock_near_pet(
                self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=new_rect
            )

    def _sync_antigravity_window(self, force_rescan: bool = False) -> None:
        self._scan_tick_count += 1
        scan_period = 4 if self._ag_hwnd is None else 12
        if force_rescan or (self._scan_tick_count % scan_period == 0) or (
            self._ag_hwnd is not None
            and (not user32.IsWindow(self._ag_hwnd) or not user32.IsWindowVisible(self._ag_hwnd))
        ):
            self._ag_pids = get_antigravity_pids()
            self._ag_hwnd, self._ag_all_hwnds = find_antigravity_windows(self._ag_pids)
            if force_rescan:
                dlog(f"scan: pids={len(self._ag_pids)} ag_hwnd={self._ag_hwnd} all={len(self._ag_all_hwnds)}")

        ag_alive = bool(self._ag_pids)
        self._ag_alive_flag = ag_alive
        if ag_alive and not self._last_ag_alive:
            self._paused_until_restart = False
            self._stats_wake_ev.set()
        self._last_ag_alive = ag_alive

        if self.watch_mode and not ag_alive:
            if self.pet.visible:
                dlog("hide: ag_alive=False")
            self._uninstall_win_hook()
            self._ag_moving = False
            self._ag_rect = None
            self._hide_all()
            return

        if self._paused_until_restart:
            self._hide_all()
            return

        if self._ag_hwnd and user32.IsWindow(self._ag_hwnd):
            self._ensure_win_hook(self._ag_hwnd)
            iconic = bool(user32.IsIconic(self._ag_hwnd))
            if iconic or not user32.IsWindowVisible(self._ag_hwnd):
                if self.pet.visible:
                    dlog(f"hide: iconic={iconic} visible={user32.IsWindowVisible(self._ag_hwnd)}")
                # Antigravity minimized -> hide pet & monitor immediately
                self._hide_all()
                return

            new_rect = get_window_visible_rect(self._ag_hwnd)
            w = new_rect[2] - new_rect[0]
            h = new_rect[3] - new_rect[1]
            if w < 300 or h < 200:
                if self.pet.visible:
                    dlog(f"hide: rect too small {new_rect}")
                self._hide_all()
                return

            if self._ag_rect != new_rect:
                self._snap_to_antigravity_rect(sync_tk=True)
                if not self._ag_moving:
                    dlog(f"rect: {new_rect} -> pet=({self.pet.x},{self.pet.y}) dock={self.pet.dock_side}")
            elif self.pet.visible and self.pet.sync_window_pos():
                dlog(f"hwnd_drift_fixed: pet=({self.pet.x},{self.pet.y}) rect={new_rect}")
                if self.panel.visible:
                    self.panel.dock_near_pet(
                        self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=new_rect
                    )

            # Sync active Antigravity window if foreground switched to another primary Antigravity window
            fg = user32.GetForegroundWindow()
            fg_pid = wt.DWORD()
            if fg:
                user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
            if fg_pid.value in self._ag_pids and fg != self._ag_hwnd:
                info = _is_valid_antigravity_window(fg)
                if info is not None and not info[1]:
                    self._ag_hwnd = fg
                    self._ag_all_hwnds.add(fg)
                    self._ensure_win_hook(fg)
                    self._snap_to_antigravity_rect(sync_tk=True)
                    self._stats_wake_ev.set()

            # Keep pet & panel cleanly in the normal Z-order slot directly above Antigravity:
            # - They always stay on the Antigravity page (never vanish when another window opens!)
            # - Third-party windows opened in front naturally sit above them without being blocked
            # - Minimizing a third-party window reveals them immediately right above Antigravity
            ag_focused = fg in self._ag_all_hwnds or fg in (self.pet.hwnd, self.panel.hwnd)
            if not self.pet.visible:
                self.pet.show()
                self.pet.place_above(self._ag_hwnd, allow_top_fallback=ag_focused)
            elif not is_window_above(self.pet.hwnd, self._ag_hwnd):
                self.pet.place_above(self._ag_hwnd, allow_top_fallback=ag_focused)

            if self.pet.is_awake:
                if not self.panel.visible:
                    self._open_panel_now()
                if self.panel.visible and not is_window_above(self.panel.hwnd, self._ag_hwnd):
                    self.panel.place_above(self._ag_hwnd, allow_top_fallback=ag_focused)
        else:
            # No Antigravity GUI window found yet
            self._uninstall_win_hook()
            self._ag_moving = False
            self._ag_rect = None
            if self.watch_mode:
                self._hide_all()
            elif not self.pet.visible:
                self.pet.show()

    def _hide_all(self) -> None:
        if self._pending_panel_job is not None:
            self.root.after_cancel(self._pending_panel_job)
            self._pending_panel_job = None
        if self.panel.visible:
            self.panel.hide()
        self._panel_visible_flag = False
        if self.pet.visible:
            self.pet.hide()

    def _save_rel_pos(self) -> None:
        changed = False
        if self._ag_rect is not None:
            rel_r_1x, rel_b_1x = self._normalize_rel_offsets(self._ag_rect)
            if self.cfg.get("rel_right") != rel_r_1x or self.cfg.get("rel_bottom") != rel_b_1x:
                self.cfg["rel_right"] = rel_r_1x
                self.cfg["rel_bottom"] = rel_b_1x
                changed = True
        if self.cfg.get("dock_side") != self.pet.dock_side:
            self.cfg["dock_side"] = self.pet.dock_side
            changed = True
        if changed:
            save_config(self.cfg)

    def _on_pet_drag_end(self) -> None:
        if self.panel.visible:
            self.panel.dock_near_pet(
                self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=self._ag_rect
            )
        self._save_rel_pos()

    def _on_pet_toggle(self, is_awake: bool) -> None:
        dlog(f"toggle: is_awake={is_awake}")
        if self._pending_panel_job is not None:
            self.root.after_cancel(self._pending_panel_job)
            self._pending_panel_job = None

        if not self._in_anim_tick:
            if self._anim_job is not None:
                self.root.after_cancel(self._anim_job)
                self._anim_job = None
            self._anim_tick()

        if is_awake:
            # Open monitor panel immediately from pre-warmed stats (zero blocking I/O on click)
            self._open_panel_now()
            self._stats_wake_ev.set()
        else:
            self._panel_visible_flag = False
            self.panel.hide()

        self._save_rel_pos()

    def _consume_pending_stats(self) -> Optional[ConversationStats]:
        with self._stats_lock:
            if self._pending_stats is not None:
                self._latest_stats = self._pending_stats
                self._pending_stats = None
        return self._latest_stats

    def _open_panel_now(self) -> None:
        self._pending_panel_job = None
        dlog(f"open_panel_now: visible={self.pet.visible} awake={self.pet.is_awake}")
        if self.pet.visible and self.pet.is_awake:
            self._panel_visible_flag = True
            stats = self._consume_pending_stats()
            if stats is not None:
                if self._last_conv_id != stats.conversation_id:
                    self._last_conv_id = stats.conversation_id
                    dlog(f"conv: {stats.conversation_id[:8]} {stats.title}")
                self.panel.update_stats(stats)
            else:
                self._stats_wake_ev.set()
            self.panel.show_near(
                self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=self._ag_rect
            )
            if self._ag_hwnd and user32.IsWindow(self._ag_hwnd):
                self.panel.place_above(self._ag_hwnd)

    def _on_pet_move(self, x: int, y: int, w: int, h: int) -> None:
        if self._ag_rect is not None:
            rel_r_1x, rel_b_1x = self._normalize_rel_offsets(self._ag_rect)
            self.cfg["rel_right"] = rel_r_1x
            self.cfg["rel_bottom"] = rel_b_1x
        if self.panel.visible:
            self.panel.dock_near_pet(x, y, w, h, bounds=self._ag_rect)

    def _on_panel_drag_delta(self, dx: int, dy: int) -> None:
        self.pet.move_to(self.pet.x + dx, self.pet.y + dy)
        if self._ag_rect is not None:
            min_x, _, max_x, _ = self._compute_pet_bounds(self._ag_rect)
            snap_d = self.pet.edge_snap_dist
            if self.pet.x <= min_x + snap_d:
                self.pet.move_to(min_x, self.pet.y)
                self.pet.set_dock_side("left", animate=False)
            elif self.pet.x >= max_x - snap_d:
                self.pet.move_to(max_x, self.pet.y)
                self.pet.set_dock_side("right", animate=False)
            else:
                self.pet.set_dock_side(None, animate=False)
        self.pet._render_frame()
        if self.panel.visible:
            self.panel.dock_near_pet(
                self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=self._ag_rect
            )
        self._save_rel_pos()

    def _on_limit_change(self, new_limit: int) -> None:
        self.cfg["context_limit"] = new_limit
        save_config(self.cfg)

    def _on_collapse(self) -> None:
        self.pet.set_awake(False, animate=True)

    def _on_pet_right_click(self, sx: int, sy: int) -> None:
        try:
            self._menu.tk_popup(sx, sy)
        finally:
            self._menu.grab_release()

    def _menu_toggle(self) -> None:
        self.pet.set_awake(not self.pet.is_awake, animate=True)

    def _menu_toggle_lock(self) -> None:
        locked = bool(self._locked_var.get())
        self.pet.locked = locked
        self.cfg["locked"] = locked
        save_config(self.cfg)

    def _on_display_change(self) -> None:
        dlog("display_change: forcing full window resync")
        self._ag_rect = None
        self._sync_antigravity_window(force_rescan=True)
        if self.pet.visible:
            self.pet._render_frame()
            self.pet.sync_window_pos()
            if self.panel.visible and self._ag_rect is not None:
                self.panel.dock_near_pet(
                    self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=self._ag_rect
                )

    def _change_sprite_size(self, size: int) -> None:
        self.cfg["sprite_size"] = size
        build_assets(target_max_dim=size)
        self.pet.reload_sprites()
        if self._ag_rect is not None:
            self._apply_rel_pos_in_rect(self._ag_rect, persist_clamped=True)
            self.pet._render_frame()
            if self.panel.visible:
                self.panel.dock_near_pet(
                    self.pet.x, self.pet.y, self.pet.canvas_w, self.pet.canvas_h, bounds=self._ag_rect
                )
        save_config(self.cfg)

    def _menu_reload_assets(self) -> None:
        build_assets(target_max_dim=int(self.cfg.get("sprite_size", 280)))
        self.pet.reload_sprites()

    def _menu_pause(self) -> None:
        self._paused_until_restart = True
        self._hide_all()

    def _window_sync_tick(self) -> None:
        if not self.pet.is_animating:
            self._sync_antigravity_window()
        self.root.after(70, self._window_sync_tick)

    def _anim_tick(self) -> None:
        self._anim_job = None
        self._in_anim_tick = True
        try:
            if self._pending_sync_rescan:
                self._pending_sync_rescan = False
                self._sync_antigravity_window()
            if self._pending_tk_snap:
                self._pending_tk_snap = False
                self._snap_to_antigravity_rect(sync_tk=True)
            self.pet.poll_events()
            self.pet.tick()
            if self._ag_moving:
                self._snap_win32_only()
        finally:
            self._in_anim_tick = False
        delay_ms = 4 if (self.pet.is_animating or self.pet._pressed or self._ag_moving) else 32
        self._anim_job = self.root.after(delay_ms, self._anim_tick)

    def _stats_worker_loop(self) -> None:
        while not self._stats_stop_ev.is_set():
            active = self._ag_alive_flag or self._panel_visible_flag or (not self.watch_mode)
            if active:
                try:
                    stats = self.reader.get_active_stats()
                    with self._stats_lock:
                        self._pending_stats = stats
                except Exception as exc:
                    dlog(f"stats_worker err: {exc!r}")
                interval = 0.15 if self._panel_visible_flag else 0.30
            else:
                interval = 1.0
            self._stats_wake_ev.wait(interval)
            self._stats_wake_ev.clear()

    def _stats_tick(self) -> None:
        stats = self._consume_pending_stats()
        if stats is not None:
            if self._last_conv_id != stats.conversation_id:
                self._last_conv_id = stats.conversation_id
                dlog(f"conv: {stats.conversation_id[:8]} {stats.title}")
            if not self.pet.is_animating:
                self.panel.update_stats(stats)
        elif self._latest_stats is not None and not self.pet.is_animating:
            self.panel.update_stats(self._latest_stats)
        self.root.after(100, self._stats_tick)

    def quit(self) -> None:
        self._stats_stop_ev.set()
        self._stats_wake_ev.set()
        self._uninstall_win_hook()
        self._save_rel_pos()
        self._hide_all()
        self.pet.destroy()
        self.root.quit()

    def run(self) -> None:
        self.root.mainloop()


def _terminate_pid_file(pid_path: Path) -> None:
    """Cleanly stop any older running Python process recorded in `pid_path`."""
    if not pid_path.exists():
        return
    try:
        old_pid = int(pid_path.read_text(encoding="utf-8").strip())
    except Exception:
        return
    if old_pid <= 0 or old_pid == os.getpid():
        return
    PROCESS_TERMINATE = 0x0001
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    SYNCHRONIZE = 0x00100000
    h = kernel32.OpenProcess(
        PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, old_pid
    )
    if h:
        try:
            buf = ctypes.create_unicode_buffer(512)
            sz = wt.DWORD(512)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
                exe_name = Path(buf.value).name.lower()
                if exe_name in ("python.exe", "pythonw.exe"):
                    kernel32.TerminateProcess(h, 0)
                    kernel32.WaitForSingleObject(h, 1500)
        finally:
            kernel32.CloseHandle(h)


def _terminate_previous_instance() -> None:
    """Stop any older supervisor first (so it cannot respawn), then the widget."""
    _terminate_pid_file(SUPERVISOR_PID_PATH)
    _terminate_pid_file(PID_PATH)


def acquire_single_instance(mutex_name: str = "Local\\AntigravityContextPetSingleton") -> bool:
    """Prevent duplicate background watcher instances."""
    handle = kernel32.CreateMutexW(None, False, mutex_name)
    last_err = kernel32.GetLastError()
    if last_err == 183:
        return False
    globals().setdefault("_MUTEX_HANDLES", []).append(handle)
    return True


def _slog(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with SUPERVISOR_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except OSError:
        pass


def run_supervisor(no_replace: bool = False) -> None:
    """Keep `app.py --watch` alive across unexpected crashes while respecting clean quit."""
    if not no_replace:
        _terminate_previous_instance()

    if not acquire_single_instance("Local\\AntigravityContextPetSupervisorSingleton"):
        return

    try:
        SUPERVISOR_PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass

    _slog("=== supervisor start ===")
    backoff = 1.5
    create_no_window = 0x08000000
    cmd = [sys.executable, str(BASE_DIR / "app.py"), "--watch", "--no-replace"]

    while True:
        started = time.monotonic()
        try:
            proc = subprocess.Popen(cmd, cwd=str(BASE_DIR), creationflags=create_no_window)
            rc = proc.wait()
        except Exception as exc:
            _slog(f"spawn failed: {exc!r}")
            time.sleep(5.0)
            continue

        elapsed = time.monotonic() - started
        if rc == 0:
            _slog("child exited cleanly (rc=0); supervisor stopping")
            break

        _slog(f"child exited unexpectedly rc={rc:#x} after {elapsed:.1f}s; restarting in {backoff:.1f}s")
        time.sleep(backoff)
        backoff = 1.5 if elapsed > 30.0 else min(30.0, backoff * 2.0)


def enable_dpi_awareness() -> None:
    """Use Per-Monitor v2 DPI awareness so display/scaling switches match Electron physical rects."""
    try:
        fn = getattr(user32, "SetProcessDpiAwarenessContext", None)
        if fn is not None:
            fn.argtypes = [ctypes.c_void_p]
            fn.restype = wt.BOOL
            if fn(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
                return
    except Exception:
        pass
    try:
        shcore = ctypes.windll.shcore
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        if shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def main() -> None:
    enable_dpi_awareness()

    parser = argparse.ArgumentParser(description="Antigravity floating context pet")
    parser.add_argument("--watch", action="store_true", help="Watch Antigravity.exe and auto-show/hide")
    parser.add_argument("--supervisor", action="store_true", help="Auto-restart --watch on unexpected exit")
    parser.add_argument("--no-replace", action="store_true", help="Do not replace existing instance")
    args = parser.parse_args()

    if args.supervisor:
        run_supervisor(no_replace=args.no_replace)
        return

    if not args.no_replace:
        _terminate_previous_instance()

    if not acquire_single_instance():
        return

    try:
        PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass

    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 0:
            LOG_PATH.replace(PREV_LOG_PATH)
    except OSError:
        pass

    LOG_PATH.write_text(f"=== start watch={args.watch} pid={os.getpid()} ===\n", encoding="utf-8")
    fault_f = LOG_PATH.open("a", encoding="utf-8")
    faulthandler.enable(file=fault_f)

    try:
        app = ContextPetApp(watch_mode=args.watch)
        def _tk_exc(exc, val, tb):
            dlog("TK_EXC:\n" + "".join(traceback.format_exception(exc, val, tb)))
        app.root.report_callback_exception = _tk_exc
        app.run()
    except Exception:
        dlog("MAIN_EXC:\n" + traceback.format_exc())
        raise
    finally:
        dlog("=== main exited normally ===")


if __name__ == "__main__":
    main()
