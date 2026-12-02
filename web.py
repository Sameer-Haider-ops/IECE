# Small async HTTP server for the monitor dashboard (same design as the garage).
#
#   GET  /                 dashboard page (www/index.html)
#   GET  /api/status?t=..  people, current, alerts, history  (t = browser's Unix time)
#   POST /api/reset        {count}   -> set the people count (fix drift)
#
# `mon` is the Monitor from main.py. It needs:
#   mon.status()           (dict for /api/status)
#   mon.reset_count(n)     (method)
#
# Works with MicroPython asyncio and desktop Python asyncio.

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio
import json

import clock

PAGE = "www/index.html"
MAX_BODY = 1024

_STATUS_TEXT = {200: "OK", 400: "Bad Request", 404: "Not Found",
                405: "Method Not Allowed", 413: "Payload Too Large"}


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _parse_query(qs):
    out = {}
    for part in qs.split("&"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k] = v
    return out


class WebApp:
    def __init__(self, mon, port=80):
        self.mon = mon
        self.port = port

    async def start(self):
        return await asyncio.start_server(self._handle, "0.0.0.0", self.port)

    # ---------- HTTP plumbing ----------
    async def _handle(self, reader, writer):
        try:
            line = await reader.readline()
            if not line:
                return
            parts = line.decode().split()
            if len(parts) < 2:
                return
            method, target = parts[0], parts[1]
            length = 0
            while True:
                h = await reader.readline()
                if not h or h in (b"\r\n", b"\n"):
                    break
                name, _, value = h.decode().partition(":")
                if name.strip().lower() == "content-length":
                    length = int(value.strip() or 0)
            if length > MAX_BODY:
                raise HttpError(413, "Request too large")
            body = await reader.readexactly(length) if length else b""

            path, _, qs = target.partition("?")
            if method == "GET" and path in ("/", "/index.html"):
                await self._send_file(writer, PAGE, "text/html; charset=utf-8")
                return
            if path.startswith("/api/"):
                data = {}
                if body:
                    try:
                        data = json.loads(body.decode())
                    except ValueError:
                        raise HttpError(400, "Invalid JSON")
                result = self._api(method, path[5:], _parse_query(qs), data)
                await self._send_json(writer, 200, result)
                return
            raise HttpError(404, "Not found")
        except HttpError as e:
            await self._send_json(writer, e.status, {"ok": False, "error": e.message})
        except Exception as e:
            print("HTTP error:", e)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _send_head(self, writer, status, ctype, length=None):
        head = "HTTP/1.0 %d %s\r\nContent-Type: %s\r\nCache-Control: no-store\r\n" % (
            status, _STATUS_TEXT.get(status, ""), ctype)
        if length is not None:
            head += "Content-Length: %d\r\n" % length
        writer.write((head + "Connection: close\r\n\r\n").encode())
        await writer.drain()

    async def _send_json(self, writer, status, obj):
        body = json.dumps(obj).encode()
        await self._send_head(writer, status, "application/json", len(body))
        writer.write(body)
        await writer.drain()

    async def _send_file(self, writer, path, ctype):
        try:
            f = open(path, "rb")
        except OSError:
            raise HttpError(404, "Page not uploaded: " + path)
        await self._send_head(writer, 200, ctype)
        try:
            while True:
                chunk = f.read(1024)
                if not chunk:
                    break
                writer.write(chunk)
                await writer.drain()
        finally:
            f.close()

    # ---------- API ----------
    def _api(self, method, name, query, data):
        if name == "status":
            if method != "GET":
                raise HttpError(405, "Use GET")
            # Without NTP (access-point mode) the first browser sets the clock.
            if not clock.synced and "t" in query:
                try:
                    clock.set_time(int(query["t"]))
                    print("Clock set from browser")
                except ValueError:
                    pass
            return self.mon.status()
        if name == "reset":
            if method != "POST":
                raise HttpError(405, "Use POST")
            try:
                n = int(data.get("count", 0))
            except (TypeError, ValueError):
                raise HttpError(400, "count must be a number")
            if not 0 <= n <= 999:
                raise HttpError(400, "count must be 0-999")
            self.mon.reset_count(n)
            print("People count set to", n, "from the dashboard")
            return {"ok": True}
        raise HttpError(404, "Unknown API")
