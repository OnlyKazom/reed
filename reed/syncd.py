"""reed's sync helper: the tablet connects here (over the home network) to sync its library.

Started by systemd when a connection arrives (socket activation, reed-sync.socket), so it uses
nothing while idle; it exits after a minute without connections. Can also be run by hand:
    python -m reed.syncd --port 47121

The conversation (each message: 4-byte big-endian length + JSON; a file follows its header raw):
    helper → tablet  hello {server, name, nonce}
    tablet → helper  pair {device, name, code}         (first time: the code shown in reed on the computer)
                     or auth {device, mac}              (mac = HMAC-SHA256(token, nonce))
    helper → tablet  paired {token} / ok / error {msg}
    tablet → helper  sync {state: snapshot}
    helper → tablet  confirm {delete_computer, delete_tablet}     (only if a lot would be deleted at once)
    tablet → helper  decide {delete: true / false (keep everything)}
    helper → tablet  need {fps}            tablet → helper  file {fp, size} + bytes … (or missing {fp})
    helper → tablet  merged {merged, idmap, send}   then file {fp, size} + bytes for each in send
    tablet → helper  applied {ok}          helper → tablet  bye
The helper applies the merged library on the computer before sending it; the shared "base" (what
both had after this sync) is stored only once the tablet confirms, so an interrupted sync is simply
done again next time.

"Sync now" from the computer (its sync button): while reed is open on the tablet, the tablet listens on
NUDGE_PORT; the computer connects to where the tablet last synced from and proves it's the paired
computer, and the tablet then syncs as usual:
    tablet → computer  hello {device, nonce}
    computer → tablet  nudge {server, mac}              (mac = HMAC-SHA256(token, nonce))
    tablet → computer  ok / error {msg}
"""
import argparse
import fcntl
import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
import sys
import time

PORT = 47121
NUDGE_PORT = 47122                 # the tablet's, while reed is open on it
IDLE_EXIT_S = 60
SERVICE_TYPE = "_reed._tcp"


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "reed", "sync")


def runtime_socket():
    """Where the open reed app listens for the helper (see reed.syncbridge)."""
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", f"reed-app-{os.getuid()}.sock")


# ---------------------------------------------------------------------- small helpers

def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


class Conn:
    def __init__(self, sock):
        self.sock = sock

    def _exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(min(n - len(buf), 1 << 20))
            if not chunk:
                raise ConnectionError("the tablet went away")
            buf += chunk
        return bytes(buf)

    def send(self, msg):
        data = json.dumps(msg, ensure_ascii=False).encode()
        self.sock.sendall(struct.pack(">I", len(data)) + data)

    def recv(self):
        (n,) = struct.unpack(">I", self._exact(4))
        if n > 64 << 20:
            raise ConnectionError("message too large")
        return json.loads(self._exact(n))

    def send_file(self, fp, path):
        size = os.path.getsize(path)
        self.send({"op": "file", "fp": fp, "size": size})
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                self.sock.sendall(chunk)

    def recv_file_into(self, size, path):
        with open(path, "wb") as f:
            left = size
            while left:
                chunk = self.sock.recv(min(left, 1 << 20))
                if not chunk:
                    raise ConnectionError("the tablet went away")
                f.write(chunk)
                left -= len(chunk)


# ---------------------------------------------------------------------- the open app

class AppBridge:
    """Talks to reed when it's open: save everything first, reload afterwards."""

    def __init__(self):
        self.sock = None
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.settimeout(10)
            s.connect(runtime_socket())
            self.sock = s
            self.file = s.makefile("rwb")
        except OSError:
            s.close()                                      # reed isn't open: the files are all ours

    def ask(self, msg):
        if not self.sock:
            return
        try:
            self.file.write((json.dumps(msg) + "\n").encode())
            self.file.flush()
            self.file.readline()
        except OSError:
            self.sock = None

    def close(self):
        if self.sock:
            self.sock.close()


