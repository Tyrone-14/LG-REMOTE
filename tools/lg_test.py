"""Standalone LG webOS test: pair with your real TV, then try commands.

Usage:   python tools/lg_test.py <TV_IP>
Needs:   pip install websockets      (already in your .venv)

First run: the TV shows an "Allow" prompt -> accept it with the TV's own remote.
The returned client key is saved to tools/lg_client_keys.json so you only pair once.
The registration message below is UNSIGNED (no "signed"/"signatures" blocks). Newer LG firmware
rejects the old signed test manifest with "403 Pairing rejected: blacklisted certificate detected".
"""
import asyncio
import copy
import json
import os
import ssl
import sys

import websockets

KEYFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lg_client_keys.json")

REGISTRATION = json.loads(r'''
{
  "type": "register",
  "id": "register_0",
  "payload": {
    "forcePairing": false,
    "manifest": {
      "appVersion": "1.1",
      "manifestVersion": 1,
      "permissions": [
        "LAUNCH",
        "LAUNCH_WEBAPP",
        "APP_TO_APP",
        "CLOSE",
        "TEST_OPEN",
        "TEST_PROTECTED",
        "CONTROL_AUDIO",
        "CONTROL_DISPLAY",
        "CONTROL_INPUT_JOYSTICK",
        "CONTROL_INPUT_MEDIA_RECORDING",
        "CONTROL_INPUT_MEDIA_PLAYBACK",
        "CONTROL_INPUT_TV",
        "CONTROL_POWER",
        "CONTROL_TV_SCREEN",
        "READ_APP_STATUS",
        "READ_CURRENT_CHANNEL",
        "READ_INPUT_DEVICE_LIST",
        "READ_NETWORK_STATE",
        "READ_RUNNING_APPS",
        "READ_TV_CHANNEL_LIST",
        "WRITE_NOTIFICATION_TOAST",
        "READ_POWER_STATE",
        "READ_COUNTRY_INFO",
        "CONTROL_INPUT_TEXT",
        "CONTROL_MOUSE_AND_KEYBOARD",
        "READ_INSTALLED_APPS",
        "READ_SETTINGS"
      ]
    },
    "pairingType": "PROMPT"
  }
}
''')


