"""Opens the website on this computer:  python -m web.start

Add --phone to also open it on a phone that is on the same Wi-Fi.
Add --no-limit to ask as many questions as you like, on this computer only. Without it, everyone is limited.
"""
import json
import re
import socket
import sys
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from web import limits
from web.chat import Lrb, read_question, read_saved_answers
from web.prepare import SITE, prepare_all
from web.signing import sign

lrb = Lrb()
saved_answers = {}
BIGGEST_REQUEST = 40_000  # bytes, plenty for a question and the chat so far

# Sent with every file. They tell the browser what this page is never allowed to do
HEADERS = {
    "Content-Security-Policy":  # only our own code may run, and only these places may be used
        "default-src 'self'; script-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
        "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",  # don't guess what kind of file something is
    "X-Frame-Options": "DENY",  # other websites can't show this one inside theirs
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def for_visitors(problem):
    """Technical details stay in the terminal. Visitors get something they can act on."""
    if "limit" in problem:
        return "I'm getting a lot of questions right now. Try again in a few minutes. The suggested questions still work."
    if re.search(r"key|\.env|Gemini|model|start|error", problem):
        return "I can't answer right now. Try again in a little while. The suggested questions still work."
    return problem


class Handler(SimpleHTTPRequestHandler):
    server_version, sys_version = "Lrb-Lens", ""  # don't say which version of Python this is
    timeout = 30  # seconds. Closes connections that send nothing
    protocol_version = "HTTP/1.1"  # phones can reuse one connection for many files
    # Some Windows computers send .js files as plain text, so say what each file is
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".css": "text/css", ".json": "application/json", ".mp4": "video/mp4",
                      ".webm": "video/webm"}

    def do_POST(self):
        """A question for Lrb. The answer comes back in pieces, one per line, so the page can show progress."""
        # Asking for JSON stops other websites from using this page's address to spend your Gemini limit
        size = self.headers.get("Content-Length", "")
        if self.path != "/api/ask" or self.headers.get_content_type() != "application/json":
            return self.send_error(400)
        if not re.fullmatch(r"[0-9]{1,6}", size) or int(size) > BIGGEST_REQUEST:  # missing, faked or too big
            return self.send_error(400)
        asked = read_question(self.rfile.read(int(size)))
        if asked is None:
            return self.send_error(400)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Connection", "close")  # closing is how the page knows the answer is complete
        self.end_headers()
        for news in self.answer(asked):
            if "answer" in news:
                news = news | {"signature": sign(asked["question"], news["plain"])}
            self.wfile.write(json.dumps(news).encode() + b"\n")
            self.wfile.flush()

    def answer(self, asked):
        saved = saved_answers.get((asked["clip"], asked["question"]))
        if saved:
            yield saved
            return
        visitor = self.client_address[0]
        # No limit has to be switched on, and only works on this computer. A request that was passed on by
        # another server also seems to come from here, but it says who it was forwarded for
        passed_on = self.headers.get("X-Forwarded-For") or self.headers.get("Forwarded")
        if "--no-limit" in sys.argv and visitor == "127.0.0.1" and not passed_on:
            yield from lrb.ask(**asked)
            return
        left, problem = limits.change(visitor, by=1)
        if problem:
            yield {"problem": problem}
            return
        for news in lrb.ask(**asked):
            if "problem" in news:
                # Give the question back only if Gemini never answered. Otherwise people could use up the
                # free limit with questions that fail on purpose
                if not news.get("used_gemini"):
                    limits.change(visitor, by=-1)
                print(f"A visitor's question failed: {news['problem']}", flush=True)
                news = {"problem": for_visitors(news["problem"])}
            yield news | {"left": left} if "answer" in news else news

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")  # ask each time, but only download what has changed
        for name, value in HEADERS.items():
            self.send_header(name, value)
        headers = getattr(self, "headers", None)  # missing if the request was too broken to read
        if headers and headers.get("X-Forwarded-Proto") == "https":  # only once the site is hosted
            self.send_header("Strict-Transport-Security", "max-age=31536000")  # always use HTTPS from now on
        super().end_headers()

    def send_head(self):
        try:
            return super().send_head()
        except ValueError:  # an address that can't be a file, such as one with a hidden zero in it
            self.send_error(404)

    def list_directory(self, path):
        self.send_error(404)  # don't show visitors a list of files

    def log_message(self, *args):
        pass  # keep the terminal quiet


class Server(ThreadingHTTPServer):
    # Windows would otherwise let two programs share one port, and show the wrong site
    allow_reuse_address = sys.platform != "win32"

    def handle_error(self, request, client_address):
        # Refreshing the page mid-load drops the connection, which is normal
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


def wifi_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("10.255.255.255", 1))  # sends nothing, only finds our own address
        return probe.getsockname()[0]


def open_server(host):
    for port in range(8000, 8010):
        try:
            return Server((host, port), partial(Handler, directory=str(SITE)))
        except OSError:
            continue  # something else is using this port
    raise SystemExit("Ports 8000 to 8009 are all busy. Close another program and try again.")


def main():
    phone = "--phone" in sys.argv
    prepare_all()
    saved_answers.update(read_saved_answers())
    print(f"Saved answers: {len(saved_answers)}")
    server = open_server("0.0.0.0" if phone else "127.0.0.1")
    address = f"http://localhost:{server.server_port}"
    print(f"\nThe website is open at {address}")
    if phone:
        print(f"On your phone, go to http://{wifi_address()}:{server.server_port}")
    print("Questions are limited to 10 a day. To test freely, add --no-limit" if "--no-limit" not in sys.argv
          else "No question limit on this computer. Everyone else is still limited.")
    print("Press Ctrl+C here to stop it.")
    lrb.start()
    if "--quiet" not in sys.argv:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        lrb.stop()
        print("\nStopped.")


if __name__ == "__main__":
    main()
