import math

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, Mesh, RoundedRectangle, Triangle
from kivy.metrics import dp, sp
from kivy.properties import NumericProperty, ObjectProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from controller.commands import Command
from controller.remote_controller import ConnState
from ui import theme as T


# ---------- helpers ----------
def haptic(ms=10):
    try:
        from plyer import vibrator
        vibrator.vibrate(ms / 1000)
    except Exception:
        pass


def make_label(text, size, color=T.TEXT, bold=True):
    return Label(text=text, font_size=sp(size), bold=bold, color=color,
                 size_hint=(None, None), halign="center", valign="middle")


def put(label, cx, cy, w, h):
    label.size = (w, h)
    label.text_size = (w, h)
    label.center = (cx, cy)


class Repeater:
    """Fires once immediately; optionally repeats while held."""

    def __init__(self):
        self._ev = None

    def start(self, fn, repeat=False, ms=10):
        haptic(ms)
        fn()
        if repeat:
            self._ev = Clock.schedule_once(lambda dt: self._loop(fn), 0.4)

    def _loop(self, fn):
        self._ev = Clock.schedule_interval(lambda dt: fn(), 0.12)

    def stop(self):
        if self._ev:
            self._ev.cancel()
            self._ev = None


# ---------- buttons ----------
class SoftButton(ButtonBehavior, Widget):
    """Pill or circle (radius = half the shorter side). Used for Back, Home, Mute, Play, Settings."""

    active = ObjectProperty(False)

    def __init__(self, text="", on_action=None, repeat=False, **kw):
        super().__init__(always_release=True, **kw)
        self.on_action = on_action
        self.repeat = repeat
        self._rep = Repeater()
        self.label = make_label(text, 14)
        self.add_widget(self.label)
        self.bind(pos=self._draw, size=self._draw, state=self._draw, active=self._draw)

    def on_press(self):
        if self.on_action:
            self._rep.start(self.on_action, self.repeat)

    def on_release(self):
        self._rep.stop()

    def _draw(self, *_):
        k = 0.95 if self.state == "down" else 1
        w, h = self.width * k, self.height * k
        x, y = self.center_x - w / 2, self.center_y - h / 2
        r = min(w, h) / 2
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*(T.ACCENT if self.active else T.RAISED if self.state == "down" else T.SURFACE))
            RoundedRectangle(pos=(x, y), size=(w, h), radius=[r])
            Color(*T.HAIRLINE)
            Line(rounded_rectangle=(x, y, w, h, r), width=1)
        put(self.label, self.center_x, self.center_y, self.width, self.height)


