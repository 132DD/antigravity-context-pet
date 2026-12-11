"""Floating context monitor panel docked snugly beside the desktop pet."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import tkinter as tk
from tkinter import simpledialog
from typing import Callable

from context_reader import ConversationStats

dwmapi = ctypes.windll.dwmapi
user32 = ctypes.windll.user32
wt = ctypes.wintypes

dwmapi.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, wt.LPCVOID, wt.DWORD]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.SetWindowPos.argtypes = [
    wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
]
user32.SetWindowPos.restype = wt.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2

LIMIT_PRESETS = [
    ("128K", 131_072),
    ("200K", 200_000),
    ("512K", 524_288),
    ("1M", 1_048_576),
    ("2M", 2_097_152),
]


def _fmt_compact(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _fmt_int(n: int) -> str:
    return f"{n:,}"


def _fmt_rate(rate: float) -> str:
    if rate <= 0.05:
        return "0 tok/s"
    if rate >= 1_000_000:
        return f"{rate / 1_000_000:.2f}M tok/s"
    if rate >= 10_000:
        return f"{rate / 1_000:.1f}K tok/s"
    if rate >= 1_000:
        return f"{rate / 1_000:.2f}K tok/s"
    if rate >= 100:
        return f"{rate:.0f} tok/s"
    return f"{rate:.1f} tok/s"


class MonitorPanel:
    """Sleek dark-glass context monitor popup docked beside the floating pet."""

    PANEL_W = 396
    PANEL_H = 282

    BG = "#121324"
    CARD_BG = "#1b1d36"
    BORDER = "#3b4275"
    TEXT_MAIN = "#f2f4ff"
    TEXT_SUB = "#9aa3cc"
    ACCENT_BLUE = "#7fa4ff"
    ACCENT_PINK = "#e28cff"
    ACCENT_CYAN = "#6de2ff"
    ACCENT_MINT = "#5ce6b8"
    ACCENT_WARN = "#ffbe6b"
    ACCENT_DANGER = "#ff6e8a"

    def __init__(
        self,
        root: tk.Tk,
        context_limit: int,
        on_limit_change: Callable[[int], None],
        on_collapse: Callable[[], None],
        on_drag_delta: Callable[[int, int], None],
    ) -> None:
        self.root = root
        self.context_limit = context_limit
        self.on_limit_change = on_limit_change
        self.on_collapse = on_collapse
        self.on_drag_delta = on_drag_delta

        self.visible = False
        self._last_stats: ConversationStats | None = None
        self._last_render_key: tuple | None = None
        self._drag_origin = (0, 0)

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-alpha", 0.95)
        self.win.configure(bg=self.BORDER)

        self._build_ui()
        self.win.update_idletasks()
        self.PANEL_W = max(self.PANEL_W, self.win.winfo_reqwidth())
        self.PANEL_H = max(self.PANEL_H, self.win.winfo_reqheight())
        self.hwnd = int(self.win.frame(), 16)
        self._is_topmost = False
        self._apply_win11_style()

    def set_topmost(self, topmost: bool) -> None:
        if self._is_topmost != topmost:
            self._is_topmost = topmost
            self.win.attributes("-topmost", topmost)
        if self.visible and topmost:
            self.win.lift()

    def place_above(self, target_hwnd: int, allow_top_fallback: bool = True) -> None:
        """Slot this non-topmost panel immediately above `target_hwnd` in Z-order."""
        if not self.visible:
            return
        prev = user32.GetWindow(ctypes.wintypes.HWND(target_hwnd), 3)  # GW_HWNDPREV
        flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        if prev:
            ok = user32.SetWindowPos(self.hwnd, prev, 0, 0, 0, 0, flags)
            if ok or not allow_top_fallback:
                return
        user32.SetWindowPos(self.hwnd, ctypes.wintypes.HWND(0), 0, 0, 0, 0, flags)

    def place_behind(self, after_hwnd: int) -> None:
        """Drop off topmost and sit directly behind `after_hwnd`."""
        if not self.visible:
            return
        if self._is_topmost:
            self._is_topmost = False
            self.win.attributes("-topmost", False)
            user32.SetWindowPos(
                self.hwnd, ctypes.wintypes.HWND(-2), 0, 0, 0, 0,
                0x0001 | 0x0002 | 0x0010,  # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
            )
        user32.SetWindowPos(
            self.hwnd, ctypes.wintypes.HWND(after_hwnd), 0, 0, 0, 0,
            0x0001 | 0x0002 | 0x0010,
        )

    def _apply_win11_style(self) -> None:
        try:
            hwnd = int(self.win.frame(), 16)
            pref = ctypes.c_int(DWMWCP_ROUND)
            dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref)
            )
        except Exception:
            pass

    def _build_ui(self) -> None:
        # 1px outer border container
        body = tk.Frame(self.win, bg=self.BG, padx=12, pady=10)
        body.pack(fill="both", expand=True, padx=1, pady=1)

        # Top luminous accent bar
        accent_bar = tk.Canvas(body, height=2, bg=self.BG, highlightthickness=0)
        accent_bar.pack(fill="x", pady=(0, 8))
        accent_bar.create_rectangle(0, 0, 200, 2, fill=self.ACCENT_BLUE, outline="")
        accent_bar.create_rectangle(200, 0, 400, 2, fill=self.ACCENT_PINK, outline="")

        # Header row (draggable)
        header = tk.Frame(body, bg=self.BG, cursor="fleur")
        header.pack(fill="x")
        header.bind("<ButtonPress-1>", self._on_header_press)
        header.bind("<B1-Motion>", self._on_header_drag)

        self.title_lbl = tk.Label(
            header,
            text="正在读取对话...",
            fg=self.TEXT_MAIN,
            bg=self.BG,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        )
        self.title_lbl.pack(side="left", fill="x", expand=True)
        self.title_lbl.bind("<ButtonPress-1>", self._on_header_press)
        self.title_lbl.bind("<B1-Motion>", self._on_header_drag)

        close_btn = tk.Label(
            header,
            text="哄睡",
            fg=self.ACCENT_PINK,
            bg="#25284a",
            font=("Microsoft YaHei UI", 8),
            padx=7,
            pady=2,
            cursor="hand2",
        )
        close_btn.pack(side="right", padx=(6, 0))
        close_btn.bind("<Button-1>", lambda _e: self.on_collapse())

        # Model subtitle
        self.model_lbl = tk.Label(
            body,
            text="模型: --",
            fg=self.TEXT_SUB,
            bg=self.BG,
            font=("Microsoft YaHei UI", 8),
            anchor="w",
        )
        self.model_lbl.pack(fill="x", pady=(2, 7))

        # Card 1: Context Window Usage
        ctx_card = tk.Frame(body, bg=self.CARD_BG, padx=10, pady=8)
        ctx_card.pack(fill="x", pady=(0, 7))

        ctx_top = tk.Frame(ctx_card, bg=self.CARD_BG)
        ctx_top.pack(fill="x")
        tk.Label(
            ctx_top,
            text="当前窗口上下文",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Microsoft YaHei UI", 8),
        ).pack(side="left")

        self.pct_lbl = tk.Label(
            ctx_top,
            text="0.00%",
            fg=self.ACCENT_CYAN,
            bg=self.CARD_BG,
            font=("Consolas", 10, "bold"),
        )
        self.pct_lbl.pack(side="right")

        self.ctx_val_lbl = tk.Label(
            ctx_card,
            text="0 / 1,048,576",
            fg=self.TEXT_MAIN,
            bg=self.CARD_BG,
            font=("Consolas", 10, "bold"),
            anchor="w",
        )
        self.ctx_val_lbl.pack(fill="x", pady=(2, 5))

        self.bar_canvas = tk.Canvas(
            ctx_card, height=8, bg="#0d0e1c", highlightthickness=0
        )
        self.bar_canvas.pack(fill="x")

        # Card 2: Total Tokens Consumed in This Window
        tok_card = tk.Frame(body, bg=self.CARD_BG, padx=10, pady=7)
        tok_card.pack(fill="x", pady=(0, 7))

        tok_top = tk.Frame(tok_card, bg=self.CARD_BG)
        tok_top.pack(fill="x")
        tk.Label(
            tok_top,
            text="本窗口累计 Token",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Microsoft YaHei UI", 8),
        ).pack(side="left")

        self.tok_total_lbl = tk.Label(
            tok_top,
            text="0",
            fg=self.TEXT_MAIN,
            bg=self.CARD_BG,
            font=("Consolas", 10, "bold"),
        )
        self.tok_total_lbl.pack(side="right")

        self.tok_sub_lbl = tk.Label(
            tok_card,
            text="输入 0 · 缓存 0 · 输出 0 · 0步",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Microsoft YaHei UI", 8),
            anchor="w",
        )
        self.tok_sub_lbl.pack(fill="x", pady=(2, 0))

        # Visual Cache Hit Rate inside Card 2
        cache_top = tk.Frame(tok_card, bg=self.CARD_BG)
        cache_top.pack(fill="x", pady=(6, 3))
        self.cache_lbl = tk.Label(
            cache_top,
            text="缓存命中率",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Microsoft YaHei UI", 8),
        )
        self.cache_lbl.pack(side="left")

        self.cache_pct_lbl = tk.Label(
            cache_top,
            text="0.0%",
            fg=self.ACCENT_MINT,
            bg=self.CARD_BG,
            font=("Consolas", 9, "bold"),
        )
        self.cache_pct_lbl.pack(side="right")

        self.cache_bar_canvas = tk.Canvas(
            tok_card, height=7, bg="#0d0e1c", highlightthickness=0
        )
        self.cache_bar_canvas.pack(fill="x")

        # Real-time token consumption rate inside Card 2
        speed_row = tk.Frame(tok_card, bg=self.CARD_BG)
        speed_row.pack(fill="x", pady=(6, 0))
        self.speed_lbl = tk.Label(
            speed_row,
            text="实时消耗速度",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Microsoft YaHei UI", 8),
        )
        self.speed_lbl.pack(side="left")

        self.speed_val_lbl = tk.Label(
            speed_row,
            text="0 tok/s",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Consolas", 9, "bold"),
        )
        self.speed_val_lbl.pack(side="right")

        # Bottom Row: Total Context Limit Presets
        limit_row = tk.Frame(body, bg=self.BG)
        limit_row.pack(fill="x")
        tk.Label(
            limit_row,
            text="上限:",
            fg=self.TEXT_SUB,
            bg=self.BG,
            font=("Microsoft YaHei UI", 8),
        ).pack(side="left", padx=(0, 4))

        self._preset_btns: dict[int, tk.Label] = {}
        for label, val in LIMIT_PRESETS:
            btn = tk.Label(
                limit_row,
                text=label,
                fg=self.TEXT_SUB,
                bg=self.CARD_BG,
                font=("Consolas", 8, "bold"),
                padx=5,
                pady=2,
                cursor="hand2",
            )
            btn.pack(side="left", padx=2)
            btn.bind("<Button-1>", lambda _e, v=val: self._select_limit(v))
            self._preset_btns[val] = btn

        custom_btn = tk.Label(
            limit_row,
            text="自定义",
            fg=self.TEXT_SUB,
            bg=self.CARD_BG,
            font=("Microsoft YaHei UI", 8),
            padx=5,
            pady=2,
            cursor="hand2",
        )
        custom_btn.pack(side="right")
        custom_btn.bind("<Button-1>", lambda _e: self._prompt_custom_limit())

        self._refresh_preset_styles()

    def _on_header_press(self, event: tk.Event) -> None:
        self._drag_origin = (event.x_root, event.y_root)

    def _on_header_drag(self, event: tk.Event) -> None:
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        self._drag_origin = (event.x_root, event.y_root)
        if dx or dy:
            self.on_drag_delta(dx, dy)

    def _select_limit(self, val: int) -> None:
        self.context_limit = max(1024, val)
        self._refresh_preset_styles()
        self.on_limit_change(self.context_limit)
        if self._last_stats:
            self.update_stats(self._last_stats)

    def _prompt_custom_limit(self) -> None:
        val = simpledialog.askinteger(
            "自定义总上下文上限",
            "请输入总上下文 Token 上限（例如 1048576 或 200000）：",
            initialvalue=self.context_limit,
            minvalue=4096,
            maxvalue=10_000_000,
            parent=self.win,
        )
        if val:
            self._select_limit(val)

    def _refresh_preset_styles(self) -> None:
        for val, btn in self._preset_btns.items():
            if val == self.context_limit:
                btn.configure(bg="#363e78", fg=self.TEXT_MAIN)
            else:
                btn.configure(bg=self.CARD_BG, fg=self.TEXT_SUB)

    def compute_dock_rect(
        self,
        pet_x: int,
        pet_y: int,
        pet_w: int,
        pet_h: int,
        bounds: tuple[int, int, int, int] | None = None,
    ) -> tuple[int, int, int, int]:
        """Compute (px, py, pw, ph) docked snugly beside the pet inside bounds."""
        if bounds is not None:
            bx0, by0, bx1, by1 = bounds
        else:
            bx0, by0 = 10, 10
            bx1 = user32.GetSystemMetrics(0) - 10
            by1 = user32.GetSystemMetrics(1) - 46

        mid_x = (bx0 + bx1) // 2
        pet_cx = pet_x + pet_w // 2

        if pet_cx > mid_x:
            px = pet_x - self.PANEL_W + 20
        else:
            px = pet_x + pet_w - 20

        py = pet_y + pet_h - self.PANEL_H - 12
        px = min(max(px, bx0 + 6), max(bx0 + 6, bx1 - self.PANEL_W - 6))
        py = min(max(py, by0 + 30), max(by0 + 30, by1 - self.PANEL_H - 6))
        return (px, py, self.PANEL_W, self.PANEL_H)

    def dock_near_pet(
        self,
        pet_x: int,
        pet_y: int,
        pet_w: int,
        pet_h: int,
        bounds: tuple[int, int, int, int] | None = None,
    ) -> None:
        """Position panel snugly beside the pet while staying inside container/screen bounds."""
        px, py, pw, ph = self.compute_dock_rect(pet_x, pet_y, pet_w, pet_h, bounds=bounds)
        self.win.geometry(f"{pw}x{ph}+{px}+{py}")

    def show_near(
        self,
        pet_x: int,
        pet_y: int,
        pet_w: int,
        pet_h: int,
        bounds: tuple[int, int, int, int] | None = None,
    ) -> None:
        self.dock_near_pet(pet_x, pet_y, pet_w, pet_h, bounds=bounds)
        if not self.visible:
            self.visible = True
            self.win.deiconify()
            if self._is_topmost:
                self.win.lift()

    def hide(self) -> None:
        if self.visible:
            self.visible = False
            self.win.withdraw()

    def update_stats(self, stats: ConversationStats) -> None:
        self._last_stats = stats
        limit = max(1, self.context_limit)
        render_key = (
            stats.conversation_id,
            stats.title,
            stats.model_name,
            stats.used_context,
            stats.total_tokens,
            stats.sum_input,
            stats.sum_cache_read,
            stats.sum_output,
            stats.step_count,
            stats.last_input,
            stats.last_cache_read,
            round(max(0.0, stats.tok_per_sec), 1),
            round(max(0.0, stats.out_per_sec), 1),
            limit,
        )
        if self._last_render_key == render_key:
            return
        self._last_render_key = render_key

        title = stats.title.strip() or "未命名对话"
        if len(title) > 20:
            title = title[:19] + "…"
        self.title_lbl.configure(text=title)
        self.model_lbl.configure(
            text=f"模型: {stats.model_name}  |  ID: {stats.conversation_id[:8] or '--'}"
        )

        used = stats.used_context
        pct = min(100.0, (used / limit) * 100.0)

        if pct >= 85.0:
            bar_col = self.ACCENT_DANGER
        elif pct >= 65.0:
            bar_col = self.ACCENT_WARN
        else:
            bar_col = self.ACCENT_CYAN

        self.pct_lbl.configure(text=f"{pct:.2f}%", fg=bar_col)
        self.ctx_val_lbl.configure(text=f"{_fmt_int(used)} / {_fmt_int(limit)}")

        # Draw progress bar
        self.bar_canvas.delete("all")
        bw = max(self.bar_canvas.winfo_width(), 345)
        bh = 8
        self.bar_canvas.create_rectangle(0, 0, bw, bh, fill="#0d0e1c", outline="")
        fill_w = int(bw * min(1.0, used / limit))
        if fill_w > 0:
            self.bar_canvas.create_rectangle(0, 0, fill_w, bh, fill=bar_col, outline="")
            # Bright specular tip for light feel
            tip_x0 = max(0, fill_w - 5)
            self.bar_canvas.create_rectangle(tip_x0, 0, fill_w, bh, fill="#ffffff", outline="")

        self.tok_total_lbl.configure(text=_fmt_int(stats.total_tokens))
        self.tok_sub_lbl.configure(
            text=(
                f"新输入 {_fmt_compact(stats.sum_input)} · "
                f"缓存 {_fmt_compact(stats.sum_cache_read)} · "
                f"输出 {_fmt_compact(stats.sum_output)} · "
                f"{stats.step_count}步"
            )
        )

        # Visual Cache Hit Rate = cache_read / (cache_read + new_input)
        prompt_total = stats.sum_cache_read + stats.sum_input
        if prompt_total > 0:
            hit_ratio = stats.sum_cache_read / prompt_total
            hit_pct = min(100.0, max(0.0, hit_ratio * 100.0))
        else:
            hit_ratio = 0.0
            hit_pct = 0.0

        last_total = stats.last_cache_read + stats.last_input
        if last_total > 0:
            last_pct = (stats.last_cache_read / last_total) * 100.0
            self.cache_lbl.configure(text=f"缓存命中率 (末步 {last_pct:.1f}%)")
        else:
            self.cache_lbl.configure(text="缓存命中率")

        if prompt_total == 0:
            hit_col = self.TEXT_SUB
        elif hit_pct >= 80.0:
            hit_col = self.ACCENT_MINT
        elif hit_pct >= 50.0:
            hit_col = self.ACCENT_BLUE
        else:
            hit_col = self.ACCENT_WARN

        self.cache_pct_lbl.configure(text=f"{hit_pct:.1f}%", fg=hit_col)

        self.cache_bar_canvas.delete("all")
        cbw = max(self.cache_bar_canvas.winfo_width(), 345)
        cbh = 7
        self.cache_bar_canvas.create_rectangle(0, 0, cbw, cbh, fill="#0d0e1c", outline="")
        if prompt_total > 0:
            # Show uncached remainder softly in dark indigo so cached vs uncached split is clear
            self.cache_bar_canvas.create_rectangle(0, 0, cbw, cbh, fill="#363d6e", outline="")
            hit_w = int(cbw * min(1.0, max(0.0, hit_ratio)))
            if hit_w > 0:
                self.cache_bar_canvas.create_rectangle(0, 0, hit_w, cbh, fill=hit_col, outline="")
                tip_x0 = max(0, hit_w - 4)
                self.cache_bar_canvas.create_rectangle(tip_x0, 0, hit_w, cbh, fill="#eafff8", outline="")

        rate = max(0.0, stats.tok_per_sec)
        out_rate = max(0.0, stats.out_per_sec)
        if rate <= 0.05:
            self.speed_lbl.configure(text="实时消耗速度")
            self.speed_val_lbl.configure(text="0 tok/s", fg=self.TEXT_SUB)
        else:
            self.speed_lbl.configure(text=f"实时消耗速度 (输出 {_fmt_rate(out_rate)})")
            speed_col = self.ACCENT_PINK if rate >= 5_000 else self.ACCENT_CYAN
            self.speed_val_lbl.configure(text=_fmt_rate(rate), fg=speed_col)
