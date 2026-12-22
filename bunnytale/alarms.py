"""Alarms: wake another member. The Android app gets it via FCM (full screen); browsers only when no app is registered."""
import os, time, json, hmac, secrets, threading
from cryptography.exceptions import InvalidTag
from flask import request, jsonify
from .web import app
from .auth import auth, fail
from .store import conn, seal, unseal, master, uid_of, nick_map, touch_activity
from .live import publish
from .push import PUSHPOOL, push_devices, push_drop, push_one, fcm_on, fcm_send, notify


# ---- alarms: wake another member. The Android app gets it via FCM (full screen); browsers only when no app is registered ----
ALARM_RING = 90  # seconds a device rings before it gives up and reports "timeout"
ALARM_SNOOZE = 5 * 60  # default snooze
SNOOZE_MINS = (5, 10, 30, 60)  # what the alarm screens offer
ALARM_COOLDOWN = 30  # per sender
ALARMS = {}  # alarm id -> {id, tok, frm, frm_name, to, to_name, state, ring, via, rang_at, acked}
LAST_ALARM = {}  # sender uid -> time of the last alarm
_alock = threading.Lock()


def member_names(m):
    """uid -> display name of everybody who opened the chat since the last auto-wipe (nickname first)."""
    out = {}
    with conn() as c:
        for uid, blob in c.execute("SELECT uid, name FROM members"):
            try:
                out[uid] = unseal(m, bytes(blob)).decode()
            except (InvalidTag, UnicodeDecodeError):
                pass
    out.update(nick_map(m))
    return out


def post_system(uid, name, x, what=None):
    """A system line in the chat (alarm sent / snoozed / dismissed / timed out), stored like any message."""
    try:
        m = master()
        mk, ts = os.urandom(32), int(time.time() * 1000)
        payload = {"s": name, "t": "", "a": [], "x": x}
        with conn() as c:
            mid = c.execute("INSERT INTO messages(ts,uid,mkey,body) VALUES(?,?,?,?)",
                            (ts, uid, seal(m, mk), seal(m, seal(mk, json.dumps(payload).encode())))).lastrowid
    except Exception as e:
        print(f"[alarm] could not post to the chat: {type(e).__name__}: {e}", flush=True)
        return
    touch_activity()
    publish({"t": "msg", "m": {"id": mid, "ts": ts, "u": uid, "s": name, "t": "", "a": [], "h": [], "x": x}})
    if what:
        PUSHPOOL.submit(notify, uid, name, [], "", what=what)


def alarm_pub(a):  # what a browser of the woken user gets
    return {"id": a["id"], "to": a["to"], "from": a["frm_name"], "ring": a["ring"],
            "left": max(5, int(ALARM_RING - (time.time() - (a["acked"] or a["rang_at"]))))}


def alarm_ring(a):
    """(Re)start ringing: first send, and again after a snooze."""
    with _alock:
        if a["state"] not in ("new", "snoozed"):
            return
        a.update(state="ringing", ring=a["ring"] + 1, via=None, rang_at=time.time(), acked=0)
        ring = a["ring"]
    PUSHPOOL.submit(alarm_deliver, a, ring)
    threading.Timer(15, alarm_watch, (a, ring)).start()


def alarm_deliver(a, ring):
    data = {"type": "alarm", "id": a["id"], "tok": a["tok"], "who": a["frm_name"], "ring": ring, "secs": ALARM_RING}
    sent = 0
    devs = push_devices(a["to"])
    if fcm_on():
        for eid, _, sub in devs:
            if "fcm" in sub:
                st = fcm_send(sub["fcm"], data, ttl=ALARM_RING)
                print(f"[alarm] {a['id'][:6]} ring {ring} → app {eid[:8]}: FCM status {st}", flush=True)
                if st == 200:
                    sent += 1
                elif st == 404:
                    push_drop(eid)
    with _alock:
        if a["ring"] != ring or a["state"] != "ringing":
            return
        a["via"] = "app" if sent else "web"  # the app has priority: browsers stay quiet while an app rings
    if sent:
        return
    print(f"[alarm] {a['id'][:6]} ring {ring} → browsers (no app reachable)", flush=True)
    publish({"t": "alarm", "a": alarm_pub(a)})
    for eid, _, sub in devs:
        if "fcm" not in sub:
            PUSHPOOL.submit(push_one, eid, sub, "⏰ Alarm", f"{a['frm_name']} is trying to wake you", {"alarm": a["id"]})


def alarm_watch(a, ring):
    """Server-side safety net: a device that never answers (offline, killed) still ends the alarm."""
    with _alock:
        if a["state"] != "ringing" or a["ring"] != ring:
            return
        deadline = a["acked"] + ALARM_RING + 30 if a["acked"] else a["rang_at"] + 5 * 60
    if time.time() < deadline:
        threading.Timer(min(15, max(1, deadline - time.time())), alarm_watch, (a, ring)).start()
        return
    alarm_end(a, "timeout" if a["acked"] else "missed")


