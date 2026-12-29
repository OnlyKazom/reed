"""reed's sync server: runs on the home server (the old phone, in Homedroid's Alpine Linux) and keeps the
library — every book, the folders and their order, reading positions, check marks, the planner, where stars and
boxes sit on the star map (and star icons). The computer
and the tablet each sync with it on their own, so they never need to be on at the same time.

    python3 -m reed.syncd --data ~/reed-server            (port 47121; plain Python, no Qt)

One account (a name and a password) for all your devices. The password itself never leaves the device:
it's stretched with PBKDF2 and only proofs made from that travel (HMAC of a fresh nonce). A device that
logged in gets its own token and syncs with that from then on.

The conversation (each message: 4-byte big-endian length + JSON; a file follows its header raw):
    server → device  hello {server, name, nonce, version, account, salt}   (account: one exists yet)
    device → server  create {user, salt, key, device, name}     (only while there's no account)
                     or login {user, proof, device, name}         (proof = HMAC-SHA256(key, nonce))
                     or auth {device, mac}                         (mac = HMAC-SHA256(token, nonce))
    server → device  loggedin {token} / ok / error {msg, unpaired}
    device → server  sync {state: snapshot}
    server → device  confirm {delete_server, delete_here}         (only if a lot would be deleted at once)
    device → server  decide {delete: true / false (keep everything)}
    server → device  need {fps}            device → server  file {fp, size} + bytes … (or missing {fp})
    server → device  merged {merged, idmap, send}   then file {fp, size} + bytes for each in send
    device → server  applied {ok}          server → device  bye
The server merges the device's library with its own (three-way, against what that device had after its
last sync — see reed.syncengine) and keeps the result. That device's "base" is stored only once the device
confirms, so an interrupted sync is simply done again next time.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import sys
import threading
import time

PORT = 47121
VERSION = 2
KDF_ROUNDS = 100_000
TRASH_DAYS = 30
_FP = re.compile(r"[0-9a-f]{40}(#[0-9]+)?")


def derive_key(password: str, salt_hex: str) -> str:
    """What the server keeps instead of the password (the devices compute the same)."""
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), KDF_ROUNDS).hex()


def proof(key_hex: str, nonce: str) -> str:
    return hmac.new(bytes.fromhex(key_hex), nonce.encode(), hashlib.sha256).hexdigest()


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
                raise ConnectionError("the other side went away")
            buf += chunk
        return bytes(buf)

    def send(self, msg):
        data = json.dumps(msg, ensure_ascii=False).encode()
        self.sock.sendall(len(data).to_bytes(4, "big") + data)

    def recv(self):
        n = int.from_bytes(self._exact(4), "big")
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
                    raise ConnectionError("the other side went away")
                f.write(chunk)
                left -= len(chunk)


# ---------------------------------------------------------------------- the server's own copy of the library

class ServerLibrary:
    """The library as the server keeps it: state.json (a snapshot, see reed.syncengine) and each book's file
    under files/<fingerprint>. Files no book uses any more wait in trash/ for 30 days."""

    def __init__(self, ddir):
        self.dir = ddir
        self.files = os.path.join(ddir, "files")
        self.trash = os.path.join(ddir, "trash")
        self.staging = os.path.join(ddir, "incoming")
        for d in (self.files, self.trash):
            os.makedirs(d, exist_ok=True)

    def blob(self, fp):
        return os.path.join(self.files, fp)

    def snapshot(self):
        st = read_json(os.path.join(self.dir, "state.json"), None) or {"changed": 0, "folders": [], "books": {}, "state": {}}
        return st, {fp: self.blob(fp) for fp in st["books"] if os.path.isfile(self.blob(fp))}

    def apply(self, merged, paths, staged, idmap=None):
        for fp, src in staged.items():
            os.replace(src, self.blob(fp))
        where = {fp: self.blob(fp) for fp in merged["books"] if os.path.isfile(self.blob(fp))}
        # a book whose file never arrived (the device listed it but couldn't send it) isn't kept
        for f in merged["folders"]:
            for c in f["columns"]:
                for g in c["groups"]:
                    g["items"] = [fp for fp in g["items"] if fp in where]
        merged["books"] = {fp: b for fp, b in merged["books"].items() if fp in where}
        merged["state"] = {fp: s for fp, s in merged.get("state", {}).items() if fp in where}
        write_json(os.path.join(self.dir, "state.json"), merged)
        now = int(time.time())
        for name in os.listdir(self.files):
            if name not in where:
                os.replace(os.path.join(self.files, name), os.path.join(self.trash, f"{now}-{name}"))
        for name in os.listdir(self.trash):
            stamp = name.split("-", 1)[0]
            if stamp.isdigit() and now - int(stamp) > TRASH_DAYS * 86400:
                os.remove(os.path.join(self.trash, name))
        return {"moved": {}, "trashed": [], "where": where}


# ---------------------------------------------------------------------- the server

class Server:
    def __init__(self, ddir, library=None):
        self.dir = ddir
        os.makedirs(self.dir, exist_ok=True)
        me = read_json(os.path.join(self.dir, "server.json"), None)
        if not me:
            host = socket.gethostname()
            me = {"id": secrets.token_hex(8), "name": host if host not in ("", "localhost") else "home server"}
            write_json(os.path.join(self.dir, "server.json"), me)
        self.me = me
        self.lib = library or ServerLibrary(self.dir)
        self.lock = threading.Lock()                       # one sync (or account change) at a time

    def account(self):
        return read_json(os.path.join(self.dir, "account.json"), None)

    def devices(self):
        return read_json(os.path.join(self.dir, "devices.json"), {})

    def _add_device(self, msg):
        devices = self.devices()
        token = secrets.token_hex(32)
        devices[str(msg.get("device", ""))] = {"name": str(msg.get("name", "device")), "token": token,
                                               "since": int(time.time() * 1000)}
        write_json(os.path.join(self.dir, "devices.json"), devices)
        return {"op": "loggedin", "token": token, "server": self.me["id"], "name": self.me["name"]}

    # ---- one connection

    def serve(self, sock, addr=None):
        sock.settimeout(120)
        c = Conn(sock)
        nonce = secrets.token_hex(16)
        acct = self.account()
        c.send({"op": "hello", "server": self.me["id"], "name": self.me["name"], "nonce": nonce, "version": VERSION,
                "account": acct is not None, "salt": acct["salt"] if acct else None})
        msg = c.recv()
        op = msg.get("op")
        if not msg.get("device"):
            c.send({"op": "error", "msg": "No device id."})
            return
        if op == "create":
            with self.lock:
                if self.account() is not None:
                    c.send({"op": "error", "msg": "This server already has an account — log in instead."})
                    return
                user = str(msg.get("user", "")).strip()
                salt, key = str(msg.get("salt", "")), str(msg.get("key", ""))
                if not user or not re.fullmatch(r"[0-9a-f]{32,}", salt) or not re.fullmatch(r"[0-9a-f]{64}", key):
                    c.send({"op": "error", "msg": "Choose a name and a password."})
                    return
                write_json(os.path.join(self.dir, "account.json"), {"user": user, "salt": salt, "key": key})
                c.send(self._add_device(msg))
            return
        if op == "login":
            good = (acct is not None and str(msg.get("user", "")).strip().lower() == acct["user"].lower()
                    and hmac.compare_digest(proof(acct["key"], nonce), str(msg.get("proof", ""))))
            if not good:
                time.sleep(2)                              # slows down guessing
                c.send({"op": "error", "msg": "Wrong name or password." if acct else "This server has no account yet."})
                return
            with self.lock:
                c.send(self._add_device(msg))
            return
        if op != "auth":
            return
        device = str(msg["device"])
        dev = self.devices().get(device)
        if not dev or not hmac.compare_digest(proof(dev["token"], nonce), str(msg.get("mac", ""))):
            c.send({"op": "error", "msg": "This device is logged out of the server — log in again.", "unpaired": True})
            return
        c.send({"op": "ok"})
        msg = c.recv()
        if msg.get("op") != "sync":
            return
        with self.lock:
            self._sync(c, device, msg)

    def _sync(self, c, device, msg):
        from reed.syncengine import adopt_ids, mass_deletion, merge, merge_map, merge_planner, remap_map, remap_planner
        base_path = os.path.join(self.dir, f"base-{re.sub(r'[^A-Za-z0-9_-]', '_', device)}.json")
        lib = self.lib
        staging = lib.staging
        try:
            sa, paths = lib.snapshot()
            sb = msg["state"]
            if any(not _FP.fullmatch(fp) for fp in sb.get("books", {})):
                c.send({"op": "error", "msg": "A book's fingerprint looks wrong."})
                return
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
                c.send({"op": "confirm", "delete_server": names(report["delete_a"], sa),
                        "delete_here": names(report["delete_b"], sb)})
                answer = c.recv()
                if answer.get("op") != "decide":
                    return
                if not answer.get("delete"):
                    merged, report = merge(None, sa, sb)       # keep everything: whatever was deleted comes back
            if sb.get("planner") is not None:                  # deadlines and to-dos
                merged["planner"] = merge_planner((base or {}).get("planner"), sa.get("planner"),
                                                  remap_planner(sb["planner"], idmap))
            elif sa.get("planner") is not None:
                merged["planner"] = sa["planner"]
            if sa.get("map") is not None or sb.get("map") is not None:      # where stars and boxes sit, star icons
                merged["map"] = merge_map(sa.get("map"), remap_map(sb.get("map"), idmap), merged)
            # books the server doesn't have yet come from the device
            need = [fp for fp in merged["books"] if fp not in paths]
            c.send({"op": "need", "fps": need})
            os.makedirs(staging, exist_ok=True)
            staged = {}
            for _ in need:
                head = c.recv()
                if head.get("op") == "file" and head.get("fp") in need:
                    dst = os.path.join(staging, head["fp"].replace("#", "-") + ".part")
                    c.recv_file_into(int(head["size"]), dst)
                    staged[head["fp"]] = dst
            result = lib.apply(merged, paths, staged, {})
            # what the device doesn't have yet goes the other way
            send = [fp for fp in merged["books"] if fp not in sb["books"] and fp in result["where"]]
            c.send({"op": "merged", "merged": merged, "idmap": idmap, "send": send})
            for fp in send:
                c.send_file(fp, result["where"][fp])
            done = c.recv()
            if done.get("op") == "applied" and done.get("ok"):
                write_json(base_path, merged)
            c.send({"op": "bye"})
        finally:
            if os.path.isdir(staging):
                for f in os.listdir(staging):
                    os.remove(os.path.join(staging, f))


# ---------------------------------------------------------------------- main

def listening_socket(port):
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    s.bind(("::", port))
    s.listen(8)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(description="reed's sync server")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT") or PORT))
    ap.add_argument("--data", default=os.path.expanduser("~/reed-server"))
    args = ap.parse_args(argv)
    server = Server(args.data)
    srv = listening_socket(args.port)
    print(f"reed sync server on port {args.port}, data in {args.data}", flush=True)

    def handle(sock, addr):
        try:
            server.serve(sock, addr)
        except (ConnectionError, OSError, ValueError, KeyError, TypeError) as e:
            print(f"reed sync: {addr}: {e!r}", file=sys.stderr, flush=True)
        finally:
            sock.close()

    while True:
        sock, addr = srv.accept()
        threading.Thread(target=handle, args=(sock, addr[0]), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main())