class DPad(Widget):
    """Circular pad. One widget, angle-based hit testing, centre OK disc."""

    active = ObjectProperty(None, allownone=True)
    ANG = {Command.RIGHT: 0, Command.UP: 90, Command.LEFT: 180, Command.DOWN: 270}
    OK_HIT = 0.38

    def __init__(self, on_key=None, **kw):
        super().__init__(**kw)
        self.on_key = on_key
        self._rep = Repeater()
        self.ok_label = make_label("OK", 22)
        self.add_widget(self.ok_label)
        self.bind(pos=self._draw, size=self._draw, active=self._draw)

    @property
    def R(self):
        return min(self.width, self.height) / 2

    def _hit(self, x, y):
        dx, dy = x - self.center_x, y - self.center_y
        r = math.hypot(dx, dy)
        if r > self.R:
            return None
        if r < self.R * self.OK_HIT:
            return Command.OK
        if abs(dx) > abs(dy):
            return Command.RIGHT if dx > 0 else Command.LEFT
        return Command.UP if dy > 0 else Command.DOWN

    def on_touch_down(self, touch):
        key = self._hit(*touch.pos)
        if key is None or self.disabled:
            return False
        touch.grab(self)
        self.active = key
        self._rep.start(lambda: self.on_key and self.on_key(key),
                        repeat=key is not Command.OK, ms=20 if key is Command.OK else 10)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            self._rep.stop()
            self.active = None
            return True
        return False

    def _wedge(self, deg, r0, r1, n=14):
        cx, cy = self.center
        v = []
        for i in range(n + 1):
            a = math.radians(deg - 45 + 90 * i / n)
            c, s = math.cos(a), math.sin(a)
            v += [cx + c * r0, cy + s * r0, 0, 0, cx + c * r1, cy + s * r1, 0, 0]
        Mesh(vertices=v, indices=list(range(2 * (n + 1))), mode="triangle_strip")

    def _draw(self, *_):
        R, (cx, cy) = self.R, self.center
        okr = R * 0.34
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*T.SURFACE)
            Ellipse(pos=(cx - R, cy - R), size=(2 * R, 2 * R))
            Color(*T.HAIRLINE)
            Line(circle=(cx, cy, R), width=1)
            if self.active in self.ANG:
                Color(*T.ACCENT[:3], 0.35)
                self._wedge(self.ANG[self.active], R * self.OK_HIT, R)
            for cmd, deg in self.ANG.items():
                a = math.radians(deg)
                ux, uy = math.cos(a), math.sin(a)
                px, py = -uy, ux
                bx, by, s = cx + ux * R * 0.69, cy + uy * R * 0.69, R * 0.07
                Color(*(T.TEXT if self.active == cmd else T.TEXT2))
                Triangle(points=[bx + ux * s, by + uy * s,
                                 bx - ux * s + px * s * 1.2, by - uy * s + py * s * 1.2,
                                 bx - ux * s - px * s * 1.2, by - uy * s - py * s * 1.2])
            if self.active is Command.OK:
                Color(*T.ACCENT_HI[:3], 0.25)
                Ellipse(pos=(cx - okr * 1.18, cy - okr * 1.18), size=(okr * 2.36, okr * 2.36))
            Color(*(T.ACCENT_HI if self.active is Command.OK else T.ACCENT))
            Ellipse(pos=(cx - okr, cy - okr), size=(2 * okr, 2 * okr))
        put(self.ok_label, cx, cy, 2 * okr, 2 * okr)


class VolumeRocker(Widget):
    """Vertical pill: top half = +, bottom half = -. Holds repeat."""

    active = StringProperty("")

    def __init__(self, on_up=None, on_down=None, **kw):
        super().__init__(**kw)
        self.on_up, self.on_down = on_up, on_down
        self._rep = Repeater()
        self.plus = make_label("+", 30)
        self.minus = make_label("\u2212", 30)
        self.title = make_label("VOL", 11, T.TEXT2)
        for w in (self.plus, self.minus, self.title):
            self.add_widget(w)
        self.bind(pos=self._draw, size=self._draw, active=self._draw)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos) or self.disabled:
            return False
        touch.grab(self)
        up = touch.y > self.center_y
        self.active = "up" if up else "down"
        self._rep.start(self.on_up if up else self.on_down, repeat=True)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            self._rep.stop()
            self.active = ""
            return True
        return False

    def _draw(self, *_):
        x, y, w, h = *self.pos, *self.size
        r = w / 2
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*T.SURFACE)
            RoundedRectangle(pos=(x, y), size=(w, h), radius=[r])
            Color(*T.HAIRLINE)
            Line(rounded_rectangle=(x, y, w, h, r), width=1)
            if self.active:
                Color(*T.RAISED)
                half = h / 2
                RoundedRectangle(pos=(x, y + half if self.active == "up" else y), size=(w, half),
                                 radius=[r, r, 0, 0] if self.active == "up" else [0, 0, r, r])
        put(self.plus, self.center_x, y + h * 0.78, w, h * 0.3)
        put(self.minus, self.center_x, y + h * 0.22, w, h * 0.3)
        put(self.title, self.center_x, self.center_y, w, h * 0.2)


