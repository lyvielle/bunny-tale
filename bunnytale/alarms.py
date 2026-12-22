"""Alarms: wake a member now, or at a set time (scheduled, yourself included). The Android app gets it via FCM (full
screen); browsers ring only when no app is reachable. Running alarms and schedules are kept in the database (local key):
a restart or redeploy loses none of them. One loop thread drives snoozes, timeouts and schedules."""
import os, time, json, hmac, secrets, threading
from cryptography.exceptions import InvalidTag
from cryptography.fernet import InvalidToken
from flask import request, jsonify
from .web import app
from .auth import auth, fail
from .store import conn, seal, unseal, lseal, lopen, master, uid_of, nick_map, touch_activity
from .live import publish
from .push import PUSHPOOL, push_devices, push_drop, push_one, fcm_on, fcm_send, notify

ALARM_RING = 90  # seconds a device rings before it gives up and reports "timeout"
ALARM_SNOOZE = 5 * 60  # default snooze
SNOOZE_MINS = (5, 10, 30, 60)  # what the alarm screens offer
ALARM_COOLDOWN = 30  # per sender
SCHED_DAYS = 30  # how far ahead an alarm can be scheduled
SCHED_MAX = 20  # pending scheduled alarms per member
SCHED_LATE = 15 * 60  # a schedule missed while the server was down still rings this late, not later
TICK = 5
ALARMS = {}  # alarm id -> {id, tok, frm, frm_name, to, to_name, line, state, ring, via, rang_at, acked, wake}
LAST_ALARM = {}  # sender uid -> time of the last alarm
_alock = threading.Lock()


def members(m):
    """uid -> {"n": name (nickname first), "em": email or None} of everybody who opened the chat."""
    out = {}
    with conn() as c:
        rows = c.execute("SELECT uid, name FROM members").fetchall()
    for uid, blob in rows:
        try:
            v = lopen(blob)
            out[uid] = {"n": v["n"], "em": v["em"]}
        except (InvalidToken, ValueError, KeyError):
            try:  # stored before 2026-12-22 (name only, blanket key): rewritten at the member's next visit
                out[uid] = {"n": unseal(m, bytes(blob)).decode(), "em": None}
            except (InvalidTag, UnicodeDecodeError):
                pass
    for uid, n in nick_map(m).items():
        if uid in out:
            out[uid]["n"] = n
    return out


def member_seen(uid, email, name):  # on every chat page load: who can be woken (and scheduled for)
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO members VALUES(?,?)", (uid, lseal({"em": email.lower(), "n": name})))


def post_system(uid, name, x, what=None):
    """A system line in the chat (alarm sent / scheduled / snoozed / dismissed / timed out), stored like any message."""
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


def save(a):
    with conn() as c:
        if a["state"] == "done":
            c.execute("DELETE FROM alarms WHERE id=?", (a["id"],))
        else:
            c.execute("INSERT OR REPLACE INTO alarms VALUES(?,?)", (a["id"], lseal(a)))


def load():
    with conn() as c:
        for id_, blob in c.execute("SELECT id, v FROM alarms").fetchall():
            try:
                ALARMS[id_] = lopen(blob)
            except (InvalidToken, ValueError):
                c.execute("DELETE FROM alarms WHERE id=?", (id_,))
    if ALARMS:
        print(f"[alarm] {len(ALARMS)} alarm(s) restored", flush=True)


def alarm_pub(a):  # what a browser of the woken user gets
    return {"id": a["id"], "to": a["to"], "from": a["frm_name"], "line": a.get("line"), "ring": a["ring"],
            "left": max(5, int(ALARM_RING - (time.time() - (a["acked"] or a["rang_at"]))))}


def alarm_start(frm, frm_name, to, to_name, line, sched=False):
    """Create an alarm and ring it; None when one is already running for `to`."""
    with _alock:
        if any(a["to"] == to for a in ALARMS.values()):
            return None
        a = {"id": secrets.token_hex(8), "tok": secrets.token_urlsafe(24), "frm": frm, "frm_name": frm_name, "to": to,
             "to_name": to_name, "line": line, "state": "new", "ring": 0, "via": None, "rang_at": 0, "acked": 0, "wake": 0}
        ALARMS[a["id"]] = a
    save(a)
    print(f"[alarm] {a['id'][:6]} {'scheduled alarm ' if sched else ''}sent", flush=True)
    if frm != to:  # your own alarm stays out of the chat
        post_system(frm, frm_name, {"k": "sent", "n": to_name, **({"sc": 1} if sched else {})})
    alarm_ring(a)
    return a


def alarm_ring(a):
    """(Re)start ringing: first send, and again after a snooze."""
    with _alock:
        if a["state"] not in ("new", "snoozed"):
            return
        a.update(state="ringing", ring=a["ring"] + 1, via=None, rang_at=time.time(), acked=0)
        ring = a["ring"]
    save(a)
    PUSHPOOL.submit(alarm_deliver, a, ring)


