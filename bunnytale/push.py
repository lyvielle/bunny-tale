"""Web push (RFC 8030 / 8291 / 8292) and FCM for the Android app, both hand-rolled."""
import os, time, json, base64, hashlib, threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding as asym_padding, utils as asym_utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import request
from .config import DATA_DIR, VAPID_SUBJECT, FCM_SA
from .web import app
from .auth import auth, fail
from . import store
from cryptography.fernet import InvalidToken
from .store import conn, unseal, lseal, lopen, master, uid_of
from .live import watching


# ---- web push (RFC 8030 / 8291 / 8292) ----
_vapid = None
_vlock = threading.Lock()
PUSH_HOSTS = ("googleapis.com", "mozilla.com", "push.apple.com", "notify.windows.com")
PUSHPOOL = ThreadPoolExecutor(max_workers=6)


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def vapid():
    global _vapid
    with _vlock:
        if _vapid is None:
            path = os.path.join(DATA_DIR, "vapid.pem")
            if not os.path.exists(path):
                pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(pem)
            key = serialization.load_pem_private_key(open(path, "rb").read(), None)
            pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            _vapid = (key, b64u(pub))
        return _vapid


def vapid_jwt(aud):
    key, _ = vapid()
    j = lambda d: b64u(json.dumps(d, separators=(",", ":")).encode())
    msg = f'{j({"typ": "JWT", "alg": "ES256"})}.{j({"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": VAPID_SUBJECT})}'
    r, s = asym_utils.decode_dss_signature(key.sign(msg.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{msg}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def push_encrypt(sub, payload, as_priv=None, salt=None):  # aes128gcm content coding, RFC 8291
    ua_pub, auth_secret = unb64u(sub["keys"]["p256dh"]), unb64u(sub["keys"]["auth"])
    as_priv = as_priv or ec.generate_private_key(ec.SECP256R1())
    as_pub = as_priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    secret = as_priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    salt = salt or os.urandom(16)
    ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth_secret, info=b"WebPush: info\0" + ua_pub + as_pub).derive(secret)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\0").derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\0").derive(ikm)
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_pub)]) + as_pub + AESGCM(cek).encrypt(nonce, payload + b"\x02", None)


def push_ok_endpoint(url):
    u = urlparse(url)
    h = (u.hostname or "").lower()
    return u.scheme == "https" and any(h == d or h.endswith("." + d) for d in PUSH_HOSTS)


def push_send(sub, payload):
    u = urlparse(sub["endpoint"])
    r = requests.post(sub["endpoint"], data=push_encrypt(sub, payload), timeout=15, headers={
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "3600", "Urgency": "high",
        "Authorization": f"vapid t={vapid_jwt(f'{u.scheme}://{u.netloc}')}, k={vapid()[1]}"})
    return r.status_code


# ---- FCM (Android app only; HTTP v1 API, service-account JWT) ----
_fcm = {"sa": None, "tok": None, "exp": 0}
_fcm_lock = threading.Lock()


def fcm_sa():
    if _fcm["sa"] is None:
        raw, sa = FCM_SA, {}
        try:
            if raw and not raw.startswith("{"):
                raw = open(raw).read() if os.path.exists(raw) else base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
            sa = json.loads(raw) if raw else {}
            if raw and not all(sa.get(k) for k in ("client_email", "private_key", "project_id")):
                raise ValueError("client_email, private_key or project_id missing")
        except Exception as e:
            print(f"[fcm] FCM_SERVICE_ACCOUNT is set but unusable ({type(e).__name__}: {e}); Android push is off", flush=True)
            sa = {}
        _fcm["sa"] = sa
    return _fcm["sa"]


def fcm_on():
    return bool(fcm_sa())


