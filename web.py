"""
web.py - Non-blocking socket HTTP server (plain functions, zero asyncio).

Checked once per pass of the main while-True loop via serve_http_once():
  GET  /                        Streams www/index.html
  GET  /api/status?t=<unix_s>   Returns live status JSON & syncs clock
  POST /api/reset               Sets manual occupancy count {"count": int}
  GET  /api/export/weekly.csv   Downloads 7-day energy & alert report CSV
  GET  /api/export/history.csv  Downloads 2-minute live history CSV
  GET  <captive check URL>      Redirects phones straight to the dashboard
"""
import json
import socket

import clock
import monitor

# ---- 1. CONSTANTS & STATE -------------------------------------------
DASHBOARD_HTML_PATH = "www/index.html"
MAX_REQUEST_BYTES = 2048

HTTP_STATUS_TEXT = {
    200: "OK",
    302: "Found",
    400: "Bad Request",
    404: "Not Found",
    405: "Method Not Allowed",
}

server_socket = None


# ---- 2. SOCKET & HTTP HELPERS ---------------------------------------
def _send_all(client_sock, data_bytes):
    """Send all bytes reliably over a TCP client socket."""
    if hasattr(client_sock, "sendall"):
        client_sock.sendall(data_bytes)
        return
    view = memoryview(data_bytes)
    sent_total = 0
    while sent_total < len(data_bytes):
        sent_total += client_sock.send(view[sent_total:])


def _send_headers(client_sock, status_code, content_type, content_length=None, extra=""):
    status_label = HTTP_STATUS_TEXT.get(status_code, "")
    header = (
        "HTTP/1.0 %d %s\r\nContent-Type: %s\r\nCache-Control: no-store\r\n"
        % (status_code, status_label, content_type)
    )
    if content_length is not None:
        header += "Content-Length: %d\r\n" % content_length
    if extra:
        header += extra
    _send_all(client_sock, (header + "Connection: close\r\n\r\n").encode())


def _send_json(client_sock, status_code, payload_dict):
    body_bytes = json.dumps(payload_dict).encode()
    _send_headers(client_sock, status_code, "application/json", len(body_bytes))
    _send_all(client_sock, body_bytes)


def _send_csv(client_sock, filename, csv_text):
    body_bytes = csv_text.encode("utf-8")
    extra = 'Content-Disposition: attachment; filename="%s"\r\n' % filename
    _send_headers(client_sock, 200, "text/csv; charset=utf-8", len(body_bytes), extra)
    _send_all(client_sock, body_bytes)


def _send_file(client_sock, file_path, content_type):
    try:
        file_handle = open(file_path, "rb")
    except OSError:
        _send_json(client_sock, 404, {"ok": False, "error": "Page not uploaded: " + file_path})
        return
    _send_headers(client_sock, 200, content_type)
    try:
        while True:
            chunk = file_handle.read(1024)
            if not chunk:
                break
            _send_all(client_sock, chunk)
    finally:
        file_handle.close()


def _parse_query_string(query_string):
    params = {}
    for part in query_string.split("&"):
        if "=" in part:
            key, val = part.split("=", 1)
            params[key] = val
    return params


def _read_request(client_sock):
    """Read HTTP headers and optional small JSON body from client_sock."""
    buffer = b""
    while b"\r\n\r\n" not in buffer and len(buffer) < MAX_REQUEST_BYTES:
        chunk = client_sock.recv(512)
        if not chunk:
            break
        buffer += chunk

    header_bytes, sep, body_bytes = buffer.partition(b"\r\n\r\n")
    if not sep:
        return None

    lines = header_bytes.decode("utf-8", "ignore").split("\r\n")
    first_parts = lines[0].split()
    if len(first_parts) < 2:
        return None
    method, target = first_parts[0], first_parts[1]

    content_length = 0
    host_header = ""
    for line in lines[1:]:
        name, _, value = line.partition(":")
        lower_name = name.strip().lower()
        if lower_name == "content-length":
            content_length = int(value.strip() or 0)
        elif lower_name == "host":
            host_header = value.strip().split(":")[0].lower()

    while len(body_bytes) < content_length and len(body_bytes) < MAX_REQUEST_BYTES:
        chunk = client_sock.recv(512)
        if not chunk:
            break
        body_bytes += chunk

    return method, target, host_header, body_bytes[:content_length]


def _handle_api(client_sock, method, endpoint, query_params, body_bytes):
    if endpoint == "status":
        if method != "GET":
            _send_json(client_sock, 405, {"ok": False, "error": "Use GET"})
            return
        if not clock.is_synced and "t" in query_params:
            try:
                clock.sync_from_unix(int(query_params["t"]))
                print("Clock synchronized from browser.")
            except ValueError:
                pass
        _send_json(client_sock, 200, monitor.build_status())
        return

    if endpoint == "reset":
        if method != "POST":
            _send_json(client_sock, 405, {"ok": False, "error": "Use POST"})
            return
        try:
            payload = json.loads(body_bytes.decode()) if body_bytes else {}
            new_count = int(payload.get("count", 0))
        except (ValueError, TypeError):
            _send_json(client_sock, 400, {"ok": False, "error": "count must be a number"})
            return
        if not 0 <= new_count <= 999:
            _send_json(client_sock, 400, {"ok": False, "error": "count must be 0-999"})
            return
        monitor.reset_count(new_count)
        print("Occupancy count set to", new_count, "from dashboard.")
        _send_json(client_sock, 200, {"ok": True})
        return

    _send_json(client_sock, 404, {"ok": False, "error": "Unknown API"})


# ---- 3. PUBLIC SERVER FUNCTIONS -------------------------------------
def start_server(port=80):
    """Bind non-blocking TCP listening socket on port 80."""
    global server_socket
    stop_server()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", port))
    sock.listen(4)
    sock.setblocking(False)
    server_socket = sock


def serve_http_once():
    """Accept and answer at most one pending HTTP request without blocking idle loop."""
    if server_socket is None:
        return
    try:
        client_sock, _ = server_socket.accept()
    except OSError:
        return

    try:
        client_sock.settimeout(0.5)
        parsed = _read_request(client_sock)
        if parsed is None:
            return
        method, target, _, body_bytes = parsed
        path, _, query_string = target.partition("?")

        if method == "GET" and path in ("/", "/index.html"):
            _send_file(client_sock, DASHBOARD_HTML_PATH, "text/html; charset=utf-8")
            return
        if method == "GET" and path == "/api/export/weekly.csv":
            _send_csv(client_sock, "weekly_report.csv", monitor.build_weekly_csv())
            return
        if method == "GET" and path == "/api/export/history.csv":
            _send_csv(client_sock, "live_history.csv", monitor.build_history_csv())
            return
        if path.startswith("/api/"):
            _handle_api(client_sock, method, path[5:], _parse_query_string(query_string), body_bytes)
            return
        _send_json(client_sock, 404, {"ok": False, "error": "Not found"})
    except Exception as err:
        print("HTTP error:", err)
    finally:
        try:
            client_sock.close()
        except Exception:
            pass


def stop_server():
    """Close listening HTTP socket cleanly."""
    global server_socket
    if server_socket is not None:
        try:
            server_socket.close()
        except Exception:
            pass
        server_socket = None
