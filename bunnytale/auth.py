"""Bunny sessions: one Bunny login per account shared by all its devices, "stay signed in", login / logout."""
import os, time, json, hashlib, secrets, threading
from urllib.parse import quote
import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import g, request, session, redirect, flash, Response, has_request_context
from .config import API, H_LOGIN, HWID_SALT, VERIFY, DATA_DIR
from .web import app, page
from . import store


def hwid(email):  # 64 alphanumeric chars, stable per email
    return hashlib.sha256((HWID_SALT + email.lower()).encode()).hexdigest().upper()


class AuthError(Exception):  # not signed in / Bunny rejected the credentials
    pass


class BunnyError(Exception):  # Bunny unreachable or failing: the user stays signed in
    pass


LOGIN_HINTS = {  # Bunny's login errors, in words a user can act on
    "Mismatch between assigned user and requesting user": "This email does not belong to this license ID. Check both (your phone may have filled in another email).",
    "Mismatch between hardware ID": "This email does not belong to this license ID. Check both (your phone may have filled in another email).",
    "User not found": "No account with this email. Check its spelling, including upper and lower case.",
}


def login_reason(r):
    t = reason(r)
    return LOGIN_HINTS.get(t, t)


def who(email):  # for logs: enough to tell accounts apart, not the full address
    return email.split("@")[0][:3] + "…"


def reason(r):
    try:
        try:
            j = r.json()
            if isinstance(j, dict):
                return next((str(v) for k, v in j.items() if k.lower() == "reason"), str(j))
        except ValueError:
            pass
        return r.text or f"HTTP {r.status_code}"
    except Exception:
        r.close()
        return f"Server error (HTTP {r.status_code})"


# ---- Bunny sessions ----
# One Bunny session per ACCOUNT, shared by every browser/device of that account. Several devices logging in as
# the same account would otherwise invalidate each other's token and log each other out.
SESS = {}  # browser session id -> {email, name, last, chk, stay}
POOL = {}  # account email -> {token, ext, creds, stay, lock}
IDLE = 24 * 3600  # browser sessions without "stay signed in" end after 24h unused
_login_lock = threading.Lock()


def bunny_login(creds):
    body = {"license": creds["license"], "hwid": hwid(creds["email"]), "email": creds["email"], "password": creds["password"]}
    return requests.get(f"{API}/api/license/login", headers={H_LOGIN: json.dumps(body)}, verify=VERIFY, timeout=30)


def token_of(r):
    try:
        t = r.json().get("session")
    except ValueError:
        t = None
    if not t:
        raise BunnyError("No session in response: " + r.text[:200])
    return t


def pool_set(creds, token, stay=False):
    key = creds["email"].lower()
    p = POOL.get(key)
    if p:
        p.update(token=token, ext=time.time(), creds=creds, stay=p.get("stay") or stay)
    else:
        POOL[key] = {"token": token, "ext": time.time(), "creds": creds, "stay": stay, "lock": threading.Lock()}
    save_pool(key)


# ---- sessions are kept in the database too (local key): a restart or redeploy signs nobody out ----
def save_sess(sid):
    s = SESS.get(sid)
    with store.conn() as c:
        if s:
            c.execute("INSERT OR REPLACE INTO sess VALUES(?,?)", (_h(sid), store.lseal({**s, "sid": sid})))
        else:
            c.execute("DELETE FROM sess WHERE k=?", (_h(sid),))


def save_pool(key):
    p = POOL.get(key)
    with store.conn() as c:
        if p:  # the password only for "stay signed in" accounts, which keep it on the server anyway (remember.json)
            v = {"email": key, "token": p["token"], "ext": p["ext"], "stay": bool(p.get("stay")),
                 "creds": p["creds"] if p.get("stay") else None}
            c.execute("INSERT OR REPLACE INTO pool VALUES(?,?)", (_h(key), store.lseal(v)))
        else:
            c.execute("DELETE FROM pool WHERE k=?", (_h(key),))


