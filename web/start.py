"""Opens the website on this computer:  python -m web.start

Add --phone to also open it on a phone that is on the same Wi-Fi.
Add --no-limit to ask as many questions as you like, on this computer only. Without it, everyone is limited.
Add --team to let Lrb answer with a timing agent and a scene agent, instead of on its own.
"""
import socket
import sys
import threading
import webbrowser

import uvicorn
from fastapi.staticfiles import StaticFiles

from web.app import app
from web.chat import read_saved_answers
from web.prepare import SITE, prepare_all
from web.settings import HEADERS


class WithHeaders:
    """Adds the security headers to every file. On the live site, Vercel does this."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                extra = HEADERS | {"Cache-Control": "no-cache"}  # ask each time, but only download changes
                message["headers"] = [*message["headers"], *((k.lower().encode(), v.encode()) for k, v in extra.items())]
            await send(message)

        await self.app(scope, receive, send_with_headers if scope["type"] == "http" else send)


def wifi_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("10.255.255.255", 1))  # sends nothing, only finds our own address
        return probe.getsockname()[0]


def free_port(host):
    for port in range(8000, 8010):
        door = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform != "win32":  # on Windows this would let two programs share one port
            door.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            door.bind((host, port))
            return door, port
        except OSError:
            door.close()  # something else is using this port
    raise SystemExit("Ports 8000 to 8009 are all busy. Close another program and try again.")


def main():
    phone, no_limit = "--phone" in sys.argv, "--no-limit" in sys.argv
    prepare_all()
    print(f"Saved answers: {len(read_saved_answers())}")
    app.state.no_limit = no_limit
    app.state.team = "--team" in sys.argv  # three agents instead of one
    app.mount("/", StaticFiles(directory=SITE, html=True))
    door, port = free_port("0.0.0.0" if phone else "127.0.0.1")
    address = f"http://localhost:{port}"
    print(f"\nThe website is open at {address}")
    if phone:
        print(f"On your phone, go to http://{wifi_address()}:{port}")
    print("No question limit on this computer. Everyone else is still limited." if no_limit
          else "Questions are limited to 10 a day. To test freely, add --no-limit")
    print("Press Ctrl+C here to stop it.", flush=True)
    if "--quiet" not in sys.argv:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    server = uvicorn.Server(uvicorn.Config(WithHeaders(app), log_level="error", server_header=False,
                                           proxy_headers=False, timeout_keep_alive=30, limit_concurrency=300,
                                           timeout_graceful_shutdown=3))
    try:
        server.run(sockets=[door])
    except KeyboardInterrupt:
        pass
    print("\nStopped.")


if __name__ == "__main__":
    main()
