"""Real LG webOS backend (SSAP over secure WebSocket), for the RemoteController.

* One persistent connection, run on its own asyncio thread.
* Buttons/volume/mute go over the fast "pointer input" socket and do not wait for replies.
* Volume, mute and the foreground app are pushed by the TV through subscriptions.
* UNSIGNED registration manifest: newer LG firmware rejects the old signed test manifest.
"""
import asyncio
import copy
import json
import os
import re
import socket
import ssl
import threading
import time

import websockets

from .commands import Command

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

BUTTONS = {
    Command.UP: "UP", Command.DOWN: "DOWN", Command.LEFT: "LEFT", Command.RIGHT: "RIGHT",
    Command.OK: "ENTER", Command.BACK: "BACK", Command.HOME: "HOME",
    Command.VOLUME_UP: "VOLUMEUP", Command.VOLUME_DOWN: "VOLUMEDOWN", Command.MUTE: "MUTE",
}

APP_NAMES = {
    "netflix": "Netflix",
    "youtube.leanback.v4": "YouTube",
    "com.disney.disneyplus-prod": "Disney+",
    "disneyplusph": "Disney+",
    "amazon": "Prime Video",
    "com.apple.appletv": "Apple TV",
    "com.wbd.stream": "HBO Max",
    "com.webos.app.home": "Home",
    "com.webos.app.livetv": "Live TV",
    "com.webos.app.browser": "Web Browser",
}


def _norm_mac(mac):
    h = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    return ":".join(h[i:i + 2] for i in range(0, 12, 2)).lower() if len(h) == 12 else None


def _ssl_ctx():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # the TV uses a self-signed certificate
    return ctx