def alarm_end(a, action, mins=None):
    with _alock:
        if a["state"] != "ringing":
            return False
        a["state"] = "snoozed" if action == "snooze" else "done"
        via = a["via"]
        if a["state"] == "done":
            ALARMS.pop(a["id"], None)
    print(f"[alarm] {a['id'][:6]} ring {a['ring']}: {action}", flush=True)
    publish({"t": "alarm_end", "id": a["id"]})
    if via == "app":  # stop it on the woken user's other phones too
        for eid, _, sub in push_devices(a["to"]):
            if "fcm" in sub:
                PUSHPOOL.submit(fcm_send, sub["fcm"], {"type": "alarm_stop", "id": a["id"]}, 600)
    x = {"k": action, "by": a["frm_name"]}
    mins = mins if mins in SNOOZE_MINS else ALARM_SNOOZE // 60
    span = "1 hour" if mins == 60 else f"{mins} minutes"
    what = {"snooze": f"snoozed the alarm for {span}", "dismiss": "dismissed the alarm",
            "timeout": "did not react to the alarm", "missed": "could not be reached by the alarm"}[action]
    if action == "snooze":
        x["m"] = mins
        threading.Timer(mins * 60, alarm_ring, (a,)).start()
    post_system(a["to"], a["to_name"], x, what)
    return True


# ---- alarms ----
@app.route("/alarm/targets")
def alarm_targets():
    s = auth()
    if not s:
        return "", 401
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    names = member_names(m)
    return jsonify(sorted(({"u": u, "n": n} for u, n in names.items() if u != uid), key=lambda x: x["n"].lower()))


@app.route("/alarm/send", methods=["POST"])
def alarm_send():
    s = auth()
    if not s:
        return "", 401
    to = str((request.get_json(silent=True) or {}).get("to", ""))
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    names = member_names(m)
    if to == uid or to not in names:
        return "Unknown member", 400
    with _alock:
        wait = ALARM_COOLDOWN - (time.time() - LAST_ALARM.get(uid, 0))
        if wait > 0:
            return f"Please wait {int(wait) + 1} s before sending another alarm", 429
        if any(a["to"] == to for a in ALARMS.values()):
            return f"An alarm for {names[to]} is already running", 409
        LAST_ALARM[uid] = time.time()
        a = {"id": secrets.token_hex(8), "tok": secrets.token_urlsafe(24), "frm": uid, "frm_name": names.get(uid) or s["name"],
             "to": to, "to_name": names[to], "state": "new", "ring": 0, "via": None, "rang_at": 0, "acked": 0}
        ALARMS[a["id"]] = a
    print(f"[alarm] {a['id'][:6]} sent", flush=True)
    post_system(uid, a["frm_name"], {"k": "sent", "n": a["to_name"]})
    alarm_ring(a)
    return jsonify({"ok": True, "cool": ALARM_COOLDOWN})


@app.route("/alarm/respond", methods=["POST"])
def alarm_respond():  # from a browser (session) or the Android app (the alarm's own token, no cookies needed)
    j = request.get_json(silent=True) or {}
    act, a = j.get("action"), ALARMS.get(str(j.get("id", "")))
    if act not in ("ring", "snooze", "dismiss", "timeout"):
        return "Bad request", 400
    if not a:
        return "This alarm is over", 410
    if not hmac.compare_digest(str(j.get("tok", "")), a["tok"]):
        s = auth()
        try:
            if not s or uid_of(s["email"]) != a["to"]:
                return "", 403
        except Exception as e:
            return fail(e)
    ring = j.get("ring")
    if a["state"] != "ringing" or (ring is not None and str(ring) != str(a["ring"])):
        return "This alarm is over", 410
    if act == "ring":
        a["acked"] = a["acked"] or time.time()
        print(f"[alarm] {a['id'][:6]} ring {a['ring']}: ringing on a device", flush=True)
        return "", 204
    mins = j.get("mins") if isinstance(j.get("mins"), int) and not isinstance(j.get("mins"), bool) else None
    return ("", 204) if alarm_end(a, act, mins) else ("This alarm is over", 410)


@app.route("/alarm/active")
def alarm_active():  # a browser that (re)connects picks up an alarm that is ringing for it
    s = auth()
    if not s:
        return "", 401
    try:
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    a = next((a for a in list(ALARMS.values()) if a["to"] == uid and a["state"] == "ringing" and a["via"] == "web"), None)
    return jsonify(alarm_pub(a) if a else None)