def alarm_deliver(a, ring):
    own = a["frm"] == a["to"]  # "who" for app versions without "line": "<who> is trying to wake you"
    data = {"type": "alarm", "id": a["id"], "tok": a["tok"], "who": "Your alarm" if own else a["frm_name"],
            "line": a.get("line") or f"{a['frm_name']} is trying to wake you", "ring": ring, "secs": ALARM_RING}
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
    save(a)
    if sent:
        return
    print(f"[alarm] {a['id'][:6]} ring {ring} → browsers (no app reachable)", flush=True)
    publish({"t": "alarm", "a": alarm_pub(a)})
    for eid, _, sub in devs:
        if "fcm" not in sub:
            PUSHPOOL.submit(push_one, eid, sub, "⏰ Alarm", data["line"], {"alarm": a["id"]})


def alarm_watch(a):
    """Server-side safety net: a device that never answers (offline, killed) still ends the alarm."""
    with _alock:
        if a["state"] != "ringing":
            return
        deadline = a["acked"] + ALARM_RING + 30 if a["acked"] else a["rang_at"] + 5 * 60
    if time.time() >= deadline:
        alarm_end(a, "timeout" if a["acked"] else "missed")


def alarm_end(a, action, mins=None):
    mins = mins if mins in SNOOZE_MINS else ALARM_SNOOZE // 60
    with _alock:
        if a["state"] != "ringing":
            return False
        a["state"] = "snoozed" if action == "snooze" else "done"
        a["wake"] = time.time() + mins * 60
        via = a["via"]
        if a["state"] == "done":
            ALARMS.pop(a["id"], None)
    save(a)
    print(f"[alarm] {a['id'][:6]} ring {a['ring']}: {action}", flush=True)
    publish({"t": "alarm_end", "id": a["id"]})
    if via == "app":  # stop it on the woken user's other phones too
        for eid, _, sub in push_devices(a["to"]):
            if "fcm" in sub:
                PUSHPOOL.submit(fcm_send, sub["fcm"], {"type": "alarm_stop", "id": a["id"]}, 600)
    if a["frm"] == a["to"]:
        return True
    x = {"k": action, "by": a["frm_name"]}
    span = "1 hour" if mins == 60 else f"{mins} minutes"
    what = {"snooze": f"snoozed the alarm for {span}", "dismiss": "dismissed the alarm",
            "timeout": "did not react to the alarm", "missed": "could not be reached by the alarm"}[action]
    if action == "snooze":
        x["m"] = mins
    post_system(a["to"], a["to_name"], x, what)
    return True


# ---- scheduled alarms: sched(id, at, v) with v = {frm: email, fn: name, to: [emails]}. Emails, not uids: an auto-wipe
# changes every uid, a schedule days ahead must still find its people ----
def sched_rows():
    with conn() as c:
        rows = c.execute("SELECT id, at, v FROM sched ORDER BY at").fetchall()
    out = []
    for id_, at, blob in rows:
        try:
            out.append((id_, at, lopen(blob)))
        except (InvalidToken, ValueError):
            pass
    return out


def sched_fire(id_, at, v):
    late = time.time() - at
    if late > SCHED_LATE:
        print(f"[alarm] scheduled {id_[:6]} skipped: {int(late // 60)} min late (server was down)", flush=True)
        return
    ms = members(master())
    frm = uid_of(v["frm"])
    frm_name = ms.get(frm, {}).get("n") or v["fn"]
    for em in v["to"]:
        to = uid_of(em)
        to_name = ms.get(to, {}).get("n") or em.split("@")[0]
        line = "Your scheduled alarm" if to == frm else f"{frm_name} set this alarm for you"
        if not alarm_start(frm, frm_name, to, to_name, line, sched=True):
            print(f"[alarm] scheduled {id_[:6]}: an alarm is already ringing for that member, skipped", flush=True)


def tick():
    now = time.time()
    for a in list(ALARMS.values()):
        if a["state"] == "new" or (a["state"] == "snoozed" and now >= a["wake"]):
            alarm_ring(a)
        elif a["state"] == "ringing":
            alarm_watch(a)
    with conn() as c:
        due = c.execute("SELECT 1 FROM sched WHERE at<=? LIMIT 1", (int(now),)).fetchone()
    if not due:
        return
    master()  # first: while the key can't be loaded (Bunny down) the schedules wait in the table
    fired = 0
    for id_, at, v in sched_rows():
        if at > now:
            break
        with conn() as c:
            gone = c.execute("DELETE FROM sched WHERE id=?", (id_,)).rowcount
        if gone:  # exactly one caller fires it
            fired += 1
            sched_fire(id_, at, v)
    if fired:
        publish({"t": "sched"})


def loop():
    while True:
        time.sleep(TICK)
        try:
            tick()
        except Exception as e:
            print(f"[alarm] loop: {type(e).__name__}: {e}", flush=True)


