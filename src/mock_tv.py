import asyncio
import json
import websockets

HOST = "127.0.0.1"
PORT = 3001

TV_STATE = {
    "power": True,
    "volume": 15,
    "muted": False,
    "screen": "home",
    "selected_item": 0,
    "playing": False,
    "apps": ["YouTube", "Netflix", "Browser", "Settings"]
}

# webOS app ids -> display names (used by the launch command)
APP_IDS = {
    "netflix": "Netflix",
    "youtube.leanback.v4": "YouTube",
    "com.disney.disneyplus-prod": "Disney+",
}


def process_command(command, payload=None):
    payload = payload or {}

    if command == "up":
        TV_STATE["selected_item"] = max(
            0, TV_STATE["selected_item"] - 1
        )

    elif command == "down":
        TV_STATE["selected_item"] = min(
            len(TV_STATE["apps"]) - 1,
            TV_STATE["selected_item"] + 1
        )

    elif command == "volume_up":
        TV_STATE["volume"] = min(100, TV_STATE["volume"] + 1)

    elif command == "volume_down":
        TV_STATE["volume"] = max(0, TV_STATE["volume"] - 1)

    elif command == "mute":
        TV_STATE["muted"] = not TV_STATE["muted"]

    elif command == "home":
        TV_STATE["screen"] = "home"
        TV_STATE["selected_item"] = 0
        TV_STATE["playing"] = False

    elif command == "back":
        TV_STATE["screen"] = "previous"

    elif command == "ok":
        if TV_STATE["screen"] in ("home", "previous"):
            selected = TV_STATE["apps"][TV_STATE["selected_item"]]
            TV_STATE["screen"] = selected

    elif command == "power":
        TV_STATE["power"] = not TV_STATE["power"]

    elif command == "play_pause":
        TV_STATE["playing"] = not TV_STATE["playing"]

    elif command == "launch":
        app = APP_IDS.get(payload.get("id"))
        if app is None:
            return False
        TV_STATE["screen"] = app
        TV_STATE["playing"] = False

    elif command in ("left", "right"):
        pass

    else:
        return False

    return True


async def handle_client(websocket):
    print("\nRemote connected!")

    try:
        async for message in websocket:
            try:
                data = json.loads(message)

                uri = data.get("uri", "")
                command = uri.split("/")[-1]

                success = process_command(command, data.get("payload"))

                response = {
                    "type": "response",
                    "id": data.get("id"),
                    "payload": {
                        "returnValue": success,
                        "message": (
                            "Command executed"
                            if success else "Unknown command"
                        ),
                        "state": TV_STATE.copy()
                    }
                }

                print(f"\nCommand: {command}")
                print("TV State:")
                print(json.dumps(TV_STATE, indent=4))

                await websocket.send(json.dumps(response))

            except json.JSONDecodeError:
                print("Invalid JSON received.")

    except websockets.exceptions.ConnectionClosed:
        print("\nRemote disconnected.")


async def main():
    print("=" * 45)
    print("       LG REMOTE - STATEFUL MOCK TV")
    print("=" * 45)
    print(f"Listening on ws://{HOST}:{PORT}")
    print("Initial TV state:")
    print(json.dumps(TV_STATE, indent=4))
    print("\nWaiting for remote connection...")

    async with websockets.serve(handle_client, HOST, PORT):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