def load_sessions():
    now, n = time.time(), 0
    with store.conn() as c:
        for k, blob in c.execute("SELECT k, v FROM pool").fetchall():
            try:
                v = store.lopen(blob)
                POOL[v["email"]] = {"token": v["token"], "ext": v["ext"], "creds": v["creds"], "stay": v["stay"], "lock": threading.Lock()}
            except (InvalidToken, ValueError, KeyError):
                c.execute("DELETE FROM pool WHERE k=?", (k,))
        for k, blob in c.execute("SELECT k, v FROM sess").fetchall():
            try:
                v = store.lopen(blob)
                sid = v.pop("sid")
                if v["stay"] or now - v["last"] < IDLE:
                    SESS[sid] = v
                    n += 1
                    continue
            except (InvalidToken, ValueError, KeyError):
                pass
            c.execute("DELETE FROM sess WHERE k=?", (k,))
    if n:
        print(f"[auth] {n} session(s) restored", flush=True)


def pool_token(email, bad=None, verify=False):
    """Valid token of this account. Extends it every 20 min and re-logs in when Bunny dropped it.
    AuthError only when Bunny rejects the stored credentials; `bad` = a token that just failed."""
    key = email.lower()
    p = POOL.get(key)
    if not p:
        raise AuthError
    with p["lock"]:
        if not p["creds"] and (bad or time.time() - p["ext"] > 50 * 60):  # restored without a password: no re-login
            POOL.pop(key, None)
            save_pool(key)
            raise AuthError
        if bad and p["token"] != bad:
            return p["token"]  # another request already refreshed it
        if not bad and not verify and time.time() - p["ext"] < 20 * 60:
            return p["token"]
        if not bad:
            try:
                e = requests.post(f"{API}/api/license/extend", headers={"Auth-Token": p["token"]}, timeout=30, verify=VERIFY)
            except requests.RequestException:
                raise BunnyError("The Bunny server is not reachable")
            if e.ok:
                p["ext"] = time.time()
                save_pool(key)
                return p["token"]
            if not p["creds"]:
                POOL.pop(key, None)
                save_pool(key)
                raise AuthError
        try:
            r = bunny_login(p["creds"])
        except requests.RequestException:
            raise BunnyError("The Bunny server is not reachable")
        if r.ok:
            p["token"], p["ext"] = token_of(r), time.time()
            save_pool(key)
            return p["token"]
        if r.status_code >= 500:
            raise BunnyError(reason(r))
        print(f"[auth] automatic re-login for {who(key)} refused ({r.status_code}: {reason(r)}): signed out", flush=True)
        POOL.pop(key, None)
        save_pool(key)
        raise AuthError


def new_session(email, stay=False):
    sid = secrets.token_hex(16)
    now = time.time()
    SESS[sid] = {"email": email.lower(), "name": email.split("@")[0][:32], "last": now, "chk": now, "stay": stay}
    session["sid"] = sid
    session.permanent = True  # a phone that kills the browser/app must not lose the login with it
    save_sess(sid)
    return sid


def release(sid):
    s = SESS.pop(sid, None)
    if s:
        save_sess(sid)
    if s and not any(x["email"] == s["email"] for x in SESS.values()):
        POOL.pop(s["email"], None)  # last browser of this account left: forget its Bunny session
        save_pool(s["email"])


def drop():
    release(session.pop("sid", None))


def remember(resp, creds):  # license + email only; the password stays with the browser's password manager
    for k, v in (("bc_lic", creds["license"]), ("bc_em", creds["email"])):
        resp.set_cookie(k, v, max_age=365 * 86400, httponly=True, samesite="Lax")
    return resp


# ---- "stay signed in": credentials kept encrypted on the server, looked up via a random cookie token ----
STAY_DAYS = 90
_store_lock = threading.Lock()
_fernet = None
AUTO = {}  # sha256(rt token) -> sid of the session auto-login created


