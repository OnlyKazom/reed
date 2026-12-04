"""The computer's side of syncing with reed's sync server (reed.syncd, on the home server): logging in,
finding the server on the home network, and one sync. No GUI here (reed.syncbridge has that).

What this computer remembers (~/.local/share/reed/sync/client.json): the server's id, name and address,
this computer's device id, the account name and its token — never the password."""
import concurrent.futures
import ipaddress
import os
import secrets
import socket
import time
import uuid

from reed.syncd import PORT, Conn, derive_key, proof, read_json, write_json


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "reed", "sync")


def _hello(host, port, timeout):
    """(Conn, hello) if a reed sync server answers there, else None."""
    try:
        s = socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return None
    try:
        s.settimeout(timeout)
        c = Conn(s)
        h = c.recv()
        if h.get("op") == "hello" and h.get("version", 1) >= 2:
            s.settimeout(120)
            return c, h
    except (OSError, ConnectionError, ValueError):
        pass
    s.close()
    return None


def local_networks():
    """This computer's home network(s), e.g. 192.168.10.0/24 (no packet is sent to find out)."""
    out = []
    for probe in ("10.255.255.255", "192.168.255.255"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((probe, 9))
                ip = s.getsockname()[0]
        except OSError:
            continue
        net = ipaddress.ip_network(f"{ip}/24", strict=False)
        if not ip.startswith("127.") and net not in out:
            out.append(net)
    return out


def find_servers(port=PORT, timeout=0.8):
    """reed sync servers on the home network: [{"host", "port", "server", "name", "account"}]."""
    hosts = [str(h) for net in local_networks() for h in net.hosts()]

    def probe(host):
        r = _hello(host, port, timeout)
        if r is None:
            return None
        c, h = r
        c.sock.close()
        return {"host": host, "port": port, "server": h["server"], "name": h.get("name", host), "account": h.get("account")}

    with concurrent.futures.ThreadPoolExecutor(64) as ex:
        return [r for r in ex.map(probe, hosts) if r]


def _differs(snap, merged):
    """Would applying *merged* change anything here? (Folders, books and their names, the planner, and reading
    positions or check marks newer than this computer's; star map places and icons.)"""
    from reed.syncengine import _planner_records, map_differs
    if snap["folders"] != merged["folders"] or snap["books"] != merged["books"]:
        return True
    if "planner" in merged and _planner_records(snap.get("planner")) != _planner_records(merged["planner"]):
        return True
    if "map" in merged and map_differs(snap.get("map"), merged["map"]):
        return True
    for fp, st in merged.get("state", {}).items():
        mine = snap.get("state", {}).get(fp, {})
        for field in ("pos", "done"):
            if (st.get(field) or {}).get("t", 0) > (mine.get(field) or {}).get("t", 0):
                return True
    return False


class Client:
    def __init__(self, ddir=None):
        self.dir = ddir or data_dir()
        self.path = os.path.join(self.dir, "client.json")
        self.cfg = read_json(self.path, {})
        self._scanned = -1e9
        if not self.cfg.get("device"):
            self.cfg["device"] = str(uuid.uuid4())
            self._save()

    def _save(self):
        write_json(self.path, self.cfg)

    @property
    def logged_in(self):
        return bool(self.cfg.get("token"))

    @property
    def server_name(self):
        return self.cfg.get("name") or "the server"

    @property
    def user(self):
        return self.cfg.get("user", "")

    # ---- logging in

    def login(self, host, port, user, password, create=False):
        """Log in (or, on a server without an account yet, create it). Returns None, or what went wrong."""
        r = _hello(host, port, 5)
        if r is None:
            return f"No reed server answers at {host}."
        c, hello = r
        try:
            me = socket.gethostname()
            if create:
                salt = secrets.token_hex(16)
                c.send({"op": "create", "user": user, "salt": salt, "key": derive_key(password, salt),
                        "device": self.cfg["device"], "name": me})
            else:
                if not hello.get("account"):
                    return "This server has no account yet — create one."
                key = derive_key(password, hello["salt"])
                c.send({"op": "login", "user": user, "proof": proof(key, hello["nonce"]),
                        "device": self.cfg["device"], "name": me})
            a = c.recv()
        except (OSError, ConnectionError, ValueError) as e:
            return f"The server stopped answering ({e})."
        finally:
            c.sock.close()
        if a.get("op") != "loggedin":
            return a.get("msg", "That didn't work.")
        self.cfg.update(token=a["token"], server=hello["server"], name=hello.get("name", ""), host=host, port=port,
                        user=user.strip())
        self._save()
        return None

    def logout(self):
        for k in ("token", "server", "name", "host", "port", "user"):
            self.cfg.pop(k, None)
        self._save()

    # ---- reaching the server

    def reach(self):
        """(Conn, hello) with the server this computer is logged in to: at its last address, or found again."""
        host, port = self.cfg.get("host"), self.cfg.get("port", PORT)
        if host:
            r = _hello(host, port, 4)
            if r and r[1]["server"] == self.cfg.get("server"):
                return r
            if r:
                r[0].sock.close()
        if time.monotonic() - self._scanned < 600:          # looking around the whole network: not every minute
            return None
        self._scanned = time.monotonic()
        for s in find_servers(port):
            if s["server"] == self.cfg.get("server"):
                self.cfg["host"] = s["host"]
                self._save()
                return _hello(s["host"], port, 4)
        return None

    # ---- one sync

    def sync_once(self, lib, decide=None):
        """Sync *lib* (a reed.syncpc.PcLibrary) with the server. decide(delete_server, delete_here) → bool is asked
        when a lot would be deleted at once. Returns {"ok", "changed", "note", "moved", "trashed", "loggedout"} —
        changed: the library here was changed by the sync."""
        out = {"ok": False, "changed": False, "note": "", "moved": {}, "trashed": [], "loggedout": False}
        r = self.reach()
        if r is None:
            out["note"] = f"Can't reach {self.server_name} — is it on, and is this computer on the home Wi-Fi?"
            return out
        c, hello = r
        try:
            c.send({"op": "auth", "device": self.cfg["device"], "mac": proof(self.cfg["token"], hello["nonce"])})
            a = c.recv()
            if a.get("op") != "ok":
                if a.get("unpaired"):
                    self.logout()
                    out["loggedout"] = True
                out["note"] = a.get("msg", "The server said no.")
                return out
            snap, paths = lib.snapshot()
            c.send({"op": "sync", "state": snap})
            m = c.recv()
            if m.get("op") == "confirm":
                yes = bool(decide and decide(m.get("delete_server", []), m.get("delete_here", [])))
                c.send({"op": "decide", "delete": yes})
                m = c.recv()
            if m.get("op") != "need":
                out["note"] = m.get("msg", "The server stopped the sync.")
                return out
            need = m["fps"]
            for fp in need:
                p = paths.get(fp)
                if p and os.path.isfile(p):
                    c.send_file(fp, p)
                else:
                    c.send({"op": "missing", "fp": fp})
            m = c.recv()
            staging = os.path.join(lib.store.root, ".reed-incoming")
            os.makedirs(staging, exist_ok=True)
            staged = {}
            try:
                for _ in m["send"]:
                    head = c.recv()
                    dst = os.path.join(staging, head["fp"].replace("#", "-") + ".part")
                    c.recv_file_into(int(head["size"]), dst)
                    staged[head["fp"]] = dst
                merged = m["merged"]
                changed = bool(staged or m.get("idmap")) or _differs(snap, merged)
                if changed:                            # (nothing new: the files aren't touched, the app isn't reloaded)
                    result = lib.apply(merged, paths, staged, m.get("idmap") or {})
                else:
                    result = {"moved": {}, "trashed": [], "where": paths}
                complete = all(fp in result["where"] for fp in merged["books"])
                c.send({"op": "applied", "ok": complete})
                try:
                    c.recv()
                except (OSError, ConnectionError):
                    pass
            finally:
                for f in os.listdir(staging):
                    os.remove(os.path.join(staging, f))
                os.rmdir(staging)
            n = len(need) + len(m["send"])
            out.update(ok=True, changed=changed, moved=result["moved"], trashed=result["trashed"],
                       note="Up to date" if n == 0 else f"Synced ({n} book{'' if n == 1 else 's'} sent or received)")
            return out
        except (OSError, ConnectionError, ValueError, KeyError) as e:
            out["note"] = f"The sync stopped: {e}"
            return out
        finally:
            c.sock.close()