def forget_member(uid, email):
    """Leave chat: their alarms end, their schedules go, they are taken off the others' schedules."""
    with _alock:
        gone = [a for a in ALARMS.values() if a["to"] == uid or a["frm"] == uid]
        for a in gone:
            ALARMS.pop(a["id"], None)
            a["state"] = "done"
    for a in gone:
        save(a)
    with conn() as c:
        for id_, _, v in sched_rows():
            to = [e for e in v["to"] if e != email]
            if v["frm"] == email or not to:
                c.execute("DELETE FROM sched WHERE id=?", (id_,))
            elif to != v["to"]:
                c.execute("UPDATE sched SET v=? WHERE id=?", (lseal({**v, "to": to}), id_))


load()
if os.environ.get("WERKZEUG_RUN_MAIN") != "false":
    threading.Thread(target=loop, daemon=True).start()


# ---- routes ----
@app.route("/alarm/targets")
def alarm_targets():  # everybody who can be woken; "me" marks yourself (only a scheduled alarm can be for you)
    s = auth()
    if not s:
        return "", 401
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    ms = members(m)
    out = [{"u": u, "n": v["n"], **({"me": True} if u == uid else {})} for u, v in ms.items()]
    return jsonify(sorted(out, key=lambda x: (not x.get("me"), x["n"].lower())))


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
    ms = members(m)
    if to == uid or to not in ms:
        return "Unknown member", 400
    with _alock:
        wait = ALARM_COOLDOWN - (time.time() - LAST_ALARM.get(uid, 0))
        if wait > 0:
            return f"Please wait {int(wait) + 1} s before sending another alarm", 429
    frm_name = ms.get(uid, {}).get("n") or s["name"]
    if not alarm_start(uid, frm_name, to, ms[to]["n"], f"{frm_name} is trying to wake you"):
        return f"An alarm for {ms[to]['n']} is already running", 409
    LAST_ALARM[uid] = time.time()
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
        save(a)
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


def sched_list(email, ms):
    """The schedules you made or that are for you, as the page shows them."""
    em_uid = {v["em"]: u for u, v in ms.items() if v["em"]}
    name = lambda e: ms.get(em_uid.get(e), {}).get("n") or e.split("@")[0]
    return [{"id": id_, "at": at * 1000, "mine": v["frm"] == email, "by": name(v["frm"]),
             "to": [{"n": name(e), "me": e == email} for e in v["to"]]}
            for id_, at, v in sched_rows() if v["frm"] == email or email in v["to"]]


@app.route("/alarm/sched", methods=["GET", "POST"])
def alarm_sched():
    s = auth()
    if not s:
        return "", 401
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    ms, email = members(m), s["email"].lower()
    if request.method == "GET":
        return jsonify(sched_list(email, ms))
    j = request.get_json(silent=True) or {}
    at, to = j.get("at"), j.get("to")
    if not isinstance(at, (int, float)) or isinstance(at, bool) or not isinstance(to, list) or not 0 < len(to) <= 20:
        return "Bad request", 400
    at = int(at // 1000)
    if at < time.time() + 5:
        return "Pick a time in the future", 400
    if at > time.time() + SCHED_DAYS * 86400:
        return f"At most {SCHED_DAYS} days ahead", 400
    ems = []
    for u in dict.fromkeys(str(x) for x in to):
        if u == uid:
            ems.append(email)
        elif u in ms and ms[u]["em"]:
            ems.append(ms[u]["em"])
        else:
            return f"{ms.get(u, {}).get('n', 'That member')} has to open Bunny Tale once more first", 400
    if sum(v["frm"] == email for _, _, v in sched_rows()) >= SCHED_MAX:
        return f"You already have {SCHED_MAX} scheduled alarms", 429
    me = ms.get(uid, {}).get("n") or s["name"]
    with conn() as c:
        c.execute("INSERT INTO sched VALUES(?,?,?)", (secrets.token_hex(8), at, lseal({"frm": email, "fn": me, "to": ems})))
    others = [ms[u]["n"] for u in dict.fromkeys(str(x) for x in to) if u != uid]
    if others:  # the people it will wake see it coming
        post_system(uid, me, {"k": "sched", "n": " and ".join(others), "at": at * 1000})
    publish({"t": "sched"})
    return jsonify(sched_list(email, ms))


@app.route("/alarm/sched/cancel", methods=["POST"])
def alarm_sched_cancel():  # your own schedule goes; one that is for you only stops waking you
    s = auth()
    if not s:
        return "", 401
    try:
        m = master()
    except Exception as e:
        return fail(e)
    sid, email = str((request.get_json(silent=True) or {}).get("id", "")), s["email"].lower()
    v = next((v for id_, _, v in sched_rows() if id_ == sid), None)
    if not v or (v["frm"] != email and email not in v["to"]):
        return "This alarm is no longer scheduled", 404
    to = [e for e in v["to"] if e != email]
    with conn() as c:
        if v["frm"] == email or not to:
            c.execute("DELETE FROM sched WHERE id=?", (sid,))
        else:
            c.execute("UPDATE sched SET v=? WHERE id=?", (lseal({**v, "to": to}), sid))
    publish({"t": "sched"})
    return jsonify(sched_list(email, members(m)))