def fernet():
    global _fernet
    if _fernet is None:
        key = os.environ.get("REMEMBER_KEY", "").encode()
        if not key:
            os.makedirs(DATA_DIR, exist_ok=True)
            path = os.path.join(DATA_DIR, "remember.key")
            if not os.path.exists(path):
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(Fernet.generate_key())
            key = open(path, "rb").read()
        _fernet = Fernet(key)
    return _fernet


def _h(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def _load():
    try:
        with open(os.path.join(DATA_DIR, "remember.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d):
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "remember.json")
    with open(path + ".tmp", "w") as f:
        json.dump(d, f)
    os.replace(path + ".tmp", path)


def stay_save(creds):
    tok, now = secrets.token_urlsafe(32), time.time()
    with _store_lock:
        d = {k: v for k, v in _load().items() if v["exp"] > now}
        d[_h(tok)] = {"exp": now + STAY_DAYS * 86400, "c": fernet().encrypt(json.dumps(creds).encode()).decode()}
        _save(d)
    return tok


def stay_get(tok):
    entry = _load().get(_h(tok)) if tok else None
    if not entry or entry["exp"] < time.time():
        return None
    try:
        return json.loads(fernet().decrypt(entry["c"].encode()))
    except InvalidToken:
        return None


def stay_forget(tok):
    if not tok:
        return
    AUTO.pop(_h(tok), None)
    with _store_lock:
        d = _load()
        if d.pop(_h(tok), None):
            _save(d)


def stay_forget_account(email):
    """Forget every "stay signed in" of this account, on all devices."""
    with _store_lock:
        d, keep = _load(), {}
        for h, v in d.items():
            try:
                if json.loads(fernet().decrypt(v["c"].encode()))["email"].lower() == email.lower():
                    AUTO.pop(h, None)
                    continue
            except (InvalidToken, ValueError, KeyError):
                pass
            keep[h] = v
        if len(keep) != len(d):
            _save(keep)


def auto_login(bad_sid=None):
    """New browser session from this browser's 'bc_rt' cookie (stored credentials); None if not possible."""
    tok = request.cookies.get("bc_rt")
    creds = stay_get(tok)
    if not creds:
        return None
    h = _h(tok)
    with _login_lock:
        sid = AUTO.get(h)
        if sid in SESS and sid != bad_sid:  # another request already created it
            session["sid"] = sid
            return SESS[sid]
        release(bad_sid)
        try:
            try:
                pool_token(creds["email"])  # the account already has a live Bunny session
            except (AuthError, BunnyError):
                r = bunny_login(creds)
                if not r.ok:
                    print(f"[auth] stay-signed-in login for {who(creds['email'])} refused ({r.status_code}: {reason(r)})", flush=True)
                    return None
                pool_set(creds, token_of(r), stay=True)
        except Exception:
            return None
        AUTO[h] = new_session(creds["email"], stay=True)
    store.touch_activity()
    return SESS[AUTO[h]]


def auth():
    """The signed-in browser session, or None."""
    sid = session.get("sid")
    s = SESS.get(sid)
    now = time.time()
    if s and not s["stay"] and now - s["last"] > IDLE:
        print(f"[auth] {who(s['email'])} signed out after {IDLE // 3600} h unused (no stay signed in)", flush=True)
        release(sid)
        s = None
    if not s:
        s = auto_login(sid)
    if s and now - s["chk"] > 20 * 60:  # now and then check the account still works
        try:
            pool_token(s["email"])
            s["chk"] = now
        except AuthError:
            drop()
            return None
        except BunnyError:
            pass
    if s:
        s["last"] = now
        if now - s.get("sv", 0) > 3600:  # "last" matters by the day (IDLE): saved now and then, not on every request
            s["sv"] = now
            save_sess(session.get("sid"))
    return s


def acting_email():
    """Whose Bunny session a call uses: the signed-in user's; for background work (scheduled alarms, clean-up) any account's."""
    if has_request_context():
        s = auth()
        if s:
            return s["email"]
        if not g.get("svc"):  # only store.master() lets a request without a session (the app answering an alarm) through
            raise AuthError
    for key in list(POOL):
        try:
            pool_token(key)
            return key
        except (AuthError, BunnyError):
            continue
    for entry in list(_load().values()):  # nobody signed in: a stay-signed-in credential reaches the Bunny server
        try:
            creds = json.loads(fernet().decrypt(entry["c"].encode()))
            r = bunny_login(creds)
            if r.ok:
                pool_set(creds, token_of(r), stay=True)
                return creds["email"].lower()
        except Exception:
            continue
    raise AuthError


def api(method, path, **kw):
    email = acting_email()
    headers = kw.pop("headers", {})
    timeout = kw.pop("timeout", 30)
    replay = not hasattr(kw.get("data"), "__next__")  # a streamed body can't be sent twice
    tok = pool_token(email, verify=not replay)  # check right before a big upload starts
    for attempt in (0, 1):
        r = requests.request(method, f"{API}{path}", headers={"Auth-Token": tok, **headers},
                             timeout=timeout, verify=VERIFY, **kw)
        if r.status_code not in (401, 403):
            return r
        r.close()
        tok = pool_token(email, bad=tok)
        if not replay or attempt:
            break
    raise BunnyError("Bunny rejected the request, please try again")


def upload_bytes(name, content):
    boundary = secrets.token_hex(16)
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"; '
            f"filename*=UTF-8''{quote(name)}\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return api("POST", "/api/upload", data=head + content + tail, timeout=(30, 120), headers={
        "File-Size": str(len(content)), "Content-Type": f"multipart/form-data; boundary={boundary}"})


