import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kivy.config import Config
from kivy.utils import platform

if platform not in ("android", "ios"):
    Config.set("graphics", "width", "390")
    Config.set("graphics", "height", "844")

from kivy.app import App
import logging

logging.getLogger("websockets").setLevel(logging.WARNING)
from kivy.core.window import Window
from kivy.uix.screenmanager import FadeTransition, ScreenManager

from controller.mock_ws_backend import MockWSBackend
from controller.webos_backend import WebOSBackend
from controller.remote_controller import RemoteController
from ui import theme as T
from ui.screens.remote import RemoteScreen


# Set the TV address here (a Discovery screen will replace this) or via: $env:LG_TV_IP="192.168.x.x"
TV_IP = os.environ.get("LG_TV_IP", "192.168.1.100")
# The app also learns MAC addresses after connecting; set LG_TV_MAC to override for Wake-on-LAN.
TV_MAC = os.environ.get("LG_TV_MAC", "")


class LgRemoteApp(App):
    title = "LG Remote"

    def build(self):
        Window.clearcolor = T.BG
        if platform not in ("android", "ios"):
            Window.size = (390, 844)
        if os.environ.get("LG_MOCK") == "1":
            backend = MockWSBackend()  # your mock_tv.py simulator
        else:
            backend = WebOSBackend(TV_IP, os.path.join(self.user_data_dir, "lg_keys.json"), mac=TV_MAC or None)
        self.ctl = RemoteController(backend)
        sm = ScreenManager(transition=FadeTransition(duration=0.2))
        sm.add_widget(RemoteScreen(self.ctl, on_settings=lambda: print("settings (stage 2)"), name="remote"))
        return sm

    def on_start(self):
        self.ctl.connect()


if __name__ == "__main__":
    LgRemoteApp().run()