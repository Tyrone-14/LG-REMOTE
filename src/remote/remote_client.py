
import asyncio
import json
import uuid
import websockets
from websockets.exceptions import WebSocketException

TV_ADDRESS = "ws://127.0.0.1:3001"

async def send_command(command):
    try:
        async with websockets.connect(TV_ADDRESS) as websocket:

            message = {
                "type": "request",
                "id": str(uuid.uuid4()),
                "uri": f"ssap://mock/{command}",
                "payload": {}
            }

            print(f"Sending command: {command}")

            await websocket.send(json.dumps(message))

            response = await websocket.recv()

            print("TV Response:")
            print(json.dumps(json.loads(response), indent=4))

    except (OSError, WebSocketException) as error:
        print(
            "Could not connect to the simulated TV. "
            f"Make sure the mock server is running at {TV_ADDRESS}. "
            f"({error})"
        )

    except Exception as error:
        print(f"Error: {error}")

async def main():
    while True:
        print("\n===== LG REMOTE TEST =====")
        print("1. UP")
        print("2. DOWN")
        print("3. LEFT")
        print("4. RIGHT")
        print("5. OK")
        print("6. BACK")
        print("7. HOME")
        print("8. VOLUME UP")
        print("9. VOLUME DOWN")
        print("10. MUTE")
        print("11. POWER")
        print("12. EXIT")

        choice = input("\nSelect command: ")

        commands = {
            "1": "up",
            "2": "down",
            "3": "left",
            "4": "right",
            "5": "ok",
            "6": "back",
            "7": "home",
            "8": "volume_up",
            "9": "volume_down",
            "10": "mute",
            "11": "power"
        }

        if choice == "12":
            break

        command = commands.get(choice)

        if command:
            await send_command(command)
        else:
            print("Invalid selection.")

if __name__ == "__main__":
    asyncio.run(main())
