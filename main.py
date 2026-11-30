import json
import math
import os
from collections import Counter

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, Rectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget

MAX_HISTORY = 360
RECENT_WINDOW = 20
STOP_MISS_LIMIT = 4
CONFLUENCE_ROWS = 5
CONFLUENCE_COLS = 15
MAX_CONFLUENCE_MARKS = CONFLUENCE_ROWS * CONFLUENCE_COLS

POCKET_KEYS = ["1-12", "13-24", "25-36"]
RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
WHEEL_ORDER = [
    0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8, 23, 10,
    5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12, 35, 3, 26
]
WHEEL_POS = {num: idx for idx, num in enumerate(WHEEL_ORDER)}


def trim_history(history, limit=MAX_HISTORY):
    if not isinstance(history, list):
        return []
    if len(history) > limit:
        history[:] = history[-limit:]
    return history


def get_history_file_path(user_data_dir=None):
    base = user_data_dir or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "mushtaq_marwat_history.json")


def load_data(file_path):
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if isinstance(raw, list):
                    cleaned = []
                    for idx, rec in enumerate(raw, 1):
                        if isinstance(rec, dict) and "input" in rec:
                            try:
                                val = int(rec["input"])
                                if 0 <= val <= 36:
                                    cleaned.append({"round": int(rec.get("round", idx)), "input": val})
                            except (ValueError, TypeError):
                                continue
                    return trim_history(cleaned, MAX_HISTORY)
        except (json.JSONDecodeError, OSError):
            pass
    return []


def save_data(file_path, history):
    bounded = trim_history(history, MAX_HISTORY)
    data = [{"round": int(r["round"]), "input": int(r["input"])} for r in bounded]
    try:
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
    except OSError:
        pass


def number_to_pocket(num):
    if num == 0:
        return "ZERO"
    if 1 <= num <= 12:
        return "1-12"
    if 13 <= num <= 24:
        return "13-24"
    if 25 <= num <= 36:
        return "25-36"
    return "ZERO"


def normalize_3pocket_pct(score_map):
    total = sum(max(0.0, float(score_map.get(k, 0.0))) for k in POCKET_KEYS)
    if total <= 0:
        return {k: 33 for k in POCKET_KEYS}
    raw = {k: (max(0.0, float(score_map.get(k, 0.0))) / total) * 100.0 for k in POCKET_KEYS}
    pct = {k: int(round(raw[k])) for k in POCKET_KEYS}
    diff = 100 - sum(pct.values())
    if diff != 0:
        top_k = max(POCKET_KEYS, key=lambda k: raw[k])
        pct[top_k] = max(0, pct[top_k] + diff)
    return pct


def compute_statistical_analysis(seq):
    empty_p = {k: 0 for k in POCKET_KEYS}
    if not seq:
        return empty_p, empty_p, empty_p, empty_p, None, empty_p, None, False, {}

    recent_seq = seq[-RECENT_WINDOW:]
    win6 = seq[-6:]

    all_pockets = [number_to_pocket(n) for n in seq if number_to_pocket(n) in POCKET_KEYS]
    recent_pockets = [number_to_pocket(n) for n in recent_seq if number_to_pocket(n) in POCKET_KEYS]
    cnt_all = Counter(all_pockets)
    cnt_recent = Counter(recent_pockets)

    drought = {}
    for k in POCKET_KEYS:
        d = 0
        for val in reversed(seq):
            if number_to_pocket(val) == k:
                break
            d += 1
        drought[k] = d

    freq_scores = {}
    for k in POCKET_KEYS:
        all_share = (cnt_all.get(k, 0) / max(1, len(all_pockets))) * 100.0
        rec_share = (cnt_recent.get(k, 0) / max(1, len(recent_pockets))) * 100.0
        freq_scores[k] = (0.55 * all_share) + (0.45 * rec_share)
    freq_pct = normalize_3pocket_pct(freq_scores)

    gap_scores = {k: 1.0 + (drought[k] * 1.4) for k in POCKET_KEYS}
    gap_pct = normalize_3pocket_pct(gap_scores)

    last_n = seq[-1]
    pos_last = WHEEL_POS.get(last_n, 0)
    wheel_scores = {k: 10.0 for k in POCKET_KEYS}
    for step in (-2, -1, 1, 2):
        cand = WHEEL_ORDER[(pos_last + step) % 37]
        p = number_to_pocket(cand)
        if p in wheel_scores:
            wheel_scores[p] += 12.0
    for idx, k in enumerate(POCKET_KEYS):
        ang = (sum(win6) + last_n + idx * 3) * 0.45
        wheel_scores[k] += abs(math.sin(ang)) * 8.0
    wheel_pct = normalize_3pocket_pct(wheel_scores)

    sum_pct = {k: freq_pct[k] + gap_pct[k] + wheel_pct[k] for k in POCKET_KEYS}
    ordered = sorted(POCKET_KEYS, key=lambda k: sum_pct[k], reverse=True)
    is_tie = sum_pct[ordered[0]] == sum_pct[ordered[1]]
    target_pocket = None if is_tie else ordered[0]

    votes = {k: 0 for k in POCKET_KEYS}
    top_rec = max(POCKET_KEYS, key=lambda k: (cnt_recent.get(k, 0), -drought[k]))
    top_gap = max(POCKET_KEYS, key=lambda k: (drought[k], -cnt_all.get(k, 0)))
    top_whl = max(POCKET_KEYS, key=lambda k: wheel_scores[k])
    votes[top_rec] += 100
    votes[top_gap] += 100
    votes[top_whl] += 100

    v_ordered = sorted(POCKET_KEYS, key=lambda k: votes[k], reverse=True)
    vote_tie = votes[v_ordered[0]] == votes[v_ordered[1]]
    vote_winner = None if vote_tie else v_ordered[0]

    zero_count = sum(1 for n in seq if n == 0)
    stats = {
        "cnt_all": cnt_all,
        "cnt_recent": cnt_recent,
        "drought": drought,
        "zero_count": zero_count,
        "recent_len": len(recent_seq),
    }
    return freq_pct, gap_pct, wheel_pct, sum_pct, target_pocket, votes, vote_winner, vote_tie, stats


