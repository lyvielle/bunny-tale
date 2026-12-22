"""Live updates (server-sent events), presence, idle auto-wipe."""
import os, time, json, queue, threading
from collections import OrderedDict
import requests
from flask import request, session, Response
from .config import API, VERIFY, H_FILENAME, AUTOWIPE_HOURS, JANITOR_SECONDS, SSE_MAX_AGE
from .web import app
from .auth import (auth, fail, AuthError, BunnyError, SESS, POOL, pool_token, release, bunny_login, token_of,
                   fernet, _load)
from . import store
from .store import conn, meta_get, master, uid_of, wipe_db, touch_activity, remote_cleanup, _wipe_lock
from .previews import pv_clear


# ---- live updates (server-sent events) ----
SUBS = {}  # queue -> {uid, cid}
PRES = {}  # page id (cid) -> {uid, vis, seen, app}: is that page in front of its user? Kept alive by heartbeats
PRES_TTL = 50  # a visible page sends a heartbeat every 20 s; without one for this long it counts as gone
_slock = threading.Lock()
WIPE_UNTIL = 0.0
RECENT = OrderedDict()  # (uid, client id) -> the message created for it, so a retried send is answered, not repeated
_send_lock = threading.Lock()


def publish(ev):
    with _slock:
        subs = list(SUBS)
    for q in subs:
        try:
            q.put_nowait(ev)
        except queue.Full:  # slow client: dropped, it re-syncs when it reconnects
            with _slock:
                SUBS.pop(q, None)


def pres_set(cid, uid, vis, app=None):
    if not cid:
        return
    with _slock:
        p = PRES.setdefault(cid, {"uid": uid, "vis": False, "seen": 0, "app": False})
        p.update(uid=uid, vis=bool(vis), seen=time.time())
        if app is not None:
            p["app"] = bool(app)


def watching():
    """uid -> what kind of page ("app"/"web") has the chat in front of that user right now."""
    now, out = time.time(), {}
    with _slock:
        for cid, p in list(PRES.items()):
            if now - p["seen"] > 3600:
                PRES.pop(cid, None)
            elif p["vis"] and now - p["seen"] < PRES_TTL:
                out[p["uid"]] = "app" if p["app"] else "web"
    return out


def alive(sid):
    s = SESS.get(sid)
    if not s:
        return False
    s["last"] = time.time()  # an open chat page counts as use
    try:
        pool_token(s["email"])
    except AuthError:
        release(sid)
        return False
    except BunnyError:
        pass
    return True


def autowipe_check():
    if AUTOWIPE_HOURS <= 0:
        return
    with _slock:
        live = bool(SUBS)
    if live:  # somebody has the chat open
        touch_activity(True)
        return
    last = meta_get("activity") or str(int(time.time()))
    if time.time() - int(last) < AUTOWIPE_HOURS * 3600 or meta_get("idle_done") == last:
        return
    with _wipe_lock:
        with conn() as c:
            refs = [r for (r,) in c.execute("SELECT ref FROM media")]
            old = json.loads(meta_get("orphans") or "[]")
            for t in ("media", "hearts", "messages", "nicks", "push", "members"):
                c.execute(f"DELETE FROM {t}")
            c.execute("DELETE FROM meta WHERE k='check'")
            for k, v in (("orphans", json.dumps(old + refs)), ("pending", "1"), ("idle_done", last)):
                c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v.encode()))
        wipe_db()
        pv_clear()
        store._master = None  # the key file goes too: a new one is created at the next login


def janitor_remote():
    if not meta_get("pending"):
        return
    tok = next((p["token"] for p in list(POOL.values())), None)
    if not tok:  # nobody online: use a stay-signed-in credential to reach the Bunny server
        for entry in list(_load().values()):
            try:
                creds = json.loads(fernet().decrypt(entry["c"].encode()))
                r = bunny_login(creds)
                if r.ok:
                    tok = token_of(r)
                    break
            except Exception:
                continue
    if tok:
        remote_cleanup(lambda n: requests.get(f"{API}/api/delete", headers={"Auth-Token": tok, H_FILENAME: n},
                                              timeout=30, verify=VERIFY).status_code)


def janitor():
    while True:
        time.sleep(JANITOR_SECONDS)
        try:
            autowipe_check()
            janitor_remote()
        except Exception:
            pass


@app.route("/events")
def events():
    s = auth()
    if not s:
        return "", 401
    try:
        master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    sid = session.get("sid")
    q = queue.Queue(256)
    cid = request.args.get("cid", "")[:64]
    with _slock:
        if cid:  # a page that reconnects replaces its own earlier (maybe half-dead) stream
            for q0, i0 in list(SUBS.items()):
                if i0["cid"] == cid:
                    SUBS.pop(q0, None)
                    try:
                        q0.put_nowait(None)
                    except queue.Full:
                        pass
        SUBS[q] = {"uid": uid, "cid": cid}
    pres_set(cid, uid, request.args.get("v", "1") == "1", request.args.get("app") == "1")

    def gen():
        born = time.time()
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    ev = q.get(timeout=max(0.5, min(15, SSE_MAX_AGE - (time.time() - born))))
                    if ev is None:
                        return
                    yield f"data: {json.dumps(ev)}\n\n"
                except queue.Empty:
                    with _slock:
                        if q not in SUBS:
                            return
                    if time.time() - born >= SSE_MAX_AGE or not alive(sid):
                        return  # the browser reconnects and re-syncs by itself
                    yield 'data: {"t":"ka"}\n\n'  # a real event, so the page can tell the stream is alive
        finally:
            with _slock:
                SUBS.pop(q, None)

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/presence", methods=["POST"])
def presence():  # heartbeat: is this page in front of the user? (pushes only go to users who are not looking)
    s = auth()
    if not s:
        return "", 401
    j = request.get_json(silent=True) or {}
    try:
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    pres_set(str(j.get("cid", ""))[:64], uid, j.get("visible"), j.get("app") if "app" in j else None)
    return "", 204


# idle auto-wipe watcher (one per process)
if AUTOWIPE_HOURS > 0 and os.environ.get("WERKZEUG_RUN_MAIN") != "false":
    threading.Thread(target=janitor, daemon=True).start()
