import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


_REQUEST_COUNTS: dict[str, int] = {}
_REQUEST_COUNTS_LOCK = threading.Lock()


def _request_count(path: str) -> int:
    with _REQUEST_COUNTS_LOCK:
        _REQUEST_COUNTS[path] = _REQUEST_COUNTS.get(path, 0) + 1
        return _REQUEST_COUNTS[path]


class NetworkLabHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        route = urlparse(self.path).path
        if route == "/limited" and _request_count(route) == 1:
            self._send_json(
                429,
                {"status": "rate_limited", "retry_after": 2},
                {"Retry-After": "2"},
            )
            return

        if route == "/unavailable":
            self._send_json(503, {"status": "temporarily_unavailable"})
            return
        if route == "/forbidden":
            self._send_json(403, {"status": "forbidden"})
            return
        if route == "/missing":
            self._send_json(404, {"status": "missing"})
            return
        if route == "/slow":
            time.sleep(2)
            self._send_json(200, {"status": "slow_but_ok"})
            return
        if route not in {"/ok", "/headers", "/limited"}:
            self._send_json(404, {"status": "unknown_training_endpoint"})
            return

        payload = {"status": "ok"}
        if route == "/headers":
            payload["headers"] = {
                "User-Agent": self.headers.get("User-Agent"),
                "Accept": self.headers.get("Accept"),
                "X-Student-Group": self.headers.get("X-Student-Group"),
            }

        self._send_json(200, payload)

    def _send_json(
        self,
        status_code: int,
        payload: dict[str, object],
        headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for header_name, header_value in (headers or {}).items():
            self.send_header(header_name, header_value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def log_message(self, format_string: str, *args: object) -> None:
        return


class LocalProxyHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        target = urlparse(self.path)
        if target.hostname not in {"127.0.0.1", "localhost"} or target.port != 8766:
            self.send_error(403, "Training proxy only forwards to its local test server")
            return

        connection = http.client.HTTPConnection("127.0.0.1", 8766, timeout=5)
        try:
            forwarded_path = target.path or "/"
            if target.query:
                forwarded_path += f"?{target.query}"
            connection.request(
                "GET",
                forwarded_path,
                headers={
                    "User-Agent": self.headers.get("User-Agent", ""),
                    "Accept": self.headers.get("Accept", ""),
                    "X-Student-Group": self.headers.get("X-Student-Group", ""),
                },
            )
            response = connection.getresponse()
            body = response.read()
            self.send_response(response.status)
            for name, value in response.getheaders():
                if name.lower() not in {
                    "connection",
                    "content-length",
                    "transfer-encoding",
                }:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Lab-Proxy", "passed")
            self.end_headers()
            self.wfile.write(body)
        except (OSError, http.client.HTTPException):
            self.send_error(502, "Local training upstream failed")
        finally:
            connection.close()

    def log_message(self, format_string: str, *args: object) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8766), NetworkLabHandler)
    proxy = ThreadingHTTPServer(("127.0.0.1", 8877), LocalProxyHandler)
    proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
    proxy_thread.start()
    print("Network lab listening on http://127.0.0.1:8766")
    print("Loopback-only training proxy listening on http://127.0.0.1:8877")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        proxy.shutdown()
        proxy.server_close()


if __name__ == "__main__":
    main()
