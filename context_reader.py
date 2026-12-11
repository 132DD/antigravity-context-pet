"""Read active Antigravity conversation context and token usage from local logs."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Optional

AGY_DIR = Path.home() / ".gemini" / "antigravity"
ANNOTATIONS_DIR = AGY_DIR / "annotations"
BRAIN_DIR = AGY_DIR / "brain"
SUMMARIES_DB = AGY_DIR / "conversation_summaries.db"

DEFAULT_LIMIT = 1_048_576  # 1M

MODEL_DEFAULT_LIMITS = {
    "gemini": 1_048_576,
    "claude": 200_000,
    "gpt": 128_000,
}

_PBTXT_TITLE_RE = re.compile(r'title:"((?:[^"\\]|\\.)*)"')
_PBTXT_SECS_RE = re.compile(r"last_user_view_time:\{[^}]*seconds:(\d+)")
_PBTXT_NANOS_RE = re.compile(r"last_user_view_time:\{[^}]*nanos:(\d+)")
_MODEL_CHANGE_RE = re.compile(r"changed setting `Model Selection` from .*? to ([^\n.]+)")


def _parse_iso_ts(raw: object) -> float:
    """Parse an ISO-8601 timestamp string (e.g. '2026-11-20T15:47:10Z') into epoch seconds."""
    if not isinstance(raw, str) or not raw:
        return 0.0
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


@dataclass
class _SpeedEvent:
    end_ts: float
    dur: float
    d_total: int
    d_output: int


@dataclass
class ConversationStats:
    conversation_id: str
    title: str
    model_name: str
    used_context: int
    total_tokens: int
    sum_input: int
    sum_cache_read: int
    sum_output: int
    step_count: int
    has_transcript: bool
    last_input: int = 0
    last_cache_read: int = 0
    tok_per_sec: float = 0.0
    out_per_sec: float = 0.0


class ContextReader:
    """Efficient mtime-cached reader for active Antigravity conversation stats."""

    SPEED_WINDOW_SEC = 30.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._transcript_cache: dict[str, tuple[int, int, ConversationStats]] = {}
        self._pbtxt_cache: dict[str, tuple[int, str, tuple[int, int, int]]] = {}
        self._speed_events: dict[str, list[_SpeedEvent]] = {}

    def _compute_rates(self, conv_id: str, now: float) -> tuple[float, float]:
        """Compute rolling total and output token/s rates over SPEED_WINDOW_SEC."""
        events = [
            e
            for e in self._speed_events.get(conv_id, [])
            if (now - e.end_ts) <= self.SPEED_WINDOW_SEC
        ]
        self._speed_events[conv_id] = events
        if not events:
            return (0.0, 0.0)
        earliest_start = min(e.end_ts - e.dur for e in events)
        span = max(1.0, min(self.SPEED_WINDOW_SEC, now - earliest_start))
        return (
            sum(e.d_total for e in events) / span,
            sum(e.d_output for e in events) / span,
        )

    def _scan_annotations(self) -> tuple[str, str]:
        """Return (conversation_id, title) of the most recently viewed conversation."""
        if not ANNOTATIONS_DIR.exists():
            return ("", "未检测到对话")

        best_id = ""
        best_title = "未命名对话"
        best_key = (-1, -1, -1)

        try:
            entries = os.scandir(ANNOTATIONS_DIR)
        except OSError:
            return ("", "未检测到对话")

        with entries:
            for entry in entries:
                if not entry.name.endswith(".pbtxt"):
                    continue
                conv_id = entry.name[:-6]
                try:
                    st = entry.stat()
                    mtime_ns = st.st_mtime_ns
                except OSError:
                    continue

                cached = self._pbtxt_cache.get(conv_id)
                if cached and cached[0] == mtime_ns:
                    title, view_key = cached[1], cached[2]
                else:
                    title = conv_id[:8]
                    secs = int(mtime_ns // 1_000_000_000)
                    nanos = int(mtime_ns % 1_000_000_000)
                    try:
                        raw = Path(entry.path).read_text(encoding="utf-8", errors="ignore")
                        tm = _PBTXT_TITLE_RE.search(raw)
                        if tm:
                            title = tm.group(1).replace('\\"', '"').replace("\\\\", "\\")
                        sm = _PBTXT_SECS_RE.search(raw)
                        if sm:
                            secs = int(sm.group(1))
                            nm = _PBTXT_NANOS_RE.search(raw)
                            nanos = int(nm.group(1)) if nm else 0
                    except OSError:
                        pass
                    view_key = (secs, nanos, mtime_ns)
                    self._pbtxt_cache[conv_id] = (mtime_ns, title, view_key)

                if view_key > best_key:
                    best_key = view_key
                    best_id = conv_id
                    best_title = title

        if not best_id and SUMMARIES_DB.exists():
            try:
                conn = sqlite3.connect(f"file:{SUMMARIES_DB}?mode=ro", uri=True, timeout=0.5)
                row = conn.execute(
                    "SELECT conversation_id, title FROM conversation_summaries "
                    "ORDER BY last_modified_time DESC LIMIT 1"
                ).fetchone()
                conn.close()
                if row:
                    best_id, best_title = row[0], row[1] or row[0][:8]
            except sqlite3.Error:
                pass

        return (best_id, best_title)

    def get_active_stats(self) -> ConversationStats:
        """Fetch stats for the currently viewed conversation window (thread-safe snapshot)."""
        with self._lock:
            return self._get_active_stats_unlocked()

    def _get_active_stats_unlocked(self) -> ConversationStats:
        conv_id, title = self._scan_annotations()
        if not conv_id:
            return ConversationStats(
                conversation_id="",
                title="等待打开对话...",
                model_name="未知模型",
                used_context=0,
                total_tokens=0,
                sum_input=0,
                sum_cache_read=0,
                sum_output=0,
                step_count=0,
                has_transcript=False,
            )

        transcript_path = BRAIN_DIR / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
        if not transcript_path.exists():
            return ConversationStats(
                conversation_id=conv_id,
                title=title,
                model_name="新对话",
                used_context=0,
                total_tokens=0,
                sum_input=0,
                sum_cache_read=0,
                sum_output=0,
                step_count=0,
                has_transcript=False,
            )

        now = time.time()
        try:
            st = transcript_path.stat()
            mtime_ns, size, file_mtime = st.st_mtime_ns, st.st_size, st.st_mtime
        except OSError:
            mtime_ns, size, file_mtime = 0, 0, 0.0

        cached = self._transcript_cache.get(conv_id)
        if cached and cached[0] == mtime_ns and cached[1] == size:
            stats = cached[2]
            if stats.title != title:
                stats.title = title
            tok_per_sec, out_per_sec = self._compute_rates(conv_id, now)
            stats.tok_per_sec = tok_per_sec
            stats.out_per_sec = out_per_sec
            return replace(stats)

        used_context = 0
        sum_input = 0
        sum_cache_read = 0
        sum_output = 0
        step_count = 0
        last_input = 0
        last_cache_read = 0
        model_name = "默认模型"
        line_ts: list[float] = []
        token_steps: list[tuple[int, float, int, int]] = []

        try:
            with transcript_path.open("r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    ts = _parse_iso_ts(obj.get("created_at"))
                    line_idx = len(line_ts)
                    line_ts.append(ts)

                    if obj.get("type") == "USER_INPUT":
                        content = obj.get("content", "")
                        mm = _MODEL_CHANGE_RE.search(content)
                        if mm:
                            model_name = mm.group(1).strip()

                    if "input_tokens" in obj or "cache_read_tokens" in obj:
                        inp = int(obj.get("input_tokens") or 0)
                        cache = int(obj.get("cache_read_tokens") or 0)
                        out = int(obj.get("output_tokens") or 0)
                        used_context = inp + cache
                        last_input = inp
                        last_cache_read = cache
                        sum_input += inp
                        sum_cache_read += cache
                        sum_output += out
                        step_count += 1
                        token_steps.append((line_idx, ts, inp + cache + out, out))
        except OSError:
            pass

        total_tokens = sum_input + sum_cache_read + sum_output
        if cached is not None and total_tokens >= cached[2].total_tokens:
            d_total = total_tokens - cached[2].total_tokens
            d_output = max(0, sum_output - cached[2].sum_output)
            if d_total > 0:
                last_step_ts = token_steps[-1][1] if token_steps else 0.0
                dur = (
                    max(1.0, min(self.SPEED_WINDOW_SEC, now - last_step_ts))
                    if last_step_ts > 0.0
                    else 1.0
                )
                self._speed_events.setdefault(conv_id, []).append(
                    _SpeedEvent(end_ts=now, dur=dur, d_total=d_total, d_output=d_output)
                )
        else:
            events: list[_SpeedEvent] = []
            last_idx = len(token_steps) - 1
            for idx, (line_idx, start_ts, step_tot, step_out) in enumerate(token_steps):
                if start_ts <= 0.0:
                    continue
                next_ts = 0.0
                for cand in line_ts[line_idx + 1 :]:
                    if cand > 0.0:
                        next_ts = cand
                        break
                if next_ts > 0.0 and 0.0 < (next_ts - start_ts) <= 60.0:
                    end_ts = next_ts
                elif idx == last_idx and 0.0 <= (file_mtime - start_ts) <= 60.0:
                    end_ts = min(now, file_mtime)
                else:
                    end_ts = start_ts + 1.0
                if (now - end_ts) <= self.SPEED_WINDOW_SEC:
                    dur = max(1.0, min(self.SPEED_WINDOW_SEC, end_ts - start_ts))
                    events.append(
                        _SpeedEvent(end_ts=end_ts, dur=dur, d_total=step_tot, d_output=step_out)
                    )
            self._speed_events[conv_id] = events

        tok_per_sec, out_per_sec = self._compute_rates(conv_id, now)

        stats = ConversationStats(
            conversation_id=conv_id,
            title=title,
            model_name=model_name,
            used_context=used_context,
            total_tokens=total_tokens,
            sum_input=sum_input,
            sum_cache_read=sum_cache_read,
            sum_output=sum_output,
            step_count=step_count,
            has_transcript=True,
            last_input=last_input,
            last_cache_read=last_cache_read,
            tok_per_sec=tok_per_sec,
            out_per_sec=out_per_sec,
        )
        self._transcript_cache[conv_id] = (mtime_ns, size, stats)
        return replace(stats)
