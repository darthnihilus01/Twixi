"""Fluffy 60fps yellow triangle mascot window for Twixi (GTK3 + Cairo).

Features:
- Fluffy yellow fur triangle body (`clay_body.png`) with NO arms, NO legs, NO glasses, NO bowtie.
- Calm subtle breathing, blinking glossy dot eyes, rosy cheeks, and gentle mic-reactive mouth.
- Minimal dialogue card (NO status bar, NO online indicator, NO close button) that flashes
  replies for 3 seconds and disappears automatically.
"""

from __future__ import annotations

import json
import math
import random
import socket
import threading
import time
from pathlib import Path
from typing import Any

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
BODY_PNG = ASSETS_DIR / "clay_body.png"

VALID_STATES = ("idle", "listening", "thinking", "working", "needs_approval", "done", "error")
AUTO_DISMISS_MS = 3000


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * min(1.0, max(0.0, t))


class ClayMascotRig:
    """Calm 60fps rig for the fluffy yellow triangle mascot (no limbs)."""

    def __init__(self, body_surface: cairo.ImageSurface):
        self.body_surface = body_surface
        self.state = "idle"
        self.mic_level = 0.0
        self.smooth_mic = 0.0
        self.t = 0.0
        self.state_age = 0.0

        self._next_blink = 2.6
        self._blink_timer = 0.0

        self.p: dict[str, float] = {
            "body_y": 0.0,
            "tilt": 0.0,
            "squash_y": 1.0,
            "gaze_x": 0.0,
            "gaze_y": 0.0,
            "eye_scale": 1.0,
            "mouth_open": 0.0,
            "smile": 1.0,
        }

    def set_state(self, state: str) -> None:
        norm = state if state in VALID_STATES else "idle"
        if norm != self.state:
            self.state = norm
            self.state_age = 0.0

    def set_mic_level(self, level: float) -> None:
        self.mic_level = max(0.0, min(1.0, level))

    def step(self, dt: float) -> None:
        dt = min(0.05, max(0.004, dt))
        self.t += dt
        self.state_age += dt
        self.smooth_mic = _lerp(self.smooth_mic, self.mic_level, 12.0 * dt)
        self.mic_level = max(0.0, self.mic_level - dt * 2.5)

        self._next_blink -= dt
        if self._next_blink <= 0:
            self._blink_timer = 0.15
            self._next_blink = random.uniform(2.8, 5.2)
        blink_factor = 1.0
        if self._blink_timer > 0:
            self._blink_timer = max(0.0, self._blink_timer - dt)
            phase = self._blink_timer / 0.15
            blink_factor = 0.06 + 0.94 * abs(2.0 * phase - 1.0)

        t = self.t
        st = self.state

        tgt: dict[str, float] = {
            "body_y": math.sin(t * 1.5) * 0.6,
            "tilt": math.sin(t * 0.75) * 0.012,
            "squash_y": 1.0 + math.sin(t * 1.5 - 0.4) * 0.012,
            "gaze_x": math.sin(t * 0.45) * 1.0,
            "gaze_y": math.cos(t * 0.35) * 0.4,
            "eye_scale": blink_factor,
            "mouth_open": 0.0,
            "smile": 1.0,
        }

        if st == "listening":
            pulse = self.smooth_mic
            tgt["body_y"] = -1.0 - pulse * 1.2
            tgt["tilt"] = 0.05
            tgt["squash_y"] = 1.0 + pulse * 0.025
            tgt["gaze_x"] = 1.2
            tgt["gaze_y"] = -0.3
            tgt["eye_scale"] = blink_factor * 1.06
            tgt["mouth_open"] = 0.16 + pulse * 0.45
            tgt["smile"] = 0.75
        elif st == "thinking":
            tgt["body_y"] = -0.5
            tgt["tilt"] = -0.065
            tgt["squash_y"] = 1.01
            tgt["gaze_x"] = 2.0 + math.sin(t * 0.9) * 0.5
            tgt["gaze_y"] = -2.2
            tgt["eye_scale"] = blink_factor * 0.96
            tgt["mouth_open"] = 0.0
            tgt["smile"] = 0.2
        elif st == "working":
            tgt["body_y"] = math.sin(t * 2.4) * 0.7
            tgt["tilt"] = math.sin(t * 2.0) * 0.035
            tgt["squash_y"] = 1.0 + math.sin(t * 2.4) * 0.015
            tgt["gaze_x"] = math.sin(t * 1.8) * 1.6
            tgt["gaze_y"] = 0.8
            tgt["eye_scale"] = blink_factor * 0.95
            tgt["mouth_open"] = 0.0
            tgt["smile"] = 0.85
        elif st == "needs_approval":
            tgt["body_y"] = -1.2
            tgt["tilt"] = math.sin(t * 1.8) * 0.02
            tgt["squash_y"] = 1.01
            tgt["gaze_x"] = 0.0
            tgt["gaze_y"] = -0.4
            tgt["eye_scale"] = blink_factor * 1.08
            tgt["mouth_open"] = 0.25
            tgt["smile"] = 0.6
        elif st == "done":
            nod = math.sin(min(self.state_age, 1.2) * math.pi) * 2.2
            tgt["body_y"] = -nod
            tgt["tilt"] = 0.025 * math.sin(t * 1.5)
            tgt["squash_y"] = 1.0 + nod * 0.01
            tgt["gaze_x"] = 0.0
            tgt["gaze_y"] = -0.4
            tgt["eye_scale"] = blink_factor * 1.04
            tgt["mouth_open"] = 0.42
            tgt["smile"] = 1.25
        elif st == "error":
            decay = math.exp(-self.state_age * 2.2)
            wobble = math.sin(t * 16.0) * decay
            tgt["body_y"] = 0.0
            tgt["tilt"] = wobble * 0.09
            tgt["squash_y"] = 1.0
            tgt["gaze_x"] = wobble * 1.8
            tgt["gaze_y"] = 0.4
            tgt["eye_scale"] = blink_factor * 1.05
            tgt["mouth_open"] = 0.22
            tgt["smile"] = -0.7

        speed = 9.0 * dt
        for k, target_val in tgt.items():
            self.p[k] = _lerp(self.p[k], target_val, speed)

    def draw(self, cr: cairo.Context, width: float, height: float) -> None:
        scale = min(width, height) / 160.0
        cr.save()
        cr.translate(width / 2.0, height / 2.0)
        cr.scale(scale, scale)

        cx = 0.0
        ground_y = 60.0
        body_base_y = 54.0 + self.p["body_y"]
        sy = max(0.92, min(1.08, self.p["squash_y"]))
        sx = 1.0 / math.sqrt(sy)

        # Soft ground contact shadow
        air_height = max(0.0, -self.p["body_y"])
        shadow_scale = max(0.80, 1.0 - air_height * 0.02)
        shadow_alpha = max(0.16, 0.28 - air_height * 0.01)
        cr.save()
        cr.translate(cx, ground_y)
        cr.scale(shadow_scale, 0.22 * shadow_scale)
        pat = cairo.RadialGradient(0, 0, 2, 0, 0, 44)
        pat.add_color_stop_rgba(0, 0, 0, 0, shadow_alpha)
        pat.add_color_stop_rgba(1, 0, 0, 0, 0.0)
        cr.set_source(pat)
        cr.arc(0, 0, 44, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        # Fluffy yellow triangle body (no arms, no legs)
        cr.save()
        cr.translate(cx, body_base_y)
        cr.rotate(self.p["tilt"])
        cr.scale(sx, sy)

        body_draw_size = 122.0
        img_scale = body_draw_size / 256.0
        cr.save()
        cr.translate(-body_draw_size / 2.0, -body_draw_size + 6.0)
        cr.scale(img_scale, img_scale)
        cr.set_source_surface(self.body_surface, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.paint()
        cr.restore()

        # Soft rosy cheeks + larger soft longitudinal oval eyes (no white dots) + gentle mouth
        face_y = -42.0
        gx = self.p["gaze_x"]
        gy = self.p["gaze_y"]

        for ch_x in (-24.5, 24.5):
            cr.save()
            cr.translate(ch_x + gx * 0.35, face_y + 10.5 + gy * 0.25)
            cr.scale(1.4, 0.85)
            cheek_pat = cairo.RadialGradient(0, 0, 0.5, 0, 0, 6.2)
            cheek_pat.add_color_stop_rgba(0, 0.96, 0.44, 0.38, 0.34)
            cheek_pat.add_color_stop_rgba(1, 0.96, 0.44, 0.38, 0.0)
            cr.set_source(cheek_pat)
            cr.arc(0, 0, 6.2, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

        eye_h = max(0.08, self.p["eye_scale"])
        eye_rx = 5.4
        eye_ry = 8.0
        for ex in (-14.5, 14.5):
            cr.save()
            cr.translate(ex + gx, face_y + gy)
            cr.scale(eye_rx, eye_ry * eye_h)
            eye_pat = cairo.RadialGradient(0, 0, 0.55, 0, 0, 1.0)
            eye_pat.add_color_stop_rgba(0, 0.12, 0.10, 0.09, 0.96)
            eye_pat.add_color_stop_rgba(0.82, 0.12, 0.10, 0.09, 0.92)
            eye_pat.add_color_stop_rgba(1.0, 0.12, 0.10, 0.09, 0.0)
            cr.set_source(eye_pat)
            cr.arc(0, 0, 1.0, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

        mouth_y = face_y + 13.5 + gy * 0.4
        mouth_open = self.p["mouth_open"]
        smile = self.p["smile"]
        cr.save()
        cr.translate(gx * 0.6, mouth_y)
        if mouth_open > 0.18:
            mw = 5.2
            mh = 3.8 * mouth_open + 1.1
            cr.move_to(-mw, -0.8)
            if smile >= 0:
                cr.curve_to(-mw * 0.5, mh * 1.4, mw * 0.5, mh * 1.4, mw, -0.8)
                cr.close_path()
                cr.set_source_rgba(0.22, 0.14, 0.12, 0.90)
                cr.fill()
                if smile > 0.9:
                    cr.arc(0, mh * 0.42, 2.0, 0, math.pi)
                    cr.set_source_rgba(0.90, 0.45, 0.45, 0.85)
                    cr.fill()
            else:
                cr.arc(0, 1.0, 2.6, 0, 2 * math.pi)
                cr.set_source_rgba(0.22, 0.14, 0.12, 0.90)
                cr.fill()
        else:
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.1)
            cr.set_source_rgba(0.22, 0.16, 0.14, 0.88)
            curve = smile * 3.8
            cr.move_to(-4.8, 0.0)
            cr.curve_to(-1.8, curve, 1.8, curve, 4.8, 0.0)
            cr.stroke()
        cr.restore()

        cr.restore()
        cr.restore()


class ClayMascotWindow(Gtk.Window):
    """Compact frameless transparent window with a 3-second auto-hiding dialogue box."""

    def __init__(self, socket_path: str):
        super().__init__(title="Twixi")
        self.socket_path = socket_path
        self._pending_approval: dict[str, Any] | None = None
        self._bubble_open = False
        self._hide_timer_id: int = 0
        self._sock_out: socket.socket | None = None
        self._drag_origin: tuple[float, float] | None = None
        self._last_tick = time.monotonic()

        if not BODY_PNG.exists():
            raise RuntimeError(f"Missing body asset: {BODY_PNG}")
        self._body_surface = cairo.ImageSurface.create_from_png(str(BODY_PNG))
        self.rig = ClayMascotRig(self._body_surface)

        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_keep_above(True)
        self.stick()
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.set_margin_top(4)
        root.set_margin_bottom(2)
        root.set_margin_start(6)
        root.set_margin_end(6)

        # Minimal frosted dialogue card (no status bar, no close button)
        self.bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.bubble.set_app_paintable(True)
        self.bubble.set_size_request(260, -1)
        self.bubble.connect("draw", self._on_draw_bubble)

        bubble_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bubble_box.set_margin_top(14)
        bubble_box.set_margin_bottom(22)
        bubble_box.set_margin_start(16)
        bubble_box.set_margin_end(16)

        self.body_lbl = Gtk.Label(label="Ready.")
        self.body_lbl.set_xalign(0.0)
        self.body_lbl.set_line_wrap(True)
        self.body_lbl.set_max_width_chars(34)
        self.body_lbl.get_style_context().add_class("twixi-body-lbl")

        self.btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.approve_btn = Gtk.Button(label="Approve")
        self.deny_btn = Gtk.Button(label="Deny")
        self.approve_btn.get_style_context().add_class("twixi-approve-btn")
        self.deny_btn.get_style_context().add_class("twixi-deny-btn")
        self.approve_btn.connect("clicked", lambda _b: self._send_approval(True))
        self.deny_btn.connect("clicked", lambda _b: self._send_approval(False))
        self.btn_row.pack_end(self.approve_btn, False, False, 0)
        self.btn_row.pack_end(self.deny_btn, False, False, 0)

        bubble_box.pack_start(self.body_lbl, False, False, 0)
        bubble_box.pack_start(self.btn_row, False, False, 0)
        self.bubble.add(bubble_box)

        css = Gtk.CssProvider()
        css.load_from_data(
            b"""
            .twixi-body-lbl {
                color: #e5e7eb;
                font-size: 13px;
            }
            .twixi-approve-btn {
                background-image: none;
                background-color: #16a34a;
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 5px 14px;
                font-size: 12px;
                font-weight: 600;
                box-shadow: none;
            }
            .twixi-approve-btn:hover { background-color: #22c55e; }
            .twixi-deny-btn {
                background-image: none;
                background-color: rgba(239, 68, 68, 0.18);
                color: #fca5a5;
                border: 1px solid rgba(239, 68, 68, 0.35);
                border-radius: 8px;
                padding: 5px 14px;
                font-size: 12px;
                font-weight: 600;
                box-shadow: none;
            }
            .twixi-deny-btn:hover { background-color: rgba(239, 68, 68, 0.30); }
            """
        )
        Gtk.StyleContext.add_provider_for_screen(
            screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Compact 110x110 mascot canvas
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(110, 110)
        self.canvas.set_halign(Gtk.Align.END)
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.canvas.connect("draw", self._on_draw_canvas)
        self.canvas.connect("button-press-event", self._on_press)
        self.canvas.connect("button-release-event", self._on_release)

        root.pack_start(self.bubble, False, False, 0)
        root.pack_start(self.canvas, False, False, 0)
        self.add(root)

        self.connect("draw", self._on_draw_window)
        self.connect("destroy", self._on_destroy)

        GLib.timeout_add(16, self._tick)
        threading.Thread(target=self._ipc_loop, daemon=True).start()

    def _on_destroy(self, _w: Any) -> None:
        if self._hide_timer_id:
            GLib.source_remove(self._hide_timer_id)
            self._hide_timer_id = 0
        if Gtk.main_level() > 0:
            Gtk.main_quit()

    def _on_draw_window(self, _widget: Any, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _on_draw_bubble(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = widget.get_allocation()
        x, y = 4.0, 4.0
        w = max(40.0, float(alloc.width) - 8.0)
        h = max(36.0, float(alloc.height) - 16.0)
        r = 14.0
        tail_x = w + x - 44.0

        def _trace_card(ox: float = 0.0, oy: float = 0.0) -> None:
            cr.new_sub_path()
            cr.arc(x + ox + w - r, y + oy + r, r, -math.pi / 2, 0)
            cr.arc(x + ox + w - r, y + oy + h - r, r, 0, math.pi / 2)
            cr.line_to(tail_x + ox + 8.0, y + oy + h)
            cr.line_to(tail_x + ox, y + oy + h + 8.0)
            cr.line_to(tail_x + ox - 8.0, y + oy + h)
            cr.arc(x + ox + r, y + oy + h - r, r, math.pi / 2, math.pi)
            cr.arc(x + ox + r, y + oy + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        for pad, alpha in ((2.5, 0.16), (1.2, 0.24)):
            _trace_card(0.0, pad)
            cr.set_source_rgba(0.0, 0.0, 0.0, alpha)
            cr.fill()

        _trace_card()
        cr.set_source_rgba(0.075, 0.082, 0.114, 0.95)
        cr.fill_preserve()

        cr.set_line_width(1.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.13)
        cr.stroke()
        return False

    def _on_draw_canvas(self, widget: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        alloc = widget.get_allocation()
        self.rig.draw(cr, float(alloc.width), float(alloc.height))
        return True

    def _tick(self) -> bool:
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now
        self.rig.step(dt)
        self.canvas.queue_draw()
        return True

    def _on_press(self, _w: Any, ev: Gdk.EventButton) -> bool:
        if ev.button == 1:
            self._drag_origin = (ev.x_root, ev.y_root)
            self.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)
        elif ev.button == 3:
            self._set_bubble(not self._bubble_open, auto_hide=True)
        return True

    def _on_release(self, _w: Any, ev: Gdk.EventButton) -> bool:
        if ev.button == 1 and self._drag_origin is not None:
            dx = abs(ev.x_root - self._drag_origin[0])
            dy = abs(ev.y_root - self._drag_origin[1])
            self._drag_origin = None
            if dx < 5 and dy < 5:
                self._set_bubble(not self._bubble_open, auto_hide=True)
        return True

    def _cancel_hide_timer(self) -> None:
        if self._hide_timer_id:
            GLib.source_remove(self._hide_timer_id)
            self._hide_timer_id = 0

    def _on_auto_hide(self) -> bool:
        self._hide_timer_id = 0
        if self._pending_approval is None:
            self._set_bubble(False, auto_hide=False)
        return False

    def _set_bubble(self, open_flag: bool, *, auto_hide: bool = True) -> None:
        self._cancel_hide_timer()
        self._bubble_open = open_flag
        self.bubble.set_visible(open_flag)
        if open_flag:
            show_app = self._pending_approval is not None
            self.btn_row.set_visible(show_app)
            if auto_hide and not show_app:
                self._hide_timer_id = GLib.timeout_add(AUTO_DISMISS_MS, self._on_auto_hide)
        else:
            self.resize(1, 1)

    def _send_cmd(self, payload: dict[str, Any]) -> None:
        if not self._sock_out:
            return
        try:
            self._sock_out.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        except OSError:
            pass

    def _send_approval(self, approved: bool) -> None:
        if not self._pending_approval:
            return
        aid = self._pending_approval.get("approval_id", "")
        self._pending_approval = None
        self._send_cmd({"cmd": "approve" if approved else "deny", "approval_id": aid})
        self.rig.set_state("working")
        self._set_bubble(False, auto_hide=False)

    def _apply_event(self, ev: dict[str, Any]) -> bool:
        etype = ev.get("event")
        if etype == "level":
            self.rig.set_mic_level(float(ev.get("value", 0.0)))
        elif etype == "state_changed":
            st = str(ev.get("state", "idle"))
            msg = str(ev.get("message", ""))
            self.rig.set_state(st)
            if msg:
                self.body_lbl.set_text(msg)
            if st in ("done", "error") and msg:
                self._set_bubble(True, auto_hide=True)
            elif st == "needs_approval":
                self._set_bubble(True, auto_hide=False)
        elif etype == "approval_required":
            self._pending_approval = ev
            self.rig.set_state("needs_approval")
            self.body_lbl.set_text(str(ev.get("reason", "Approve action?")))
            self._set_bubble(True, auto_hide=False)
        elif etype == "approval_resolved":
            self._pending_approval = None
        return False

    def _ipc_loop(self) -> None:
        while True:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.connect(self.socket_path)
                    self._sock_out = s
                    f = s.makefile("r", encoding="utf-8")
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        ev = json.loads(line)
                        GLib.idle_add(self._apply_event, ev)
            except OSError:
                self._sock_out = None
                time.sleep(2.0)


def run_mascot_preview(socket_path: str) -> None:
    win = ClayMascotWindow(socket_path)
    win.show_all()
    win.bubble.hide()
    win.resize(1, 1)
    Gtk.main()
