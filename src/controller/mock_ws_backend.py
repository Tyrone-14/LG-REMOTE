"""Backend that talks to your mock_tv.py server using the same message format as remote_client.py.

Runs inside the controller's worker threads, so asyncio.run() per call is fine.
Errors (server down, timeout) are raised so the controller can flip the UI to Disconnected.
"""
import asyncio
import json
import uuid

import websockets

TV_ADDRESS = "ws://127.0.0.1:3001"
TIMEOUT = 3


class MockWSBackend:
    def __init__(self, address=TV_ADDRESS, name="Mock LG TV"):
        self.address = address
        self.name = name

    async def _request(self, uri, payload=None):
        async with websockets.connect(self.address, open_timeout=TIMEOUT) as ws:
            msg = {"type": "request", "id": str(uuid.uuid4()), "uri": uri, "payload": payload or {}}
            await ws.send(json.dumps(msg))
            raw = await asyncio.wait_for(ws.recv(), TIMEOUT)
            return json.loads(raw)

    def _run(self, uri, payload=None):
        resp = asyncio.run(self._request(uri, payload))
        print(f"[tv] {uri} -> {resp}")
        return resp

    # --- backend interface used by RemoteController ---
    def connect(self, patient=True):
        # Opening and closing a socket proves the server is reachable; raises if it is not.
        async def probe():
            async with websockets.connect(self.address, open_timeout=TIMEOUT):
                pass
        asyncio.run(probe())
        return self.name

    @staticmethod
    def _state(resp):
        return resp.get("payload", {}).get("state")

    def send(self, cmd):
        return self._state(self._run(f"ssap://mock/{cmd.value.lower()}"))

    def launch(self, app_id):
        # Real webOS URI (the mock may reject it until we add support to mock_tv.py)
        return self._state(self._run("ssap://system.launcher/launch", {"id": app_id}))

    def close(self):
        pass