def evaluate_streaks(seq):
    outcomes = []
    confluence_marks = []
    cur_miss = 0
    max_miss = 0
    cur_ok = 0
    max_ok = 0
    last_hit = None

    for idx in range(1, len(seq)):
        prefix = seq[:idx]
        _, _, _, _, target_p, _, vote_win, vote_tie, _ = compute_statistical_analysis(prefix)
        actual_num = seq[idx]
        actual_pocket = number_to_pocket(actual_num)

        if target_p and (not vote_tie) and vote_win == target_p and actual_pocket != "ZERO":
            confluence_marks.append(actual_pocket == target_p)

        if not target_p or actual_pocket == "ZERO":
            last_hit = None
            continue

        if actual_pocket == target_p:
            outcomes.append(True)
            cur_miss = 0
            cur_ok += 1
            max_ok = max(max_ok, cur_ok)
            last_hit = True
        else:
            outcomes.append(False)
            cur_ok = 0
            cur_miss += 1
            max_miss = max(max_miss, cur_miss)
            last_hit = False

    return cur_miss, max_miss, cur_ok, max_ok, last_hit, outcomes, confluence_marks


class StyledBox(BoxLayout):
    def __init__(self, bg_color=(0.09, 0.11, 0.15, 1), border_color=(0.20, 0.25, 0.33, 1), border_w=1.2, **kwargs):
        super().__init__(**kwargs)
        self._bg = bg_color
        self._bc = border_color
        self._bw = border_w
        with self.canvas.before:
            self._bg_col = Color(*self._bg)
            self._bg_rect = Rectangle(pos=self.pos, size=self.size)
            self._bd_col = Color(*self._bc)
            self._bd_line = Line(rectangle=(self.x, self.y, self.width, self.height), width=self._bw)
        self.bind(pos=self._sync_canvas, size=self._sync_canvas)

    def set_style(self, bg_color=None, border_color=None, border_w=None):
        if bg_color is not None:
            self._bg = bg_color
            self._bg_col.rgba = self._bg
        if border_color is not None:
            self._bc = border_color
            self._bd_col.rgba = self._bc
        if border_w is not None:
            self._bw = border_w
            self._bd_line.width = self._bw
        self._sync_canvas()

    def _sync_canvas(self, *args):
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        self._bd_line.rectangle = (self.x, self.y, self.width, self.height)