def fcm_token():
    with _fcm_lock:
        if _fcm["tok"] and time.time() < _fcm["exp"] - 60:
            return _fcm["tok"]
        sa, now = fcm_sa(), int(time.time())
        j = lambda d: b64u(json.dumps(d, separators=(",", ":")).encode())
        msg = f'{j({"alg": "RS256", "typ": "JWT"})}.{j({"iss": sa["client_email"], "scope": "https://www.googleapis.com/auth/firebase.messaging", "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600})}'
        key = serialization.load_pem_private_key(sa["private_key"].encode(), None)
        sig = key.sign(msg.encode(), asym_padding.PKCS1v15(), hashes.SHA256())
        r = requests.post("https://oauth2.googleapis.com/token", timeout=15, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": f"{msg}.{b64u(sig)}"})
        if not r.ok:
            print(f"[fcm] OAuth token request failed {r.status_code}: {r.text[:300]}", flush=True)
        r.raise_for_status()
        _fcm["tok"], _fcm["exp"] = r.json()["access_token"], now + int(r.json().get("expires_in", 3600))
        return _fcm["tok"]


def fcm_send(token, data, ttl=3600):
    """Data-only, high-priority message: the app builds the notification itself, so it also works when the app is closed.
    Returns the HTTP status, or 0 when the request could not be made at all."""
    bad = [k for k in data if k in ("from", "notification", "message_type") or k.startswith(("google", "gcm"))]
    if bad:  # FCM rejects the whole message (400) for reserved data keys
        print(f"[fcm] reserved data key(s) {bad}, not sent", flush=True)
        return 400
    try:
        r = requests.post(f"https://fcm.googleapis.com/v1/projects/{fcm_sa()['project_id']}/messages:send", timeout=15,
                          headers={"Authorization": f"Bearer {fcm_token()}"},
                          json={"message": {"token": token, "data": {k: str(v) for k, v in data.items()},
                                            "android": {"priority": "HIGH", "ttl": f"{ttl}s"}}})
    except Exception as e:
        print(f"[fcm] send error: {type(e).__name__}: {e}", flush=True)
        return 0
    if r.status_code == 401:  # cached OAuth token was rejected: fetch a new one next time
        _fcm["tok"] = None
    if r.status_code != 200:
        print(f"[fcm] send failed {r.status_code}: {r.text[:300]}", flush=True)
    return r.status_code


def push_devices(uid=None):
    """Registered devices as (eid, uid, sub); sub is {"fcm": token, "msgs": bool} or a Web Push subscription."""
    m = store._master
    with conn() as c:
        rows = c.execute("SELECT eid, uid, sub FROM push" + (" WHERE uid=?" if uid else ""), (uid,) if uid else ()).fetchall()
    out = []
    for eid, u, blob in rows:
        try:
            out.append((eid, u, lopen(blob)))  # local key: survives an auto-wipe
            continue
        except (InvalidToken, ValueError):
            pass
        try:  # registered before 2026-12-22: sealed with the blanket key, replaced when the device registers again
            if m:
                out.append((eid, u, json.loads(unseal(m, bytes(blob)))))
        except (InvalidTag, ValueError):
            print(f"[push] device {eid[:8]} cannot be read (key changed?), removed", flush=True)
            with conn() as c:
                c.execute("DELETE FROM push WHERE eid=?", (eid,))
    return out


def push_drop(eid):
    with conn() as c:
        c.execute("DELETE FROM push WHERE eid=?", (eid,))


def push_one(eid, sub, title, body, extra=None):
    """Deliver one notification to one device and clean up devices that are gone. Runs in a pool thread."""
    try:
        if "fcm" in sub:
            if not fcm_on():
                print(f"[push] app {eid[:8]}: skipped, FCM is not configured", flush=True)
                return 0
            st = fcm_send(sub["fcm"], {"type": "message", "title": title, "body": body, **(extra or {})})
            print(f"[push] app {eid[:8]}: FCM status {st}", flush=True)
            if st == 404:  # token no longer valid
                push_drop(eid)
            return st
        st = push_send(sub, json.dumps({"title": title, "body": body, **(extra or {})}).encode())
        print(f"[push] web {eid[:8]}: status {st}", flush=True)
        if st in (404, 410):  # subscription is gone
            push_drop(eid)
        return st
    except Exception as e:
        print(f"[push] {eid[:8]} failed: {type(e).__name__}: {e}", flush=True)
        return 0


def notify(sender_uid, name, atts, text, gif=False, what=None):
    """Push to every subscribed device of users who are not looking at the chat right now. Runs in a worker thread."""
    if not what:
        what = "sent a message"
        if gif and not text and not atts:
            what = "sent a GIF"
        elif atts and not text:
            what = {"image": "sent a photo", "video": "sent a video", "audio": "sent an audio file"}.get(atts[0]["k"], "sent a file")
    here = watching()
    devs = push_devices()
    print(f"[push] {name} {what}: {len(devs)} device(s), chat open for {len(here)} user(s)", flush=True)
    for eid, uid, sub in devs:
        kind = "app" if "fcm" in sub else "web"
        if uid == sender_uid:
            continue
        if uid in here:
            print(f"[push] {kind} {eid[:8]}: skipped, its user has the chat open ({here[uid]})", flush=True)
            continue
        if kind == "app" and sub.get("msgs") is False:
            continue  # app registered for alarms only (notifications switched off)
        PUSHPOOL.submit(push_one, eid, sub, "Bunny Tale", f"{name} {what}")


# ---- push subscriptions ----
@app.route("/push/subscribe", methods=["POST"])
def push_subscribe():
    s = auth()
    if not s:
        return "", 401
    j = request.get_json(silent=True) or {}
    keys = j.get("keys") if isinstance(j.get("keys"), dict) else {}
    ep = str(j.get("endpoint", ""))
    if not push_ok_endpoint(ep) or not keys.get("p256dh") or not keys.get("auth"):
        return "Unsupported push service", 400
    try:
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    sub = {"endpoint": ep, "keys": {"p256dh": str(keys["p256dh"]), "auth": str(keys["auth"])}}
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO push VALUES(?,?,?)",
                  (hashlib.sha256(ep.encode()).hexdigest(), uid, lseal({**sub, "em": s["email"]})))
    return "", 204


