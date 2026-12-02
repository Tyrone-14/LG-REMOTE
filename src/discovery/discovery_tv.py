
import socket
import requests
import xml.etree.ElementTree as ET

MULTICAST_ADDRESS = "239.255.255.250"
PORT = 1900

def discover_tv():
    message = (
        'M-SEARCH * HTTP/1.1\r\n'
        f'HOST: {MULTICAST_ADDRESS}:{PORT}\r\n'
        'MAN: "ssdp:discover"\r\n'
        'MX: 3\r\n'
        'ST: ssdp:all\r\n'
        '\r\n'
    )

    devices = set()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(5)

    try:
        sock.sendto(message.encode(), (MULTICAST_ADDRESS, PORT))

        print("Searching for LG TVs...\n")

        while True:
            try:
                data, address = sock.recvfrom(65507)
                response = data.decode(errors="ignore")

                if "LGE" in response or "webOS" in response:
                    devices.add(address[0])

            except socket.timeout:
                break

    finally:
        sock.close()

    if not devices:
        print("No LG TV discovered.")
        return

    for ip in sorted(devices):
        print(f"Possible LG TV found: {ip}")

        try:
            response = requests.get(
                f"http://{ip}:1832/",
                timeout=3
            )

            print("TV HTTP status:", response.status_code)

        except requests.RequestException:
            print("TV responded to discovery, but HTTP check failed.")

if __name__ == "__main__":
    discover_tv()