def load_keys():
    try:
        with open(KEYFILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_key(host, key):
    keys = load_keys()
    keys[host] = key
    with open(KEYFILE, "w") as f:
        json.dump(keys, f, indent=2)


def make_ssl():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # the TV uses a self-signed certificate
    return ctx


async def open_ws(url):
    if url.startswith("wss://"):
        return await websockets.connect(url, ssl=make_ssl(), open_timeout=8, max_size=None)
    return await websockets.connect(url, open_timeout=8, max_size=None)


class Tv:
    def __init__(self, host):
        self.host = host if ":" in host else host + ":3001"
        self.ws = None
        self.ptr = None
        self.n = 0

    async def connect(self):
        try:
            self.ws = await open_ws(f"wss://{self.host}")
        except Exception as exc:
            print(f"wss failed ({exc!r}); trying ws://...:3000")
            self.ws = await open_ws(f"ws://{self.host.split(':')[0]}:3000")
        key = load_keys().get(self.host)
        msg = copy.deepcopy(REGISTRATION)
        if key:
            msg["payload"]["client-key"] = key
        await self.ws.send(json.dumps(msg))
        while True:
            r = json.loads(await asyncio.wait_for(self.ws.recv(), 90))
            kind = r.get("type")
            if kind == "registered":
                save_key(self.host, r["payload"]["client-key"])
                print("Paired.")
                return
            if kind == "error":
                raise RuntimeError(f"Pairing failed: {r.get('error')}")
            print("Waiting... look at your TV and choose ACCEPT/ALLOW.")

    async def request(self, uri, payload=None):
        self.n += 1
        rid = f"req_{self.n}"
        await self.ws.send(json.dumps({"type": "request", "id": rid, "uri": "ssap://" + uri,
                                       "payload": payload or {}}))
        while True:
            r = json.loads(await asyncio.wait_for(self.ws.recv(), 10))
            if r.get("id") == rid:
                if r.get("type") == "error":
                    print("  TV error:", r.get("error"))
                else:
                    print("  TV replied:", json.dumps(r.get("payload", {}))[:300])
                return r

    async def button(self, name):
        if self.ptr is None:
            r = await self.request("com.webos.service.networkinput/getPointerInputSocket")
            self.ptr = await open_ws(r["payload"]["socketPath"])
        await self.ptr.send(f"type:button\nname:{name}\n\n")
        print("  sent button", name)

    async def toggle_mute(self):
        st = await self.request("audio/getStatus")
        muted = bool(st.get("payload", {}).get("mute"))
        await self.request("audio/setMute", {"mute": not muted})
        print("  muted ->", not muted)

    async def list_apps(self):
        r = await self.request("com.webos.applicationManager/listLaunchPoints")
        apps = r.get("payload", {}).get("launchPoints", [])
        if not apps:
            print("  launchPoints was empty; trying listApps instead")
            r = await self.request("com.webos.applicationManager/listApps")
            apps = r.get("payload", {}).get("apps", [])
        if not apps:
            print("  No apps returned (see the TV's reply above).")
        for a in apps:
            print(f"  {str(a.get('title', '?')):30s} {a.get('id')}")

    async def current_app(self):
        r = await self.request("com.webos.applicationManager/getForegroundAppInfo")
        print("  CURRENT APP ID:", r.get("payload", {}).get("appId"))

    async def power_off(self):
        if (await asyncio.to_thread(input, "  Really turn the TV OFF? (yes/no) ")).strip() == "yes":
            await self.request("system/turnOff")


def menu(tv):
    launch = lambda i: (lambda: tv.request("system.launcher/launch", {"id": i}))
    btn = lambda n: (lambda: tv.button(n))
    return [
        ("Show a toast on the TV (safest first test)",
         lambda: tv.request("system.notifications/createToast", {"message": "Hello from LG Remote"})),
        ("Volume up", lambda: tv.request("audio/volumeUp")),
        ("Volume down", lambda: tv.request("audio/volumeDown")),
        ("Mute toggle", tv.toggle_mute),
        ("Button UP", btn("UP")), ("Button DOWN", btn("DOWN")),
        ("Button LEFT", btn("LEFT")), ("Button RIGHT", btn("RIGHT")),
        ("Button OK (ENTER)", btn("ENTER")), ("Button BACK", btn("BACK")), ("Button HOME", btn("HOME")),
        ("Play", lambda: tv.request("media.controls/play")),
        ("Pause", lambda: tv.request("media.controls/pause")),
        ("Launch Netflix", launch("netflix")),
        ("Launch YouTube", launch("youtube.leanback.v4")),
        ("Launch Disney+", launch("com.disney.disneyplus-prod")),
        ("List installed apps (shows real app ids)", tv.list_apps),
        ("Show CURRENT app id (open an app on the TV first)", tv.current_app),
        ("Turn TV off", tv.power_off),
    ]


async def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    tv = Tv(sys.argv[1])
    await tv.connect()
    try:
        await run_menu(tv)
    finally:
        for sock in (tv.ptr, tv.ws):
            if sock:
                await sock.close()


async def run_menu(tv):
    items = menu(tv)
    while True:
        print("\n===== LG TV TEST =====")
        for i, (label, _) in enumerate(items, 1):
            print(f"{i:2d}. {label}")
        print(" 0. Quit")
        choice = (await asyncio.to_thread(input, "> ")).strip()
        if choice == "0" or choice == "":
            break
        if choice.isdigit() and 1 <= int(choice) <= len(items):
            try:
                await items[int(choice) - 1][1]()
            except Exception as exc:
                print("  Error:", repr(exc))
        else:
            print("Invalid choice.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        print("\nBye.")