class WebOSBackend:
    def __init__(self, host, key_path, name="LG TV", mac=None):
        self.host = host
        self.manual_mac = _norm_mac(mac)
        self.wol_port = 9
        self.wol_targets = ["255.255.255.255", host.rsplit(".", 1)[0] + ".255"]
        self.key_path = key_path
        self.name = name
        self._ssl = _ssl_ctx()
        self._loop = None
        self._ws = None
        self._ptr = None
        self._n = 0
        self._pending = {}
        self._subs = {}
        self._connected = False
        self._playing = True  # assumed; webOS has separate PLAY / PAUSE, no toggle
        self._on_state = self._on_disc = self._on_pair = None

    def set_callbacks(self, on_state=None, on_disconnect=None, on_pairing=None):
        self._on_state, self._on_disc, self._on_pair = on_state, on_disconnect, on_pairing

    # ---------- backend interface (called from controller worker threads) ----------
    def connect(self, patient=True):
        """patient=True may wait up to 90 s for you to press ALLOW on the TV (first pairing).
        patient=False is for background retries (e.g. while the TV boots) and gives up quickly."""
        self._call(self._connect(patient), 120 if patient else 25)
        return self.name

    def send(self, cmd):
        self._call(self._send(cmd), 5)

    def launch(self, app_id):
        self._call(self._request("system.launcher/launch", {"id": app_id}, wait=False), 5)

    def wake(self):
        """Wake-on-LAN: works while the TV is off/in standby (needs 'Turn on via Wi-Fi' on the TV)."""
        macs = [m for m in [self.manual_mac] + self._stored_macs() if m]
        if not macs:
            raise RuntimeError("TV MAC address unknown. Connect once while the TV is on, "
                               "or set TV_MAC in main.py.")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            for rnd in range(3):
                for mac in dict.fromkeys(macs):
                    packet = bytes.fromhex("ff" * 6 + mac.replace(":", "") * 16)
                    for target in self.wol_targets:
                        try:
                            sock.sendto(packet, (target, self.wol_port))
                        except OSError as exc:
                            print("WoL send failed:", target, exc)
                time.sleep(0.2)
        finally:
            sock.close()

    def close(self):
        if self._loop:
            self._call(self._teardown(), 5)

    # ---------- plumbing ----------
    def _call(self, coro, timeout):
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, daemon=True).start()
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return fut.result(timeout)
        except BaseException:
            fut.cancel()
            raise

    def _load_key(self):
        try:
            with open(self.key_path) as f:
                return json.load(f).get(self.host)
        except (OSError, ValueError):
            return None

    def _stored_macs(self):
        try:
            with open(self.key_path) as f:
                return json.load(f).get("mac:" + self.host, [])
        except (OSError, ValueError):
            return []

    def _learn_macs(self, payload):
        macs = []
        for iface in ("wiredInfo", "wifiInfo"):
            info = payload.get(iface)
            mac = _norm_mac(info.get("macAddress")) if isinstance(info, dict) else None
            if mac:
                macs.append(mac)
        if macs and macs != self._stored_macs():
            self._save_key(None, extra={"mac:" + self.host: macs})

    def _save_key(self, key, extra=None):
        try:
            with open(self.key_path) as f:
                keys = json.load(f)
        except (OSError, ValueError):
            keys = {}
        if key:
            keys[self.host] = key
        keys.update(extra or {})
        os.makedirs(os.path.dirname(os.path.abspath(self.key_path)), exist_ok=True)
        with open(self.key_path, "w") as f:
            json.dump(keys, f)

    def _emit(self, partial):
        if partial and self._on_state:
            self._on_state(partial)

    async def _open(self, url):
        kw = dict(open_timeout=8, max_size=None, ping_interval=None)
        if url.startswith("wss://"):
            kw["ssl"] = self._ssl
        return await websockets.connect(url, **kw)

    async def _teardown(self):
        self._connected = False
        for sock in (self._ptr, self._ws):
            if sock:
                try:
                    await sock.close()
                except Exception:
                    pass
        self._ptr = self._ws = None
        for fut in self._pending.values():
            if not fut.done():
                fut.cancel()
        self._pending.clear()
        self._subs.clear()

    async def _connect(self, patient=True):
        print(f"[tv] connecting to {self.host} ...")
        await self._teardown()
        ws = await self._open(f"wss://{self.host}:3001")
        try:
            msg = copy.deepcopy(REGISTRATION)
            key = self._load_key()
            if key:
                msg["payload"]["client-key"] = key
            await ws.send(json.dumps(msg))
            pairing = False
            while True:
                # A TV that is really on answers within a second or two. Only wait long once the
                # TV has shown the ALLOW prompt (any frame other than "registered" means that).
                try:
                    raw = await asyncio.wait_for(ws.recv(), 90 if pairing else 10)
                except asyncio.TimeoutError:
                    raise ConnectionError("Pairing timed out" if pairing else
                                          "TV accepted the connection but did not answer "
                                          "(it is probably off or in standby)")
                r = json.loads(raw)
                kind = r.get("type")
                if kind == "registered":
                    self._save_key(r["payload"]["client-key"])
                    break
                if kind == "error":
                    raise RuntimeError(r.get("error"))
                if not patient:
                    raise ConnectionError("TV is asking to pair; open the app normally to approve it")
                pairing = True
                print("[tv] waiting for you to press ALLOW on the TV ...")
                if self._on_pair:
                    self._on_pair()
        except BaseException:
            try:
                await ws.close()
            except BaseException:
                pass
            raise
        print("[tv] connected")
        self._ws = ws
        self._connected = True
        asyncio.ensure_future(self._read_loop(ws))
        self._emit({"power": True})
        await self._request("audio/getStatus", {}, wait=False, handler=self._audio)
        await self._request("com.webos.applicationManager/getForegroundAppInfo", {},
                            wait=False, handler=self._foreground)
        try:  # remember the TV's MAC address so Wake-on-LAN works later
            r = await self._request("com.webos.service.connectionmanager/getinfo")
            self._learn_macs(r.get("payload", {}))
        except Exception as exc:
            print("could not read the TV's MAC address:", exc)

    async def _read_loop(self, ws):
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                rid = msg.get("id")
                handler = self._subs.get(rid)
                if handler:
                    try:
                        handler(msg.get("payload") or {})
                    except Exception as exc:
                        print("subscription handler error:", exc)
                    continue
                fut = self._pending.pop(rid, None)
                if fut and not fut.done():
                    fut.set_result(msg)
        except Exception:
            pass
        finally:
            if ws is self._ws and self._connected:
                self._connected = False
                for fut in self._pending.values():
                    if not fut.done():
                        fut.cancel()
                self._pending.clear()
                if self._on_disc:
                    self._on_disc()

    async def _request(self, uri, payload=None, wait=True, handler=None):
        if not self._connected:
            raise ConnectionError("Not connected to the TV")
        self._n += 1
        rid = f"req_{self._n}"
        msg = {"type": "subscribe" if handler else "request", "id": rid,
               "uri": "ssap://" + uri, "payload": payload or {}}
        fut = None
        if handler:
            self._subs[rid] = handler
        elif wait:
            fut = asyncio.get_running_loop().create_future()
            self._pending[rid] = fut
        await self._ws.send(json.dumps(msg))
        if fut:
            return await asyncio.wait_for(fut, 10)

    # ---------- state pushed by the TV ----------
    def _audio(self, p):
        vs = p.get("volumeStatus") or {}
        vol = p.get("volume", vs.get("volume"))
        muted = p.get("mute", vs.get("muteStatus"))
        out = {}
        if vol is not None:
            out["volume"] = vol
        if muted is not None:
            out["muted"] = bool(muted)
        self._emit(out)

    def _foreground(self, p):
        app = p.get("appId")
        if app is not None:
            self._emit({"screen": APP_NAMES.get(app, app or "Home")})

    # ---------- commands ----------
    async def _send(self, cmd):
        if cmd is Command.POWER:
            await self._request("system/turnOff", wait=False)
        elif cmd is Command.PLAY_PAUSE:
            name = "PAUSE" if self._playing else "PLAY"
            self._playing = not self._playing
            await self._button(name)
            self._emit({"playing": self._playing})
        else:
            await self._button(BUTTONS[cmd])

    async def _button(self, name):
        for attempt in (0, 1):
            try:
                if self._ptr is None:
                    r = await self._request("com.webos.service.networkinput/getPointerInputSocket")
                    self._ptr = await self._open(r["payload"]["socketPath"])
                await self._ptr.send(f"type:button\nname:{name}\n\n")
                return
            except Exception:
                self._ptr = None
                if attempt:
                    raise