@app.route("/push/fcm", methods=["POST"])
def push_fcm():  # Android app: register / remove an FCM token. msgs=false: alarms only (notifications switched off)
    s = auth()
    if not s:
        return "", 401
    j = request.get_json(silent=True) or {}
    tok = str(j.get("token", ""))
    if not fcm_on():
        return "FCM is not configured on the server", 400
    if not 20 < len(tok) < 400:
        return "Invalid token", 400
    try:
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    eid = hashlib.sha256(("fcm:" + tok).encode()).hexdigest()
    with conn() as c:
        if j.get("off"):
            c.execute("DELETE FROM push WHERE eid=? AND uid=?", (eid, uid))
            print(f"[fcm] app {eid[:8]} unregistered", flush=True)
        else:
            msgs = j.get("msgs") is not False
            c.execute("INSERT OR REPLACE INTO push VALUES(?,?,?)", (eid, uid, lseal({"fcm": tok, "msgs": msgs, "em": s["email"]})))
            print(f"[fcm] app {eid[:8]} registered ({'messages + alarms' if msgs else 'alarms only'})", flush=True)
    return "", 204


@app.route("/push/unsubscribe", methods=["POST"])
def push_unsubscribe():
    s = auth()
    if not s:
        return "", 401
    ep = str((request.get_json(silent=True) or {}).get("endpoint", ""))
    try:
        master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:
        c.execute("DELETE FROM push WHERE eid=? AND uid=?", (hashlib.sha256(ep.encode()).hexdigest(), uid))
    return "", 204


if FCM_SA and fcm_on():
    print(f"[fcm] enabled for Firebase project {fcm_sa()['project_id']}", flush=True)