class PocketScoreCard(StyledBox):
    def __init__(self, col_num, title_range, bar_color, **kwargs):
        super().__init__(orientation="vertical", padding=dp(4), spacing=dp(2), **kwargs)
        self.bar_color = bar_color

        self.hdr_lbl = Label(
            text=f"POCKET {col_num}",
            font_size=dp(10), bold=True, color=(0.58, 0.64, 0.72, 1), size_hint_y=None, height=dp(14)
        )
        self.rng_lbl = Label(
            text=title_range,
            font_size=dp(13), bold=True, color=(0.97, 0.98, 0.99, 1), size_hint_y=None, height=dp(18)
        )
        self.pct_lbl = Label(
            text="0%",
            font_size=dp(18), bold=True, color=(1, 1, 1, 1), size_hint_y=None, height=dp(24)
        )

        self.bar_widget = Widget(size_hint_y=None, height=dp(5))
        with self.bar_widget.canvas:
            Color(0.13, 0.15, 0.18, 1)
            self._bar_bg = Rectangle(pos=self.bar_widget.pos, size=self.bar_widget.size)
            Color(*self.bar_color)
            self._bar_fg = Rectangle(pos=self.bar_widget.pos, size=(0, self.bar_widget.height))
        self.bar_widget.bind(pos=self._sync_bar, size=self._sync_bar)
        self._sum_val = 0

        self.brk_lbl = Label(
            text="0 + 0 + 0",
            font_size=dp(11), bold=True, color=(0.58, 0.64, 0.72, 1), size_hint_y=None, height=dp(16)
        )

        self.add_widget(self.hdr_lbl)
        self.add_widget(self.rng_lbl)
        self.add_widget(self.pct_lbl)
        self.add_widget(self.bar_widget)
        self.add_widget(self.brk_lbl)

    def _sync_bar(self, *args):
        self._bar_bg.pos = self.bar_widget.pos
        self._bar_bg.size = self.bar_widget.size
        pct_clamped = max(0, min(100, int(round((self._sum_val / 180.0) * 100.0))))
        w = max(dp(2), self.bar_widget.width * (pct_clamped / 100.0)) if self._sum_val > 0 else 0
        self._bar_fg.pos = self.bar_widget.pos
        self._bar_fg.size = (w, self.bar_widget.height)

    def update_card(self, sum_val, v1, v2, v3, is_target):
        self._sum_val = sum_val
        self.pct_lbl.text = f"{sum_val}%"
        self.brk_lbl.text = f"{v1} + {v2} + {v3}"
        if is_target:
            self.set_style(bg_color=(0.02, 0.18, 0.09, 1), border_color=(0.29, 0.87, 0.50, 1), border_w=2.0)
            self.pct_lbl.color = (0.29, 0.87, 0.50, 1)
        else:
            self.set_style(bg_color=(0.09, 0.11, 0.14, 1), border_color=(0.19, 0.21, 0.24, 1), border_w=1.2)
            self.pct_lbl.color = (1, 1, 1, 1)
        self._sync_bar()