class HoldButton(Widget):
    """Power button: hold ~0.45 s to confirm; a ring fills while held."""

    progress = NumericProperty(0)

    def __init__(self, on_confirm=None, hold=0.45, **kw):
        super().__init__(**kw)
        self.on_confirm, self.hold = on_confirm, hold
        self.bind(pos=self._draw, size=self._draw, progress=self._draw)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos) or self.disabled:
            return False
        touch.grab(self)
        haptic(10)
        anim = Animation(progress=1, duration=self.hold)
        anim.bind(on_complete=self._done)
        anim.start(self)
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            Animation.cancel_all(self, "progress")
            self.progress = 0
            return True
        return False

    def _done(self, *_):
        haptic(40)
        self.progress = 0
        if self.on_confirm:
            self.on_confirm()

    def _draw(self, *_):
        cx, cy = self.center
        r = min(self.size) / 2
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*T.SURFACE)
            Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
            Color(*T.DANGER[:3], 0.3)
            Line(circle=(cx, cy, r - dp(1)), width=dp(1.2))
            if self.progress > 0:
                Color(*T.DANGER)
                Line(circle=(cx, cy, r - dp(1), 0, 360 * self.progress), width=dp(2.5))
            Color(*T.DANGER)
            Line(circle=(cx, cy, r * 0.36, 35, 325), width=dp(2))
            Line(points=[cx, cy + r * 0.12, cx, cy + r * 0.5], width=dp(2))


class StatusPill(Widget):
    state = ObjectProperty(ConnState.DISCONNECTED)
    tv_name = StringProperty("")
    dot_alpha = NumericProperty(1)

    TEXT = {ConnState.CONNECTING: "Connecting\u2026", ConnState.PAIRING: "Approve on your TV",
            ConnState.DISCONNECTED: "Disconnected"}
    COLOR = {ConnState.CONNECTED: T.SUCCESS, ConnState.CONNECTING: T.WARNING,
             ConnState.PAIRING: T.WARNING, ConnState.DISCONNECTED: T.DANGER}

    def __init__(self, on_tap=None, **kw):
        super().__init__(size_hint=(None, None), **kw)
        self.on_tap = on_tap
        self.height = dp(34)
        self.label = make_label("", 13, T.TEXT, bold=False)
        self.add_widget(self.label)
        self.label.bind(texture_size=self._fit)
        self.bind(pos=self._draw, size=self._draw, dot_alpha=self._draw, state=self._refresh,
                  tv_name=self._refresh)
        self._refresh()

    def _text(self):
        if self.state is ConnState.CONNECTED:
            return f"{self.tv_name} \u00b7 Connected"
        return self.TEXT[self.state]

    def _refresh(self, *_):
        self.label.text = self._text()
        Animation.cancel_all(self, "dot_alpha")
        self.dot_alpha = 1
        if self.state in (ConnState.CONNECTED, ConnState.CONNECTING, ConnState.PAIRING):
            a = Animation(dot_alpha=0.3, duration=0.9, t="in_out_sine") + \
                Animation(dot_alpha=1, duration=0.9, t="in_out_sine")
            a.repeat = True
            a.start(self)
        self._draw()

    def _fit(self, *_):
        self.label.size = self.label.texture_size
        self.width = self.label.texture_size[0] + dp(46)
        self._draw()

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos) and self.on_tap:
            self.on_tap()
            return True
        return False

    def _draw(self, *_):
        x, y, w, h = *self.pos, *self.size
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*T.SURFACE)
            RoundedRectangle(pos=(x, y), size=(w, h), radius=[h / 2])
            Color(*T.HAIRLINE)
            Line(rounded_rectangle=(x, y, w, h, h / 2), width=1)
            Color(*self.COLOR[self.state][:3], self.dot_alpha)
            d = dp(8)
            Ellipse(pos=(x + dp(14), self.center_y - d / 2), size=(d, d))
        self.label.pos = (x + dp(30), self.center_y - self.label.height / 2)