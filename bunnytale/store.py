"""Chat data: the blanket key, per-message keys, the SQLite database."""
import os, time, json, hashlib, hmac, base64, threading, sqlite3
from contextlib import contextmanager
import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from .config import DATA_DIR, KEYFILE, H_FILENAME
from cryptography.fernet import InvalidToken
from flask import g, has_request_context
from .auth import api, upload_bytes, reason, BunnyError, fernet


# ---- crypto: blanket AES key (from .bunnyc on the Bunny server) + one random AES key per message ----
def seal(key, data):
    n = os.urandom(12)
    return n + AESGCM(key).encrypt(n, data, None)


def unseal(key, blob):
    return AESGCM(key).decrypt(blob[:12], blob[12:], None)


_master = None
_mlock = threading.Lock()


def master():
    """The blanket key. Derived from the seed stored in .bunnyc (created on first use), cached in memory."""
    global _master
    if _master:
        return _master
    with _mlock:
        if _master:
            return _master
        if has_request_context():
            g.svc = True  # e.g. the Android app answering an alarm (token, no session): the key is still needed
        if meta_get("pending"):  # an auto-wipe left Bunny-side clean-up to do (media files + old key file)
            try:
                remote_cleanup(lambda n: api("GET", "/api/delete", headers={H_FILENAME: n}).status_code)
            except (BunnyError, requests.RequestException):
                pass
        r = api("GET", "/api/read")
        if not r.ok:
            raise RuntimeError(reason(r))
        have = any(str(next((v for k, v in d.items() if k.lower() == "filename"), "")) == KEYFILE for d in r.json())
        if not have:
            r = upload_bytes(KEYFILE, base64.b64encode(os.urandom(32)))
            if not r.ok:
                raise RuntimeError(reason(r))
        r = api("GET", "/api/download", headers={H_FILENAME: KEYFILE})
        if not r.ok:
            raise RuntimeError(reason(r))
        seed = r.content.strip()
        if len(seed) < 16:
            raise RuntimeError(f"{KEYFILE} on the server is empty or too short")
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"bunnychat/blanket/v1").derive(seed)
        check_db(key)
        _master = key
        rekey()
        return key


def uid_of(email):  # stable pseudonymous id of a sender, used for "own message" / delete permission
    return hmac.new(master(), email.lower().encode(), hashlib.sha256).hexdigest()[:16]


# ---- the local key (remember.key / REMEMBER_KEY, as for "stay signed in"): for what must outlive a wipe ----
def lseal(obj):
    return fernet().encrypt(json.dumps(obj).encode())


def lopen(blob):  # raises InvalidToken / ValueError
    return json.loads(fernet().decrypt(bytes(blob)))


def rekey():
    """uids come from the blanket key, which an auto-wipe replaces. Devices and members are kept with the local key and
    their email, so they get their new uid here instead of being lost (no push or alarm until everyone opened the chat)."""
    with conn() as c:
        for eid, blob in c.execute("SELECT eid, sub FROM push").fetchall():
            try:
                c.execute("UPDATE push SET uid=? WHERE eid=?", (uid_of(lopen(blob)["em"]), eid))
            except (InvalidToken, ValueError, KeyError):
                pass  # an old row sealed with the blanket key: push_devices drops it once it can't be read
        rows = c.execute("SELECT uid, name FROM members").fetchall()
        for uid, blob in rows:
            try:
                v = lopen(blob)
            except (InvalidToken, ValueError):
                continue
            new = uid_of(v["em"])
            if new != uid:
                c.execute("DELETE FROM members WHERE uid=?", (uid,))
                c.execute("INSERT OR REPLACE INTO members VALUES(?,?)", (new, blob))


