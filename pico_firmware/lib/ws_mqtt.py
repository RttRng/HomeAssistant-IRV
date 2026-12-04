"""MQTT over WebSocket for umqtt (drop-in for umqtt.robust.MQTTClient).

umqtt.simple.connect() does, after the TCP connect:
    self.sock = self.ssl.wrap_socket(self.sock, server_hostname=self.server)
We pass an object with that method which does TLS + the WebSocket upgrade
and returns a socket-like WSSocket. MQTT packets are untouched; they just
travel inside binary WS frames.

UNTESTED on hardware - try on the 'test' board first.
"""
import os
import ssl
import time
import ustruct
import ubinascii
import uhashlib
from umqtt.robust import MQTTClient

_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class WSSocket:
    """Socket-like object exposing the MQTT byte stream inside WS frames.

    Implements what umqtt uses: write(buf, sz), read(n), setblocking,
    settimeout, close. In non-blocking mode read() returns None if no
    frame has started; once a frame's first byte arrives the rest is read
    in blocking mode so we never stall mid-frame.
    """

    def __init__(self, sock):
        self.s = sock
        self._buf = bytearray()   # decoded MQTT bytes not yet consumed
        self._nb = False

    # ---- handshake -------------------------------------------------
    def handshake(self, host, path, headers=None):
        key = ubinascii.b2a_base64(os.urandom(16)).strip()
        req = ("GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
               "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: mqtt\r\n"
               % (path, host, key.decode()))
        if headers:
            for k, v in headers.items():
                req += "%s: %s\r\n" % (k, v)
        req += "\r\n"
        self._send(req.encode())

        line = self.s.readline()
        if not line or b" 101 " not in line:
            raise OSError("WS upgrade failed: %r" % line)
        expect = ubinascii.b2a_base64(uhashlib.sha1(key + _GUID).digest()).strip()
        got = None
        while True:
            line = self.s.readline()
            if not line:
                raise OSError(-1)
            if line == b"\r\n":
                break
            if line.lower().startswith(b"sec-websocket-accept:"):
                got = line.split(b":", 1)[1].strip()
        if got != expect:
            raise OSError("WS bad Sec-WebSocket-Accept")

    # ---- low level -------------------------------------------------
    def _send(self, b):
        # writes must complete; force blocking for the duration
        if self._nb:
            self.s.setblocking(True)
        try:
            mv = memoryview(b)
            while len(mv):
                n = self.s.write(mv)
                if not n:
                    raise OSError(-1)
                mv = mv[n:]
        finally:
            if self._nb:
                self.s.setblocking(False)

    def _frame(self, opcode, data):
        n = len(data)
        m = os.urandom(4)
        if n < 126:
            hdr = ustruct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            hdr = ustruct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            hdr = ustruct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        out = bytearray(hdr)
        out += m
        p = bytearray(data)
        for i in range(n):
            p[i] ^= m[i & 3]
        out += p
        self._send(out)

    def _readexact(self, n):
        out = b""
        while len(out) < n:
            d = self.s.read(n - len(out))
            if not d:
                raise OSError(-1)
            out += d
        return out

    def _pump(self):
        """Consume one WS frame. False if nothing available (non-blocking)."""
        h = self.s.read(1)
        if h is None:
            return False
        if not h:
            raise OSError(-1)
        if self._nb:
            self.s.setblocking(True)
        try:
            op = h[0] & 0x0F
            b1 = self._readexact(1)[0]
            ln = b1 & 0x7F
            if ln == 126:
                ln = ustruct.unpack("!H", self._readexact(2))[0]
            elif ln == 127:
                ln = ustruct.unpack("!Q", self._readexact(8))[0]
            mask = self._readexact(4) if b1 & 0x80 else None
            payload = self._readexact(ln) if ln else b""
        finally:
            if self._nb:
                self.s.setblocking(False)
        if mask:
            payload = bytearray(payload)
            for i in range(len(payload)):
                payload[i] ^= mask[i & 3]
        if op in (0, 1, 2):          # continuation / text / binary
            self._buf += payload
        elif op == 9:                # ping -> pong
            self._frame(0xA, payload)
        elif op == 8:                # close
            raise OSError(-1)
        return True                  # 0xA pong: ignore

    # ---- socket interface used by umqtt ----------------------------
    def write(self, buf, sz=None):
        if isinstance(buf, str):     # umqtt writes client_id/user/pass as str
            buf = buf.encode()
        data = buf if sz is None else buf[:sz]
        self._frame(0x2, data)
        return len(data)

    def read(self, n):
        while len(self._buf) < n:
            if not self._pump():
                return None          # non-blocking, nothing (more) yet
        out = bytes(self._buf[:n])
        self._buf = self._buf[n:]    # MicroPython bytearray has no `del buf[:n]`
        return out

    def setblocking(self, flag):
        self._nb = not flag
        self.s.setblocking(flag)

    def settimeout(self, t):
        self._nb = (t == 0)
        self.s.settimeout(t)

    def close(self):
        try:
            self._frame(0x8, b"")
        except Exception:
            pass
        try:
            self.s.close()
        except Exception:
            pass


class _WSSTransport:
    """Plays the role of the `ssl` argument to MQTTClient."""

    def __init__(self, host, path, ca, headers):
        self.host, self.path, self.ca, self.headers = host, path, ca, headers

    def wrap_socket(self, sock, server_hostname=None, **kw):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        if self.ca:
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.load_verify_locations(cadata=self.ca)
        else:
            ctx.verify_mode = ssl.CERT_NONE
        try:
            sock.settimeout(8)       # don't hang forever on a dead upgrade
            tls = ctx.wrap_socket(sock, server_hostname=self.host)
            ws = WSSocket(tls)
            ws.handshake(self.host, self.path, self.headers)
            sock.settimeout(None)
        except Exception:
            try:
                sock.close()
            except Exception:
                pass
            raise
        return ws


class WSMQTTClient(MQTTClient):
    """Same constructor as MQTTClient; `ssl` is accepted and ignored."""

    def __init__(self, client_id, server, port=8884, user=None, password=None,
                 keepalive=0, ssl=None, path="/mqtt", ca_file="ca.der",
                 headers=None, **kw):
        ca = None
        try:
            with open(ca_file, "rb") as f:
                ca = f.read()
        except OSError:
            print("WS-MQTT: no", ca_file, "- TLS NOT VERIFIED")
        super().__init__(client_id, server, port=port, user=user,
                         password=password, keepalive=keepalive,
                         ssl=_WSSTransport(server, path, ca, headers))


def sync_time(tries=5):
    """Certificate validation needs a correct clock. Call before connecting."""
    import ntptime
    for _ in range(tries):
        try:
            ntptime.settime()
            return True
        except OSError:
            time.sleep(1)
    return False