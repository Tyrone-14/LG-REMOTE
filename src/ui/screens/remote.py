from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen

from controller.commands import Command
from controller.remote_controller import ConnState
from ui import theme as T
from ui.components import DPad, HoldButton, SoftButton, StatusPill, VolumeRocker

MAX_WIDTH = dp(430)  # phone-width column; stays centred if the window is wider

# (label, webOS app id, text colour). Text only, no logos.
APPS = [
    ("Netflix", "netflix", (0.93, 0.2, 0.25, 1)),
    ("YouTube", "youtube.leanback.v4", (1, 0.35, 0.35, 1)),
    ("Disney+", "com.disney.disneyplus-prod", (0.45, 0.62, 1, 1)),
]


class RemoteScreen(Screen):
    def __init__(self, controller, on_settings=None, **kw):
        super().__init__(**kw)
        self.ctl = controller
        self._online = False
        self._tv_on = True
        self._state = ConnState.DISCONNECTED
        send = lambda c: (lambda: self.ctl.send(c))

        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._bg = Rectangle(texture=T.vertical_gradient(T.BG2, T.BG), pos=self.pos, size=self.size)
        self.bind(pos=lambda *_: setattr(self._bg, "pos", self.pos),
                  size=lambda *_: setattr(self._bg, "size", self.size))

        # phone-width column
        root = BoxLayout(orientation="vertical", spacing=dp(8), size_hint=(None, 1),
                         pos_hint={"center_x": 0.5}, padding=[dp(22), dp(16), dp(22), dp(20)])
        self.add_widget(root)
        self.bind(width=lambda *_: setattr(root, "width", min(self.width, MAX_WIDTH)))
        root.width = min(Window_width_fallback(), MAX_WIDTH)

        # header
        header = BoxLayout(size_hint_y=0.08, spacing=dp(12))
        title = Label(text="LG Remote", font_size=sp(22), bold=True, color=T.TEXT,
                      halign="left", valign="middle")
        title.bind(size=lambda w, s: setattr(w, "text_size", s))
        header.add_widget(title)
        header.add_widget(SoftButton("Settings", on_action=on_settings, size_hint=(None, None),
                                     size=(dp(92), dp(40)), pos_hint={"center_y": 0.5}))
        self.power = HoldButton(on_confirm=self._power, size_hint=(None, None),
                                size=(dp(46), dp(46)), pos_hint={"center_y": 0.5})
        header.add_widget(self.power)
        root.add_widget(header)

        # status pill
        pill_row = AnchorLayout(size_hint_y=0.07)
        self.pill = StatusPill(on_tap=on_settings)
        pill_row.add_widget(self.pill)
        root.add_widget(pill_row)
        self.info = Label(text="", font_size=sp(12), color=T.TEXT2, size_hint_y=0.04,
                          halign="center", valign="middle")
        self.info.bind(size=lambda w, s: setattr(w, "text_size", s))
        root.add_widget(self.info)

        # controls (dimmed + disabled when offline)
        self.controls = BoxLayout(orientation="vertical", size_hint_y=0.81, spacing=dp(10))
        root.add_widget(self.controls)

        dpad_zone = AnchorLayout(size_hint_y=0.45)
        self.dpad = DPad(on_key=lambda c: self.ctl.send(c), size_hint=(None, None))
        dpad_zone.add_widget(self.dpad)
        dpad_zone.bind(size=lambda z, s: setattr(
            self.dpad, "size", (min(s) * 0.98, min(s) * 0.98)))
        self.controls.add_widget(dpad_zone)

        nav = BoxLayout(size_hint_y=0.10, spacing=dp(16), padding=[dp(24), 0])
        for text, cmd in (("Back", Command.BACK), ("Home", Command.HOME)):
            nav.add_widget(SoftButton(text, on_action=send(cmd), size_hint=(1, None),
                                      height=dp(48), pos_hint={"center_y": 0.5}))
        self.controls.add_widget(nav)

        # streaming app shortcuts
        apps = BoxLayout(size_hint_y=0.10, spacing=dp(10))
        for name, app_id, color in APPS:
            b = SoftButton(name, on_action=(lambda a=app_id: self.ctl.launch_app(a)),
                           size_hint=(1, None), height=dp(44), pos_hint={"center_y": 0.5})
            b.label.color = color
            b.label.font_size = sp(13)
            apps.add_widget(b)
        self.controls.add_widget(apps)

        bottom = BoxLayout(size_hint_y=0.35, spacing=dp(16))
        bottom.add_widget(VolumeRocker(on_up=send(Command.VOLUME_UP), on_down=send(Command.VOLUME_DOWN),
                                       size_hint=(None, 1), width=dp(84)))
        col = BoxLayout(orientation="vertical", spacing=dp(12))
        self.mute = SoftButton("Mute", on_action=self._toggle_mute)
        self.play = SoftButton("Play / Pause", on_action=send(Command.PLAY_PAUSE))
        col.add_widget(self.mute)
        col.add_widget(self.play)
        bottom.add_widget(col)
        self.controls.add_widget(bottom)

        # disconnected overlay action
        self.turn_on = SoftButton("Turn on TV", on_action=self.ctl.power_on, active=True,
                                  size_hint=(None, None), size=(dp(240), dp(54)),
                                  pos_hint={"center_x": 0.5, "y": 0.13}, opacity=0, disabled=True)
        self.add_widget(self.turn_on)
        self.reconnect = SoftButton("Reconnect", on_action=self.ctl.connect,
                                    size_hint=(None, None), size=(dp(240), dp(54)),
                                    pos_hint={"center_x": 0.5, "y": 0.04}, opacity=0, disabled=True)
        self.add_widget(self.reconnect)

        self.ctl.subscribe(lambda s, n: Clock.schedule_once(lambda dt: self._apply(s, n)))
        self.ctl.subscribe_tv(lambda st: Clock.schedule_once(lambda dt: self._apply_tv(st)))
        self._apply(self.ctl.state, self.ctl.tv_name)

        # first-frame fix: redraw everything once layout has settled, and on every resize
        self.bind(size=lambda *_: Clock.schedule_once(self._refresh_all, 0))
        Clock.schedule_once(self._refresh_all, 0)
        Clock.schedule_once(self._refresh_all, 0.25)

    def _refresh_all(self, *_):
        for w in self.walk(restrict=True):
            f = getattr(w, "_draw", None)
            if callable(f):
                f()

    def _refresh_enabled(self):
        on = self._online and self._tv_on
        self.controls.opacity = 1 if on else 0.35
        self.controls.disabled = not on
        # power: hold = turn OFF when connected, turn ON (Wake-on-LAN) when disconnected
        self.power.disabled = self._state in (ConnState.CONNECTING, ConnState.PAIRING)

    def _apply_tv(self, st):
        if "power" in st:
            self._tv_on = bool(st["power"])
        if "muted" in st:
            self.mute.active = bool(st["muted"])
        if "playing" in st:
            self.play.label.text = "Pause" if st["playing"] else "Play"
        if not self._tv_on:
            self.info.text = "TV is off"
        else:
            parts = []
            if st.get("muted"):
                parts.append("Muted")
            elif st.get("volume") is not None:
                parts.append(f"Volume {st['volume']}")
            if st.get("screen"):
                name = str(st["screen"])
                parts.append(name.capitalize() if name.islower() else name)
            self.info.text = "  \u00b7  ".join(parts)
        self._refresh_enabled()

    def _power(self):
        if self.ctl.state is ConnState.CONNECTED:
            self.ctl.send(Command.POWER)
        else:
            self.ctl.power_on()

    def _toggle_mute(self):
        self.mute.active = not self.mute.active
        self.ctl.send(Command.MUTE)

    def _apply(self, state, name):
        self.pill.tv_name, self.pill.state = name, state
        self._state = state
        self._online = state is ConnState.CONNECTED
        if not self._online:
            self.info.text = self.ctl.last_error
        self._refresh_enabled()
        offline = state is ConnState.DISCONNECTED
        for b in (self.reconnect, self.turn_on):
            b.opacity = 1 if offline else 0
            b.disabled = not offline


def Window_width_fallback():
    from kivy.core.window import Window
    return Window.width