# ---- database ----
DB_PATH = os.path.join(DATA_DIR, "chat.db")


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.execute("PRAGMA secure_delete=ON")  # deleted rows are zeroed, not just unlinked
    try:
        with c:
            yield c
    finally:
        c.close()


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL,
            uid TEXT NOT NULL, mkey BLOB NOT NULL, body BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS media(ref TEXT PRIMARY KEY, msg_id INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS media_msg ON media(msg_id);
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS nicks(uid TEXT PRIMARY KEY, nick BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS hearts(msg_id INTEGER NOT NULL, uid TEXT NOT NULL, PRIMARY KEY(msg_id, uid));
        CREATE TABLE IF NOT EXISTS push(eid TEXT PRIMARY KEY, uid TEXT NOT NULL, sub BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS members(uid TEXT PRIMARY KEY, name BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS sess(k TEXT PRIMARY KEY, v BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS pool(k TEXT PRIMARY KEY, v BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS alarms(id TEXT PRIMARY KEY, v BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS sched(id TEXT PRIMARY KEY, at INTEGER NOT NULL, v BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS reads(uid TEXT PRIMARY KEY, mid INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS pins(msg_id INTEGER PRIMARY KEY, uid TEXT NOT NULL, ts INTEGER NOT NULL);""")
    c.execute("INSERT OR IGNORE INTO meta VALUES('activity', ?)", (str(int(time.time())).encode(),))
    c.commit()
    c.close()


def meta_get(k):
    with conn() as c:
        row = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return bytes(row[0]).decode() if row else None


def meta_set(k, v):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v).encode()))


def meta_del(k):
    with conn() as c:
        c.execute("DELETE FROM meta WHERE k=?", (k,))


def check_db(key):
    with conn() as c:
        row = c.execute("SELECT v FROM meta WHERE k='check'").fetchone()
        if row:
            try:
                unseal(key, bytes(row[0]))
            except InvalidTag:
                raise RuntimeError(f"The key in {KEYFILE} does not match the existing chat database.")
        else:
            c.execute("INSERT INTO meta VALUES('check', ?)", (seal(key, b"bunnychat"),))


def wipe_db():
    """Rewrite the database file so nothing of the deleted rows is left in free pages or the WAL."""
    c = sqlite3.connect(DB_PATH, timeout=30)
    try:
        c.execute("PRAGMA secure_delete=ON")
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("VACUUM")
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        c.close()


def wipe_checkpoint():
    c = sqlite3.connect(DB_PATH, timeout=15)
    try:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        c.close()


def nick_map(m):  # uid -> nickname (stored encrypted with the blanket key)
    out = {}
    with conn() as c:
        for uid, blob in c.execute("SELECT uid, nick FROM nicks"):
            try:
                out[uid] = unseal(m, blob).decode()
            except (InvalidTag, UnicodeDecodeError):
                pass
    return out


COLS = "id,ts,uid,mkey,body"


def open_row(m, row, nk):
    id_, ts, uid, mkey, body = row
    try:
        p = json.loads(unseal(unseal(m, mkey), unseal(m, body)))
    except (InvalidTag, ValueError):
        return None
    return {"id": id_, "ts": ts, "u": uid, "s": nk.get(uid) or p.get("s", ""), "t": p.get("t", ""),
            "a": p.get("a", []), "r": p.get("r"), "g": p.get("g"), "e": p.get("e"), "x": p.get("x"), "gr": p.get("gr")}


def quote_of(m, rid, nk):
    """What a reply shows of its original, resolved when read: a deleted original leaves nothing behind."""
    with conn() as c:
        row = c.execute(f"SELECT {COLS} FROM messages WHERE id=?", (rid,)).fetchone()
    o = open_row(m, row, nk) if row else None
    if not o:
        return {"id": rid, "gone": True}
    t = o["t"].strip()
    if len(t) > 140:
        t = t[:140].rstrip() + "…"
    a = o["a"][0] if o["a"] else {}
    return {"id": rid, "s": o["s"], "u": o["u"], "t": t, "k": a.get("k", "") or ("gif" if o.get("g") else ""), "n": a.get("n", "")}


def decode_rows(m, rows, nk):
    items = [x for x in (open_row(m, r, nk) for r in rows) if x]
    hs = {}
    if items:
        with conn() as c:
            ids = [x["id"] for x in items]
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                for mid, uid in c.execute(f"SELECT msg_id, uid FROM hearts WHERE msg_id IN ({','.join('?' * len(part))}) ORDER BY rowid", part):
                    hs.setdefault(mid, []).append(uid)
    for x in items:
        x["h"] = hs.get(x["id"], [])
        rid = x.pop("r", None)
        if rid:
            x["q"] = quote_of(m, rid, nk)
    return items


# ---- activity, idle auto-wipe ----
_last_touch = 0.0
_wipe_lock = threading.Lock()


def touch_activity(force=False):
    global _last_touch
    now = time.time()
    if force or now - _last_touch > 60:
        _last_touch = now
        try:
            meta_set("activity", int(now))
        except Exception:
            pass


def remote_cleanup(delete):
    """Delete what the auto-wipe left on the Bunny server (media + the key file). delete(name) -> HTTP status."""
    refs = json.loads(meta_get("orphans") or "[]")
    for name in refs + [KEYFILE]:
        if delete(name) in (401, 403):
            return False
    meta_del("orphans")
    meta_del("pending")
    return True


init_db()
