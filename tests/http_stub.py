"""A local HTTP stub for provider tests: a ThreadingHTTPServer on 127.0.0.1, port chosen by the OS."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

OLLAMA_404 = '{"error":"model \\"nomic-embed-text\\" not found, try pulling it first"}'


class StubServer:
    """Answers each POST with the next (status, body) pair; the last pair repeats."""

    def __init__(self, replies: list[tuple[int, str]]):
        self.replies = list(replies)
        self.requests: list[dict] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - http.server API
                length = int(self.headers.get("Content-Length") or 0)
                owner.requests.append({"path": self.path, "body": self.rfile.read(length)})
                status, body = owner.replies.pop(0) if len(owner.replies) > 1 else owner.replies[0]
                data = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):  # noqa: A002 - silence stderr
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "StubServer":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()


class GetStubServer:
    """Answers GET requests from `routes` (path -> (status, content_type, body)); unknown paths get 404.

    `routes` stays mutable, so a test can change or remove a route between requests.
    """

    def __init__(self, routes: dict[str, tuple[int, str, bytes]]):
        self.routes = dict(routes)
        self.requests: list[dict] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - http.server API
                owner.requests.append({"path": self.path, "headers": dict(self.headers)})
                status, content_type, body = owner.routes.get(self.path, (404, "text/plain", b"not found"))
                self.send_response(status)
                if content_type:
                    self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002 - silence stderr
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "GetStubServer":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