class RoadmapView(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.nums = []
        self.scale = 1.0
        self.bind(pos=self.redraw, size=self.redraw)

    def set_data(self, nums, scale=1.0):
        self.nums = list(nums)
        self.scale = scale
        self.redraw()

    def redraw(self, *args):
        self.canvas.clear()
        with self.canvas:
            Color(0.035, 0.05, 0.09, 1)
            Rectangle(pos=self.pos, size=self.size)

            if not self.nums:
                lbl = Label(text="NO NUMBERS YET", font_size=dp(11), bold=True, color=(0.28, 0.33, 0.41, 1))
                lbl.texture_update()
                Rectangle(
                    texture=lbl.texture,
                    pos=(self.x + (self.width - lbl.texture_size[0]) / 2, self.y + (self.height - lbl.texture_size[1]) / 2),
                    size=lbl.texture_size,
                )
                return

            cell_w = dp(30 * self.scale)
            cell_h = dp(22 * self.scale)
            gap = dp(4)
            max_cols = max(1, int((self.width - dp(8)) // (cell_w + gap)))
            visible = self.nums[-max_cols:]
            total = len(visible)
            y1 = self.y + max(dp(2), (self.height - cell_h) / 2.0)

            for idx, num in enumerate(visible):
                is_latest = (idx == total - 1)
                x1 = self.x + dp(4) + idx * (cell_w + gap)
                if num == 0:
                    fill = (0.08, 0.50, 0.24, 1)
                elif num in RED_NUMBERS:
                    fill = (0.72, 0.11, 0.11, 1)
                else:
                    fill = (0.11, 0.31, 0.85, 1)

                Color(*fill)
                Rectangle(pos=(x1, y1), size=(cell_w, cell_h))
                Color(*(0.99, 0.88, 0.28, 1) if is_latest else (0.39, 0.45, 0.55, 1))
                Line(rectangle=(x1, y1, cell_w, cell_h), width=1.8 if is_latest else 1.0)

                t_lbl = Label(text=str(num), font_size=dp(max(9, 10 * self.scale)), bold=True, color=(1, 1, 1, 1))
                t_lbl.texture_update()
                tw, th = t_lbl.texture_size
                Color(1, 1, 1, 1)
                Rectangle(texture=t_lbl.texture, pos=(x1 + (cell_w - tw) / 2.0, y1 + (cell_h - th) / 2.0), size=(tw, th))


class ConfluenceStripsView(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.marks = []
        self.bind(pos=self.redraw, size=self.redraw)

    def set_marks(self, marks):
        self.marks = list(marks)[-MAX_CONFLUENCE_MARKS:]
        self.redraw()

    def redraw(self, *args):
        self.canvas.clear()
        total_strips = CONFLUENCE_ROWS + 1
        row_gap = dp(4)
        strip_h = max(dp(24), (self.height - (total_strips + 1) * row_gap) / total_strips)
        font_sz = max(11, min(16, int(strip_h * 0.52)))
        sum_font_sz = max(10, min(14, int(strip_h * 0.45)))

        x1 = self.x + dp(2)
        w = max(dp(120), self.width - dp(4))

        with self.canvas:
            Color(0.05, 0.07, 0.09, 1)
            Rectangle(pos=self.pos, size=self.size)

            for r in range(CONFLUENCE_ROWS):
                top_y = (self.y + self.height) - row_gap - r * (strip_h + row_gap)
                bot_y = top_y - strip_h

                Color(0.98, 0.80, 0.08, 1)
                Rectangle(pos=(x1, bot_y), size=(w, strip_h))
                Color(0.86, 0.15, 0.15, 1)
                Line(rectangle=(x1, bot_y, w, strip_h), width=2.2)

                pad_x = dp(8)
                inner_w = max(dp(50), w - 2 * pad_x)
                slot_w = inner_w / CONFLUENCE_COLS

                for c in range(CONFLUENCE_COLS):
                    flat_idx = r * CONFLUENCE_COLS + c
                    if flat_idx >= len(self.marks):
                        break
                    is_hit = self.marks[flat_idx]
                    symbol = "OK" if is_hit else "X"
                    color = (0.08, 0.33, 0.18, 1) if is_hit else (0.60, 0.11, 0.11, 1)

                    m_lbl = Label(text=symbol, font_size=dp(font_sz), bold=True, color=color)
                    m_lbl.texture_update()
                    mw, mh = m_lbl.texture_size
                    cx = x1 + pad_x + (c + 0.5) * slot_w
                    cy = (top_y + bot_y) / 2.0
                    Color(1, 1, 1, 1)
                    Rectangle(texture=m_lbl.texture, pos=(cx - mw / 2.0, cy - mh / 2.0), size=(mw, mh))

            s_top_y = (self.y + self.height) - row_gap - CONFLUENCE_ROWS * (strip_h + row_gap)
            s_bot_y = s_top_y - strip_h
            s_mid_y = (s_top_y + s_bot_y) / 2.0

            Color(0.98, 0.80, 0.08, 1)
            Rectangle(pos=(x1, s_bot_y), size=(w, strip_h))
            Color(0.86, 0.15, 0.15, 1)
            Line(rectangle=(x1, s_bot_y, w, strip_h), width=2.2)

            total_rounds = len(self.marks)
            ok_count = sum(1 for m in self.marks if m)
            miss_count = total_rounds - ok_count

            left_lbl = Label(text=f"TOTAL: {total_rounds}", font_size=dp(sum_font_sz), bold=True, color=(0.06, 0.09, 0.16, 1))
            left_lbl.texture_update()
            lw, lh = left_lbl.texture_size
            Color(1, 1, 1, 1)
            Rectangle(texture=left_lbl.texture, pos=(x1 + dp(10), s_mid_y - lh / 2.0), size=(lw, lh))

            mid_lbl = Label(text=f"OK : {ok_count}", font_size=dp(sum_font_sz), bold=True, color=(0.08, 0.33, 0.18, 1))
            mid_lbl.texture_update()
            mw, mh = mid_lbl.texture_size
            Color(1, 1, 1, 1)
            Rectangle(texture=mid_lbl.texture, pos=(x1 + w / 2.0 - mw / 2.0, s_mid_y - mh / 2.0), size=(mw, mh))

            right_lbl = Label(text=f"X : {miss_count}", font_size=dp(sum_font_sz), bold=True, color=(0.60, 0.11, 0.11, 1))
            right_lbl.texture_update()
            rw, rh = right_lbl.texture_size
            Color(1, 1, 1, 1)
            Rectangle(texture=right_lbl.texture, pos=(x1 + w - rw - dp(10), s_mid_y - rh / 2.0), size=(rw, rh))


class ResetModal(ModalView):
    def __init__(self, on_select, **kwargs):
        super().__init__(size_hint=(0.86, 0.65), auto_dismiss=True, background_color=(0, 0, 0, 0.7), **kwargs)
        box = StyledBox(bg_color=(0.09, 0.11, 0.14, 1), border_color=(0.22, 0.74, 0.97, 1), border_w=2.0, orientation="vertical", padding=dp(12), spacing=dp(8))
        box.add_widget(Label(text="SELECT RESET OPTION", font_size=dp(15), bold=True, color=(0.97, 0.98, 0.99, 1)))

        b1 = Button(text="RESET % ONLY", background_normal="", background_color=(0.01, 0.52, 0.78, 1), color=(1, 1, 1, 1), bold=True)
        b1.bind(on_release=lambda *a: (self.dismiss(), on_select("pct")))
        box.add_widget(b1)

        b2 = Button(text="RESET ROUNDS ONLY", background_normal="", background_color=(0.85, 0.47, 0.02, 1), color=(1, 1, 1, 1), bold=True)
        b2.bind(on_release=lambda *a: (self.dismiss(), on_select("rounds")))
        box.add_widget(b2)

        b3 = Button(text="RESET ALL (ZERO)", background_normal="", background_color=(0.86, 0.15, 0.15, 1), color=(1, 1, 1, 1), bold=True)
        b3.bind(on_release=lambda *a: (self.dismiss(), on_select("all")))
        box.add_widget(b3)

        b4 = Button(text="CANCEL", background_normal="", background_color=(0.19, 0.21, 0.24, 1), color=(0.90, 0.92, 0.95, 1), bold=True)
        b4.bind(on_release=lambda *a: self.dismiss())
        box.add_widget(b4)

        self.add_widget(box)


class NoticeModal(ModalView):
    def __init__(self, msg, **kwargs):
        super().__init__(size_hint=(0.78, 0.28), auto_dismiss=True, background_color=(0, 0, 0, 0.7), **kwargs)
        box = StyledBox(bg_color=(0.09, 0.11, 0.14, 1), border_color=(0.95, 0.62, 0.04, 1), border_w=1.8, orientation="vertical", padding=dp(10), spacing=dp(8))
        box.add_widget(Label(text=msg, font_size=dp(13), bold=True, color=(1, 0.95, 0.75, 1)))
        ok_btn = Button(text="OK", size_hint_y=None, height=dp(38), background_normal="", background_color=(0.14, 0.52, 0.21, 1), color=(1, 1, 1, 1), bold=True)
        ok_btn.bind(on_release=lambda *a: self.dismiss())
        box.add_widget(ok_btn)
        self.add_widget(box)


class MushtaqMarwatApp(App):
    title = "Mushtaq Marwat"

    def build(self):
        Window.clearcolor = (0.05, 0.07, 0.09, 1)
        self.history_file = get_history_file_path(self.user_data_dir)
        self.history = trim_history(load_data(self.history_file), MAX_HISTORY)
        save_data(self.history_file, self.history)

        self.current_input = ""
        self.pct_zero_mode = False
        self.roadmap_scale = 1.0
        self._confluence_marks = []

        root = BoxLayout(orientation="vertical", padding=dp(5), spacing=dp(4))

        hdr = StyledBox(bg_color=(0.07, 0.09, 0.15, 1), border_color=(0.20, 0.25, 0.33, 1), size_hint_y=None, height=dp(26), padding=(dp(6), dp(2)))
        hdr.add_widget(Label(text="MUSHTAQ MARWAT  |  3-POCKET STATS", font_size=dp(10), bold=True, color=(0.22, 0.74, 0.97, 1), halign="left", valign="middle"))
        self.round_lbl = Label(text=f"R:{len(self.history)}/{MAX_HISTORY} | Z:0", font_size=dp(10), bold=True, color=(0.58, 0.64, 0.72, 1), halign="right", valign="middle")
        hdr.add_widget(self.round_lbl)
        root.add_widget(hdr)

        self.status_card = StyledBox(bg_color=(0.06, 0.09, 0.16, 1), border_color=(0.20, 0.25, 0.33, 1), border_w=1.8, orientation="vertical", size_hint_y=None, height=dp(54), padding=(dp(6), dp(3)), spacing=dp(1))
        self.target_lbl = Label(text="TARGET: --", font_size=dp(13), bold=True, color=(0.97, 0.98, 0.99, 1), size_hint_y=None, height=dp(19))
        self.streak_lbl = Label(text="MISS x0 | MAX MISS x0 | WIN x0", font_size=dp(10), bold=True, color=(0.58, 0.64, 0.72, 1), size_hint_y=None, height=dp(15))
        self.alert_lbl = Label(text="DEMO STATS ONLY (PAST DATA)", font_size=dp(9), bold=True, color=(0.39, 0.45, 0.55, 1), size_hint_y=None, height=dp(13))
        self.status_card.add_widget(self.target_lbl)
        self.status_card.add_widget(self.streak_lbl)
        self.status_card.add_widget(self.alert_lbl)
        root.add_widget(self.status_card)

        pockets_row = BoxLayout(orientation="horizontal", spacing=dp(5), size_hint_y=None, height=dp(94))
        self.pocket_cards = {}
        for col_num, title_range, key, bar_col in [
            ("1", "1-12", "1-12", (0.22, 0.74, 0.97, 1)),
            ("2", "13-24", "13-24", (0.29, 0.87, 0.50, 1)),
            ("3", "25-36", "25-36", (0.75, 0.52, 0.99, 1)),
        ]:
            card = PocketScoreCard(col_num, title_range, bar_col)
            self.pocket_cards[key] = card
            pockets_row.add_widget(card)
        root.add_widget(pockets_row)

        self.vote_box = StyledBox(bg_color=(0.16, 0.03, 0.05, 1), border_color=(0.94, 0.27, 0.27, 1), border_w=2.2, orientation="vertical", size_hint_y=None, height=dp(62), padding=(dp(6), dp(3)), spacing=dp(1))
        self.vote_box.add_widget(Label(text="INDICATOR VOTES", font_size=dp(10), bold=True, color=(0.99, 0.65, 0.65, 1), size_hint_y=None, height=dp(14)))
        self.vote_winner_lbl = Label(text="--", font_size=dp(16), bold=True, color=(1.0, 0.30, 0.30, 1), size_hint_y=None, height=dp(24))
        self.vote_detail_lbl = Label(text="1-12: 0 PTS  |  13-24: 0 PTS  |  25-36: 0 PTS", font_size=dp(10), bold=True, color=(1.0, 0.80, 0.80, 1), size_hint_y=None, height=dp(16))
        self.vote_box.add_widget(self.vote_winner_lbl)
        self.vote_box.add_widget(self.vote_detail_lbl)
        root.add_widget(self.vote_box)

        rm_box = StyledBox(bg_color=(0.07, 0.09, 0.15, 1), border_color=(0.15, 0.39, 0.92, 1), border_w=1.8, orientation="vertical", size_hint_y=None, height=dp(68), padding=(dp(5), dp(3)), spacing=dp(2))
        rm_hdr = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(22))
        rm_hdr.add_widget(Label(text="ROADMAP", font_size=dp(10), bold=True, color=(0.38, 0.65, 0.98, 1), halign="left", valign="middle"))
        self.rm_count_lbl = Label(text="0 NUMS", font_size=dp(9), bold=True, color=(0.58, 0.64, 0.72, 1), size_hint_x=None, width=dp(58))
        btn_minus = Button(text="-", size_hint=(None, None), size=(dp(26), dp(22)), background_normal="", background_color=(0.12, 0.16, 0.23, 1), bold=True)
        btn_plus = Button(text="+", size_hint=(None, None), size=(dp(26), dp(22)), background_normal="", background_color=(0.12, 0.16, 0.23, 1), bold=True)
        btn_minus.bind(on_release=self.on_roadmap_minus)
        btn_plus.bind(on_release=self.on_roadmap_plus)
        rm_hdr.add_widget(btn_minus)
        rm_hdr.add_widget(btn_plus)
        rm_hdr.add_widget(self.rm_count_lbl)
        rm_box.add_widget(rm_hdr)

        self.roadmap_view = RoadmapView(size_hint_y=None, height=dp(36))
        rm_box.add_widget(self.roadmap_view)
        root.add_widget(rm_box)

        pad_box = StyledBox(bg_color=(0.09, 0.11, 0.14, 1), border_color=(0.19, 0.21, 0.24, 1), orientation="vertical", size_hint_y=None, height=dp(116), padding=(dp(5), dp(3)), spacing=dp(2))
        top_ctrl = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(32), spacing=dp(4))
        self.display_lbl = Label(text="--", font_size=dp(13), bold=True, color=(1, 1, 1, 1), size_hint_x=None, width=dp(72))
        go_btn = Button(text="GO", background_normal="", background_color=(0.14, 0.52, 0.21, 1), color=(1, 1, 1, 1), bold=True)
        bk_btn = Button(text="DEL", size_hint_x=None, width=dp(46), background_normal="", background_color=(0.85, 0.21, 0.20, 1), color=(1, 1, 1, 1), font_size=dp(11), bold=True)
        rst_btn = Button(text="RESET", size_hint_x=None, width=dp(64), background_normal="", background_color=(0.60, 0.20, 0.07, 1), color=(1, 1, 1, 1), font_size=dp(11), bold=True)
        go_btn.bind(on_release=self.on_go)
        bk_btn.bind(on_release=self.on_clear_or_back)
        rst_btn.bind(on_release=lambda *a: ResetModal(self._apply_reset).open())
        top_ctrl.add_widget(self.display_lbl)
        top_ctrl.add_widget(go_btn)
        top_ctrl.add_widget(bk_btn)
        top_ctrl.add_widget(rst_btn)
        pad_box.add_widget(top_ctrl)

        grid = GridLayout(cols=6, spacing=dp(2), size_hint_y=None, height=dp(74))
        for k in ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", ",", "CLR"]:
            btn = Button(text=k, background_normal="", background_color=(0.13, 0.15, 0.18, 1), color=(0.94, 0.96, 0.98, 1), font_size=dp(12), bold=True)
            if k == "CLR":
                btn.bind(on_release=lambda *a: self.on_clear_all())
            else:
                btn.bind(on_release=lambda *a, tok=k: self.press_token(tok))
            grid.add_widget(btn)
        pad_box.add_widget(grid)
        root.add_widget(pad_box)

        self.strips_view = ConfluenceStripsView(size_hint_y=1)
        root.add_widget(self.strips_view)

        Clock.schedule_once(lambda *a: self.refresh_ui(), 0.05)
        return root

    def on_roadmap_minus(self, *args):
        self.roadmap_scale = max(0.85, round(self.roadmap_scale - 0.15, 2))
        self.draw_roadmap()

    def on_roadmap_plus(self, *args):
        self.roadmap_scale = min(1.55, round(self.roadmap_scale + 0.15, 2))
        self.draw_roadmap()

    def draw_roadmap(self):
        nums = [int(r["input"]) for r in self.history if isinstance(r.get("input"), int) and 0 <= int(r["input"]) <= 36]
        self.rm_count_lbl.text = f"{len(nums)} NUMS"
        self.roadmap_view.set_data(nums, self.roadmap_scale)

    def press_token(self, tok):
        if tok == ",":
            if self.current_input and not self.current_input.endswith(","):
                self.current_input += ","
        else:
            parts = self.current_input.split(",")
            if len(parts[-1]) < 2:
                self.current_input += tok
            else:
                self.current_input += "," + tok
        self.display_lbl.text = self.current_input if self.current_input else "--"

    def on_clear_or_back(self, *args):
        self.current_input = self.current_input[:-1]
        self.display_lbl.text = self.current_input if self.current_input else "--"

    def on_clear_all(self, *args):
        self.current_input = ""
        self.display_lbl.text = "--"

    def _parse_input(self):
        raw = self.current_input.strip()
        self.current_input = ""
        self.display_lbl.text = "--"
        if not raw:
            return []
        parsed = []
        for t in raw.split(","):
            t = t.strip()
            if not t:
                continue
            if not t.isdigit() or not (0 <= int(t) <= 36):
                NoticeModal("Enter valid numbers 0 to 36").open()
                return None
            parsed.append(int(t))
        return parsed

    def on_go(self, *args):
        nums = self._parse_input()
        if not nums:
            return
        self.pct_zero_mode = False
        for n in nums:
            next_r = (self.history[-1]["round"] + 1) if self.history else 1
            self.history.append({"round": next_r, "input": n})
            trim_history(self.history, MAX_HISTORY)
        save_data(self.history_file, self.history)
        self.refresh_ui()

    def _apply_reset(self, mode):
        if mode == "pct":
            self.pct_zero_mode = True
        elif mode in ("rounds", "all"):
            self.history = []
            self.current_input = ""
            self.pct_zero_mode = False
            self.display_lbl.text = "--"
            save_data(self.history_file, self.history)
        self.refresh_ui()

    def refresh_ui(self):
        seq = [
            int(r["input"]) for r in self.history
            if isinstance(r.get("input"), int) and 0 <= int(r["input"]) <= 36
        ]
        freq_p, gap_p, whl_p, sum_p, target_p, votes, vote_win, vote_tie, stats = compute_statistical_analysis(seq)
        cur_miss, max_miss, cur_ok, max_ok, last_hit, outcomes, confluence_marks = evaluate_streaks(seq)

        if self.pct_zero_mode or not seq:
            empty_p = {k: 0 for k in POCKET_KEYS}
            freq_p = gap_p = whl_p = sum_p = votes = empty_p
            target_p = vote_win = None
            vote_tie = False
            outcomes = []
            confluence_marks = []
            cur_miss = max_miss = cur_ok = max_ok = 0
            last_hit = None

        self._confluence_marks = confluence_marks

        for key, card in self.pocket_cards.items():
            card.update_card(
                int(sum_p.get(key, 0)),
                int(freq_p.get(key, 0)),
                int(gap_p.get(key, 0)),
                int(whl_p.get(key, 0)),
                target_p == key,
            )

        wins_total = sum(1 for x in outcomes if x)
        trials_total = len(outcomes)
        win_rate = int(round((wins_total / trials_total) * 100)) if trials_total > 0 else 0
        rate_txt = f" | W%:{win_rate}%({wins_total}/{trials_total})" if trials_total > 0 else ""

        if not seq or self.pct_zero_mode:
            self.target_lbl.text = "TARGET: ENTER ROUND NUMBER"
            self.target_lbl.color = (0.58, 0.64, 0.72, 1)
            self.streak_lbl.text = "MISS x0 | MAX MISS x0 | WIN x0"
            self.streak_lbl.color = (0.58, 0.64, 0.72, 1)
            self.alert_lbl.text = "DEMO STATS ONLY (PAST DATA)"
            self.status_card.set_style(border_color=(0.20, 0.25, 0.33, 1))
        elif target_p is None:
            self.target_lbl.text = "TARGET: TIE (WAIT)"
            self.target_lbl.color = (0.98, 0.80, 0.08, 1)
            self.streak_lbl.text = f"WAIT{rate_txt} | MISS x{cur_miss} | MAX MISS x{max_miss} | WIN x{cur_ok}"
            self.streak_lbl.color = (0.98, 0.80, 0.08, 1)
            self.status_card.set_style(border_color=(0.98, 0.80, 0.08, 1))
        else:
            t_score = sum_p[target_p]
            self.target_lbl.text = f"TARGET: POCKET {target_p} ({t_score}%)"
            self.target_lbl.color = (0.29, 0.87, 0.50, 1)
            if cur_miss > 0:
                st_txt = f"MISS x{cur_miss}{rate_txt} | MAX MISS x{max_miss} | MAX WIN x{max_ok}"
                st_fg = (0.97, 0.44, 0.44, 1)
                border_c = (0.97, 0.44, 0.44, 1)
            elif last_hit is True:
                win_tag = f"WIN x{cur_ok}" if cur_ok > 1 else "WIN"
                st_txt = f"{win_tag}{rate_txt} | MISS x0 | MAX MISS x{max_miss} | MAX WIN x{max_ok}"
                st_fg = (0.29, 0.87, 0.50, 1)
                border_c = (0.29, 0.87, 0.50, 1)
            else:
                st_txt = f"0 MISS{rate_txt} | MAX MISS x{max_miss} | MAX WIN x{max_ok}"
                st_fg = (0.22, 0.74, 0.97, 1)
                border_c = (0.29, 0.87, 0.50, 1)
            self.streak_lbl.text = st_txt
            self.streak_lbl.color = st_fg
            self.status_card.set_style(border_color=border_c)

        if cur_miss >= STOP_MISS_LIMIT:
            self.alert_lbl.text = f"STOP ALERT: {cur_miss} MISSES — PAUSE & REVIEW"
            self.alert_lbl.color = (0.99, 0.65, 0.65, 1)
        elif seq:
            d_map = stats.get("drought", {})
            self.alert_lbl.text = f"GAP -> 1-12:{d_map.get('1-12', 0)} | 13-24:{d_map.get('13-24', 0)} | 25-36:{d_map.get('25-36', 0)}"
            self.alert_lbl.color = (0.58, 0.64, 0.72, 1)

        v1 = int(votes.get("1-12", 0))
        v2 = int(votes.get("13-24", 0))
        v3 = int(votes.get("25-36", 0))
        self.vote_detail_lbl.text = f"1-12: {v1} PTS  |  13-24: {v2} PTS  |  25-36: {v3} PTS"

        if not seq or self.pct_zero_mode:
            self.vote_winner_lbl.text = "NO VOTES YET"
            self.vote_winner_lbl.color = (1.0, 0.42, 0.42, 1)
        elif vote_win:
            self.vote_winner_lbl.text = f"POCKET {vote_win}  ({int(votes.get(vote_win, 0))} PTS)"
            self.vote_winner_lbl.color = (1.0, 0.30, 0.30, 1)
        elif vote_tie:
            self.vote_winner_lbl.text = f"VOTE TIE ({max(v1, v2, v3)} PTS)"
            self.vote_winner_lbl.color = (1.0, 0.48, 0.48, 1)
        else:
            self.vote_winner_lbl.text = "--"
            self.vote_winner_lbl.color = (1.0, 0.42, 0.42, 1)

        z_cnt = stats.get("zero_count", 0) if seq else 0
        self.round_lbl.text = f"R:{len(seq)}/{MAX_HISTORY} | Z:{z_cnt}"
        self.draw_roadmap()
        self.strips_view.set_marks(self._confluence_marks)


if __name__ == "__main__":
    MushtaqMarwatApp().run()
