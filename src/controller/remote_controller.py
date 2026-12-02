"""UI-facing controller. No Kivy imports here, so it stays testable and reusable."""
import queue
import threading
import time
from enum import Enum

from .commands import Command


class ConnState(Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    PAIRING = "pairing"
    CONNECTED = "connected"


class MockBackend:
    """Placeholder backend. Plug your existing remote_client in via the two callables:

        MockBackend(connect_fn=lambda: client.connect(), send_fn=lambda cmd: client.send(cmd.value))
    """

    def __init__(self, connect_fn=None, send_fn=None, launch_fn=None):
        self._connect_fn = connect_fn
        self._send_fn = send_fn
        self._launch_fn = launch_fn

    def connect(self):
        if self._connect_fn:
            return self._connect_fn() or "LG TV"
        time.sleep(0.8)
        return "Living Room TV"

    def send(self, cmd):
        if self._send_fn:
            self._send_fn(cmd)
        else:
            print("[mock] send", cmd.value)

    def launch(self, app_id):
        if self._launch_fn:
            self._launch_fn(app_id)
        else:
            print("[mock] launch", app_id)

    def close(self):
        pass


class RemoteController:
    def __init__(self, backend):
        self.backend = backend
        self.state = ConnState.DISCONNECTED
        self.tv_name = ""
        self.last_error = ""
        self._listeners = []
        self.tv_state = {}
        self._tv_listeners = []
        self._q = queue.Queue()
        if hasattr(backend, "set_callbacks"):
            backend.set_callbacks(on_state=self._push_state, on_disconnect=self._lost,
                                  on_pairing=self._pairing)
        threading.Thread(target=self._send_loop, daemon=True).start()

    def subscribe(self, fn):
        """fn(state, tv_name) is called from a worker thread; UI code must marshal to its own thread."""
        self._listeners.append(fn)

    def subscribe_tv(self, fn):
        """fn(tv_state_dict) is called from a worker thread whenever the TV reports its state."""
        self._tv_listeners.append(fn)

    def _push_state(self, partial):
        self.tv_state = {**self.tv_state, **partial}
        for fn in list(self._tv_listeners):
            fn(dict(self.tv_state))

    def _lost(self):
        self._set(ConnState.DISCONNECTED)

    def _pairing(self):
        if self.state is ConnState.CONNECTING:
            self._set(ConnState.PAIRING)

    def _set(self, state, name=None):
        self.state = state
        if state is not ConnState.DISCONNECTED:
            self.last_error = ""
        if name is not None:
            self.tv_name = name
        for fn in list(self._listeners):
            fn(self.state, self.tv_name)

    def connect(self):
        self._set(ConnState.CONNECTING)
        threading.Thread(target=self._connect_worker, daemon=True).start()

    def _connect_worker(self):
        try:
            self._set(ConnState.CONNECTED, self.backend.connect())
        except Exception as exc:
            print("connect failed:", exc)
            self.last_error = f"Connection failed: {exc}"
            self._set(ConnState.DISCONNECTED)

    def power_on(self):
        """Wake the TV (Wake-on-LAN if the backend supports it), then keep trying to connect."""
        if self.state is not ConnState.DISCONNECTED:
            return
        self._set(ConnState.CONNECTING)
        threading.Thread(target=self._power_on_worker, daemon=True).start()

    def _power_on_worker(self):
        wake = getattr(self.backend, "wake", None)
        if wake:
            try:
                wake()
            except Exception as exc:
                print("wake failed:", exc)
                self.last_error = f"Wake-on-LAN failed: {exc}"
                self._set(ConnState.DISCONNECTED)
                return
        deadline = time.time() + 45  # TVs take roughly 10-30 s to boot
        attempt = 0
        while time.time() < deadline:
            try:
                self._set(ConnState.CONNECTED, self.backend.connect(patient=False))
                return
            except Exception as exc:
                print("TV not up yet:", exc)
                attempt += 1
                if wake and attempt % 3 == 0:  # TVs sometimes miss the first wake packets
                    try:
                        wake()
                    except Exception:
                        pass
                time.sleep(3)
        print("gave up waiting for the TV")
        self.last_error = (
            "TV did not respond. Enable 'Turn on via Wi-Fi' in TV settings "
            "and check its IP/MAC."
        )
        self._set(ConnState.DISCONNECTED)

    def send(self, cmd: Command):
        if self.state is ConnState.CONNECTED:
            self._q.put(cmd)

    def launch_app(self, app_id):
        if self.state is ConnState.CONNECTED:
            self._q.put(("app", app_id))

    def _send_loop(self):
        while True:
            cmd = self._q.get()
            try:
                if isinstance(cmd, tuple):
                    result = self.backend.launch(cmd[1])
                else:
                    result = self.backend.send(cmd)
                if isinstance(result, dict):
                    self._push_state(result)
            except Exception as exc:
                print("send failed:", exc)
                self._set(ConnState.DISCONNECTED)