# ---- chat ----
def fail(e):  # error response for a failed Bunny call
    return ("", 401) if isinstance(e, AuthError) else (str(e), 502)


@app.route("/ping")
def ping():
    return ("", 204) if auth() else ("", 401)


@app.route("/gate/setting", methods=["POST"])
def gate_setting():
    if not auth():
        return "", 401
    on = bool((request.get_json(silent=True) or {}).get("on"))
    resp = Response("", 204)
    if on:
        resp.set_cookie("bc_gw", "1", max_age=365 * 86400, httponly=True, samesite="Lax")
    else:
        resp.delete_cookie("bc_gw")
        resp.delete_cookie("bc_gp")
    return resp


# ---- auth ----
@app.route("/login", methods=["GET", "POST"])
def login():
    nxt = request.values.get("next", "")
    if not (nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt and len(nxt) < 300):
        nxt = ""
    if request.method == "POST":
        f = request.form
        creds = {"license": f["license"].strip(), "email": f["email"].strip(), "password": f["password"]}
        try:
            r = bunny_login(creds)
            if r.ok:
                pool_set(creds, token_of(r), stay=bool(f.get("stay")))
                new_session(creds["email"], stay=bool(f.get("stay")))
                try:
                    store.master()  # load / create the chat key before letting the user in
                except Exception as e:
                    drop()
                    raise RuntimeError(f"Chat setup failed: {e}")
                store.touch_activity(True)
                resp = remember(redirect(nxt or "/"), creds)
                stay_forget(request.cookies.get("bc_rt"))
                if f.get("stay"):
                    tok = stay_save(creds)
                    AUTO[_h(tok)] = session["sid"]
                    resp.set_cookie("bc_rt", tok, max_age=STAY_DAYS * 86400, httponly=True, samesite="Lax")
                else:
                    resp.delete_cookie("bc_rt")
                return resp
            print(f"[auth] login for {who(creds['email'])} refused: {reason(r)}", flush=True)
            flash(login_reason(r))
        except Exception as e:
            flash(str(e))
    return page("login.html", "auth", lic=request.form.get("license") or request.cookies.get("bc_lic", ""),
                em=request.form.get("email") or request.cookies.get("bc_em", ""), nxt=nxt)


@app.route("/logout")
def logout():
    drop()
    stay_forget(request.cookies.get("bc_rt"))
    resp = redirect("/login")
    resp.delete_cookie("bc_rt")
    return resp