# ---------------------------------------------------------------------- the helper

class Helper:
    def __init__(self, library=None, ddir=None):
        self.dir = ddir or data_dir()
        os.makedirs(self.dir, exist_ok=True)
        me = read_json(os.path.join(self.dir, "server.json"), None)
        if not me:
            me = {"id": secrets.token_hex(8), "name": socket.gethostname()}
            write_json(os.path.join(self.dir, "server.json"), me)
        self.me = me
        self._library = library          # tests pass their own PcLibrary

    def library(self):
        if self._library is not None:
            return self._library
        from reed.syncpc import PcLibrary
        return PcLibrary()

    # ---- devices

    def devices(self):
        return read_json(os.path.join(self.dir, "devices.json"), {})

    def _check_code(self, code):
        p = read_json(os.path.join(self.dir, "pairing.json"), {})
        tries = p.get("tries", 0)
        if not p.get("code") or p.get("expires", 0) < time.time() * 1000 or tries >= 5:
            return False
        if hmac.compare_digest(str(code), p["code"]):
            os.remove(os.path.join(self.dir, "pairing.json"))
            return True
        p["tries"] = tries + 1
        write_json(os.path.join(self.dir, "pairing.json"), p)
        return False

    # ---- one connection

    def serve(self, sock, addr=None):
        sock.settimeout(120)
        c = Conn(sock)
        nonce = secrets.token_hex(16)
        c.send({"op": "hello", "server": self.me["id"], "name": self.me["name"], "nonce": nonce, "version": 1})
        msg = c.recv()
        devices = self.devices()
        if msg.get("op") == "pair":
            if not self._check_code(msg.get("code", "")):
                c.send({"op": "error", "msg": "That code isn't right (or it has expired)."})
                return
            token = secrets.token_hex(32)
            devices[msg["device"]] = {"name": msg.get("name", "tablet"), "token": token, "paired": int(time.time() * 1000)}
            write_json(os.path.join(self.dir, "devices.json"), devices)
            c.send({"op": "paired", "token": token, "server": self.me["id"], "name": self.me["name"]})
            return                                         # the tablet connects again to sync
        elif msg.get("op") == "auth":
            dev = devices.get(msg.get("device", ""))
            want = dev and hmac.new(bytes.fromhex(dev["token"]), nonce.encode(), hashlib.sha256).hexdigest()
            if not dev or not hmac.compare_digest(want, msg.get("mac", "")):
                c.send({"op": "error", "msg": "This tablet isn't paired with this computer any more.", "unpaired": True})
                return
            c.send({"op": "ok"})
            addr = (addr or "").removeprefix("::ffff:")       # where to find it for "sync now" from here
            if addr and dev.get("addr") != addr:
                dev["addr"] = addr
                write_json(os.path.join(self.dir, "devices.json"), devices)
        else:
            return
        device = msg["device"]
        msg = c.recv()
        if msg.get("op") != "sync":
            return
        with open(os.path.join(self.dir, "sync.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._sync(c, device, msg)

    def _sync(self, c, device, msg):
        from reed.syncengine import adopt_ids, mass_deletion, merge, merge_planner, remap_planner
        base_path = os.path.join(self.dir, f"base-{device}.json")
        app = AppBridge()
        staging = None
        try:
            app.ask({"op": "flush"})
            lib = self.library()
            sa, paths = lib.snapshot()
            sb = msg["state"]
            base = read_json(base_path, None)
            idmap = {}
            if base is None:
                sb, idmap = adopt_ids(sa, sb)
            merged, report = merge(base, sa, sb)
            deleting = report["delete_a"] or report["delete_b"]
            suspicious = deleting and (mass_deletion(report, sa, sb, base or {})
                                       or (base and base.get("books") and (not sa["books"] or not sb["books"])))
            if suspicious:
                # a lot would go at once — maybe a library failed to load: ask before deleting anything
                names = lambda fps, snap: [snap["books"][fp]["name"] for fp in fps]
                c.send({"op": "confirm", "delete_computer": names(report["delete_a"], sa),
                        "delete_tablet": names(report["delete_b"], sb)})
                answer = c.recv()
                if answer.get("op") != "decide":
                    return
                if not answer.get("delete"):
                    merged, report = merge(None, sa, sb)       # keep everything: whatever was deleted comes back
            # deadlines and to-dos (only when the tablet sends them: an older reed there leaves them alone)
            if sb.get("planner") is not None:
                merged["planner"] = merge_planner((base or {}).get("planner"), sa.get("planner"),
                                                  remap_planner(sb["planner"], idmap))
            # books the computer doesn't have yet come from the tablet
            need = [fp for fp in merged["books"] if fp not in paths]
            c.send({"op": "need", "fps": need})
            staging = os.path.join(lib.store.root, ".reed-incoming")
            os.makedirs(staging, exist_ok=True)
            staged = {}
            for _ in need:
                head = c.recv()
                if head.get("op") == "file":
                    dst = os.path.join(staging, head["fp"].replace("#", "-") + ".part")
                    c.recv_file_into(head["size"], dst)
                    staged[head["fp"]] = dst
            result = lib.apply(merged, paths, staged, {})
            app.ask({"op": "reload", "moved": result["moved"], "trashed": result["trashed"]})
            # what the tablet doesn't have yet goes the other way
            send = [fp for fp in merged["books"] if fp not in sb["books"] and fp in result["where"]]
            c.send({"op": "merged", "merged": merged, "idmap": idmap, "send": send})
            for fp in send:
                c.send_file(fp, result["where"][fp])
            done = c.recv()
            if done.get("op") == "applied" and done.get("ok"):
                write_json(base_path, merged)
            c.send({"op": "bye"})
        finally:
            app.close()
            if staging and os.path.isdir(staging):
                for f in os.listdir(staging):
                    os.remove(os.path.join(staging, f))
                os.rmdir(staging)


def nudge(dev, server_id, port=None, timeout=3.0):
    """Ask a paired tablet (its devices.json entry) to sync now. Returns None, or why it didn't work."""
    addr = dev.get("addr")
    if not addr:
        return "it hasn't synced with this computer yet"
    try:
        with socket.create_connection((addr, port or NUDGE_PORT), timeout=timeout) as s:
            s.settimeout(timeout)
            c = Conn(s)
            hello = c.recv()
            mac = hmac.new(bytes.fromhex(dev["token"]), hello["nonce"].encode(), hashlib.sha256).hexdigest()
            c.send({"op": "nudge", "server": server_id, "mac": mac})
            r = c.recv()
            return None if r.get("op") == "ok" else r.get("msg", "the tablet said no")
    except (OSError, ConnectionError, ValueError, KeyError):
        return "reed isn't open on it, or it's on another Wi-Fi"


# ---------------------------------------------------------------------- main

def listening_socket(port):
    if os.environ.get("LISTEN_FDS") == "1" and os.environ.get("LISTEN_PID") == str(os.getpid()):
        return socket.socket(fileno=3)                     # handed over by systemd (reed-sync.socket)
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    s.bind(("::", port))
    s.listen(4)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--forever", action="store_true", help="don't exit when idle")
    args = ap.parse_args(argv)
    srv = listening_socket(args.port)
    srv.settimeout(None if args.forever else IDLE_EXIT_S)
    helper = Helper()
    while True:
        try:
            sock, addr = srv.accept()
        except socket.timeout:
            return 0                                       # idle: systemd starts us again when needed
        try:
            helper.serve(sock, addr[0])
        except (ConnectionError, OSError, ValueError, KeyError) as e:
            print(f"reed sync: {addr[0]}: {e}", file=sys.stderr)
        finally:
            sock.close()


if __name__ == "__main__":
    sys.exit(main())
