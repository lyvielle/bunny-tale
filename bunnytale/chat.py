"""The chat page and the message routes."""
import os, re, time, json
from cryptography.exceptions import InvalidTag
from flask import request, session, redirect, Response, jsonify
from .config import MAX_TEXT, MAX_ATT, WIPE_LOCK, H_FILENAME, GIPHY_KEY, GIPHY_RATING, KLIPY_KEY, KLIPY_URL
from .web import app, page, gate_on, SOUND_URL, CHAT_VER
from .auth import auth, api, fail, AuthError, SESS, release, stay_forget_account, who
from .store import conn, seal, unseal, master, uid_of, nick_map, open_row, quote_of, decode_rows, COLS, wipe_db, wipe_checkpoint, touch_activity, _wipe_lock
from . import live
from .live import publish, RECENT, _send_lock, _slock, PRES
from .previews import pv_clear
from .push import PUSHPOOL, notify, vapid, fcm_on
from .alarms import member_seen, forget_member
from .media import KINDS, MEDIA_RE, kind_of


@app.route("/")
def index():
    s = auth()
    if not s:
        return redirect("/login")
    try:
        m = master()
        uid = uid_of(s["email"])
        member_seen(uid, s["email"], s["name"])
        with conn() as c:
            row = c.execute("SELECT mid FROM reads WHERE uid=?", (uid,)).fetchone()
        me = {"uid": uid, "read": row[0] if row else 0, "name": nick_map(m).get(uid) or s["name"], "vapid": vapid()[1], "fcm": fcm_on(), "gate": gate_on(), "sound": SOUND_URL,
              "vis": (KINDS["image"] + " " + KINDS["video"]).split(),  # extensions that can go in a photo / video group
              "gif": {"giphy": {"key": GIPHY_KEY, "rating": GIPHY_RATING} if GIPHY_KEY else None,
                      "klipy": {"key": KLIPY_KEY, "rating": GIPHY_RATING} if KLIPY_KEY else None}}
    except AuthError:
        return redirect("/login")
    except Exception as e:
        return page("err.html", "auth", err=str(e))
    touch_activity()
    return page("chat.html", "chatpg", me=me, ver=CHAT_VER)


@app.route("/messages")
def messages():
    if not auth():
        return "", 401
    limit = 50
    before = request.args.get("before", type=int)
    until = request.args.get("until", type=int)  # with before: everything from this id up to before, in one go (jump to a message)
    try:
        m = master()
    except Exception as e:
        return fail(e)
    with conn() as c:
        if before and until and until < before:
            limit = 1500
            rows = c.execute(f"SELECT {COLS} FROM messages WHERE id<? AND id>=? ORDER BY id DESC LIMIT ?",
                             (before, until, limit + 1)).fetchall()
            low = rows[min(len(rows), limit) - 1][0] if rows else until
            more = c.execute("SELECT 1 FROM messages WHERE id<? LIMIT 1", (low,)).fetchone() is not None
            rows = rows[:limit]
        else:
            if before:
                rows = c.execute(f"SELECT {COLS} FROM messages WHERE id<? ORDER BY id DESC LIMIT ?",
                                 (before, limit + 1)).fetchall()
            else:
                rows = c.execute(f"SELECT {COLS} FROM messages ORDER BY id DESC LIMIT ?", (limit + 1,)).fetchall()
            more = len(rows) > limit
            rows = rows[:limit]
    out = decode_rows(m, rows, nick_map(m))
    out.reverse()
    return jsonify({"msgs": out, "more": more, "lock": max(0.0, round(live.WIPE_UNTIL - time.time(), 1))})


@app.route("/send", methods=["POST"])
def send():
    s = auth()
    if not s:
        return "", 401
    if time.time() < live.WIPE_UNTIL:
        return "The chat was just wiped, please wait a moment", 423
    j = request.get_json(silent=True) or {}
    text = str(j.get("text") or "").strip()
    if len(text) > MAX_TEXT:
        return f"Message too long (max {MAX_TEXT} characters)", 400
    atts, seen = [], set()
    for a in (j.get("media") or [])[:MAX_ATT]:
        ref = str(a.get("ref", "")) if isinstance(a, dict) else ""
        if not MEDIA_RE.match(ref) or ref in seen:
            return "Invalid attachment", 400
        seen.add(ref)
        name = re.sub(r"[\x00-\x1f]", "", str(a.get("name") or ref))[:120]
        size = a.get("size") if isinstance(a.get("size"), int) else 0
        atts.append({"r": ref, "n": name, "z": size, "k": kind_of(ref)})
    gif, g = None, j.get("gif")
    if g is not None:  # a GIF picked from GIPHY or Klipy: only a reference and the size are kept, the picture is loaded by the browsers
        if not isinstance(g, dict) or not isinstance(g.get("id"), str):
            return "Invalid GIF", 400
        prov = g.get("p") or "giphy"
        dim = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 2000 else 200
        gif = {"id": g["id"], "w": dim(g.get("w")), "h": dim(g.get("h")),
               "t": re.sub(r"[\x00-\x1f]", "", str(g.get("t") or ""))[:100]}
        if prov == "giphy" and GIPHY_KEY and re.fullmatch(r"[A-Za-z0-9]{5,32}", g["id"]):
            pass
        elif (prov == "klipy" and KLIPY_KEY and re.fullmatch(r"[A-Za-z0-9_\-]{3,160}", g["id"])
              and all(isinstance(g.get(k), str) and KLIPY_URL.fullmatch(g[k]) for k in ("u", "f"))):
            gif.update(p="klipy", u=g["u"], f=g["f"])
        else:
            return "Invalid GIF", 400
    if not text and not atts and not gif:
        return "Empty message", 400
    rid = j.get("reply")
    if rid is not None and (not isinstance(rid, int) or isinstance(rid, bool)):
        return "Bad request", 400
    cid = j.get("cid")  # client-made id of a queued message: a retry after a lost answer must not post it twice
    cid = cid if isinstance(cid, str) and re.fullmatch(r"[A-Za-z0-9_\-]{8,40}", cid) else None
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    nk = nick_map(m)
    name = nk.get(uid) or s["name"]
    payload = {"s": name, "t": text, "a": atts}
    if gif:
        payload["g"] = gif
    if j.get("grp") is True and sum(a["k"] in ("image", "video") for a in atts) > 1:  # shown as one swipeable group
        payload["gr"] = 1
    with _send_lock:
        if cid and (uid, cid) in RECENT:
            return jsonify(RECENT[(uid, cid)])
        if rid:
            with conn() as c:
                if not c.execute("SELECT 1 FROM messages WHERE id=?", (rid,)).fetchone():
                    return "The message you replied to was deleted", 409
            payload["r"] = rid
        mk = os.urandom(32)  # this message's own key; it lives only in this row
        ts = int(time.time() * 1000)
        with conn() as c:
            for a in atts:
                if c.execute("SELECT 1 FROM media WHERE ref=?", (a["r"],)).fetchone():
                    return "Attachment already used", 400
            cur = c.execute("INSERT INTO messages(ts,uid,mkey,body) VALUES(?,?,?,?)",
                            (ts, uid, seal(m, mk), seal(m, seal(mk, json.dumps(payload).encode()))))
            mid = cur.lastrowid
            c.executemany("INSERT INTO media VALUES(?,?)", [(a["r"], mid) for a in atts])
        ev = {"id": mid, "ts": ts, "u": uid, "s": name, "t": text, "a": atts, "h": [], "g": gif, "gr": payload.get("gr")}
        if rid:
            ev["q"] = quote_of(m, rid, nk)
        if cid:
            ev["c"] = cid
            RECENT[(uid, cid)] = ev
            while len(RECENT) > 500:
                RECENT.popitem(last=False)
    touch_activity()
    publish({"t": "msg", "m": ev})
    PUSHPOOL.submit(notify, uid, name, atts, text, bool(gif))
    return jsonify(ev)


@app.route("/edit", methods=["POST"])
def edit():  # change the text of your own message (the same message key is kept, the body is re-sealed)
    s = auth()
    if not s:
        return "", 401
    j = request.get_json(silent=True) or {}
    mid, text = j.get("id"), str(j.get("text") or "").strip()
    if not isinstance(mid, int) or isinstance(mid, bool):
        return "Bad request", 400
    if len(text) > MAX_TEXT:
        return f"Message too long (max {MAX_TEXT} characters)", 400
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:
        row = c.execute(f"SELECT {COLS} FROM messages WHERE id=?", (mid,)).fetchone()
        if not row:
            return "Message not found", 404
        if row[2] != uid:
            return "You can only edit your own messages", 403
        try:
            mk = unseal(m, bytes(row[3]))
            p = json.loads(unseal(mk, unseal(m, bytes(row[4]))))
        except (InvalidTag, ValueError):
            return "Message could not be read", 500
        if p.get("x"):
            return "This message cannot be edited", 400
        if not text and not p.get("a") and not p.get("g"):
            return "Empty message", 400
        if text == p.get("t", ""):
            return jsonify({"id": mid, "x": text, "e": p.get("e")})
        e = int(time.time() * 1000)
        p["t"], p["e"] = text, e
        c.execute("UPDATE messages SET body=? WHERE id=?", (seal(m, seal(mk, json.dumps(p).encode())), mid))
    wipe_checkpoint()  # the old ciphertext is zeroed (secure_delete) and gone from the WAL
    touch_activity()
    publish({"t": "edit", "id": mid, "x": text, "e": e})
    return jsonify({"id": mid, "x": text, "e": e})


@app.route("/search")
def search():  # substring search over message text and attachment names; the server can read the messages, so it does it
    if not auth():
        return "", 401
    q = (request.args.get("q") or "").strip().casefold()
    if len(q) < 2 or len(q) > 100:
        return jsonify({"res": [], "more": False})
    before = request.args.get("before", type=int)
    try:
        m = master()
    except Exception as e:
        return fail(e)
    nk, out, more = nick_map(m), [], False
    with conn() as c:
        cur = (c.execute(f"SELECT {COLS} FROM messages WHERE id<? ORDER BY id DESC", (before,)) if before
               else c.execute(f"SELECT {COLS} FROM messages ORDER BY id DESC"))
        for row in cur:
            x = open_row(m, row, nk)
            if not x:
                continue
            names = [a.get("n", "") for a in x["a"]] + [(x.get("g") or {}).get("t", "")]
            t = x["t"]
            i = t.casefold().find(q)
            if i < 0 and not any(q in n.casefold() for n in names):
                continue
            if len(out) == 30:
                more = True
                break
            if i >= 0:
                snip = ("…" if i > 40 else "") + t[max(0, i - 40):i + len(q) + 80].replace("\n", " ") + ("…" if len(t) > i + len(q) + 80 else "")
            else:
                snip = next((n for n in names if q in n.casefold()), "")
            a0 = x["a"][0] if x["a"] else {}
            out.append({"id": x["id"], "ts": x["ts"], "u": x["u"], "s": x["s"], "t": snip,
                        "k": a0.get("k", "") or ("gif" if x.get("g") else "")})
    return jsonify({"res": out, "more": more})


@app.route("/heart", methods=["POST"])
def heart():
    s = auth()
    if not s:
        return "", 401
    mid = (request.get_json(silent=True) or {}).get("id")
    if not isinstance(mid, int):
        return "Bad request", 400
    try:
        master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:
        if not c.execute("SELECT 1 FROM messages WHERE id=?", (mid,)).fetchone():
            return "Message not found", 404
        if c.execute("SELECT 1 FROM hearts WHERE msg_id=? AND uid=?", (mid, uid)).fetchone():
            c.execute("DELETE FROM hearts WHERE msg_id=? AND uid=?", (mid, uid))
        else:
            c.execute("INSERT INTO hearts VALUES(?,?)", (mid, uid))
        h = [u for (u,) in c.execute("SELECT uid FROM hearts WHERE msg_id=? ORDER BY rowid", (mid,))]
    publish({"t": "heart", "id": mid, "h": h})
    return jsonify({"id": mid, "h": h})


@app.route("/delete", methods=["POST"])
def delete():
    s = auth()
    if not s:
        return "", 401
    mid = (request.get_json(silent=True) or {}).get("id")
    if not isinstance(mid, int):
        return "Bad request", 400
    try:
        master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:
        row = c.execute("SELECT uid FROM messages WHERE id=?", (mid,)).fetchone()
        if not row:
            return "Message not found", 404
        if row[0] != uid:
            return "You can only delete your own messages", 403
        refs = [r for (r,) in c.execute("SELECT ref FROM media WHERE msg_id=?", (mid,))]
        c.execute("DELETE FROM media WHERE msg_id=?", (mid,))
        c.execute("DELETE FROM hearts WHERE msg_id=?", (mid,))
        pinned = c.execute("DELETE FROM pins WHERE msg_id=?", (mid,)).rowcount
        c.execute("DELETE FROM messages WHERE id=?", (mid,))  # the message and its key go together
    wipe_checkpoint()
    for ref in refs:
        try:
            api("GET", "/api/delete", headers={H_FILENAME: ref})
        except Exception:
            pass
    publish({"t": "del", "id": mid})
    if pinned:
        publish({"t": "pins"})
    return "", 200


@app.route("/nick", methods=["POST"])
def set_nick():
    s = auth()
    if not s:
        return "", 401
    nick = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", "", str((request.get_json(silent=True) or {}).get("nick") or ""))).strip()
    if len(nick) > 24:
        return "Nickname is too long (max 24 characters)", 400
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:
        if nick:
            taken = {v.casefold() for k, v in nick_map(m).items() if k != uid}
            if nick.casefold() in taken:
                return "That nickname is already taken", 409
            c.execute("INSERT OR REPLACE INTO nicks VALUES(?,?)", (uid, seal(m, nick.encode())))
        else:
            c.execute("DELETE FROM nicks WHERE uid=?", (uid,))
    name = nick or s["name"]
    publish({"t": "nick", "u": uid, "s": name})
    return jsonify({"name": name})


@app.route("/wipe", methods=["POST"])
def wipe():
    if not auth():
        return "", 401
    try:
        master()
    except Exception as e:
        return fail(e)
    with _wipe_lock:
        live.WIPE_UNTIL = time.time() + WIPE_LOCK  # nobody can write for a few seconds
        with conn() as c:
            refs = [r for (r,) in c.execute("SELECT ref FROM media")]
            c.execute("DELETE FROM media")
            c.execute("DELETE FROM hearts")
            c.execute("DELETE FROM pins")
            c.execute("DELETE FROM reads")
            c.execute("DELETE FROM messages")  # every message key goes with its row
        RECENT.clear()
        wipe_db()
        pv_clear()
    publish({"t": "wipe", "lock": WIPE_LOCK})
    for ref in refs:
        try:
            api("GET", "/api/delete", headers={H_FILENAME: ref})
        except Exception:
            pass
    return "", 200


@app.route("/leave", methods=["POST"])
def leave():
    """Sign out and leave the chat: no longer a member (alarm list), no devices, no nickname. Messages stay."""
    s = auth()
    if not s:
        return "", 401
    try:
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:
        for t in ("members", "push", "nicks", "reads"):
            c.execute(f"DELETE FROM {t} WHERE uid=?", (uid,))
    forget_member(uid, s["email"].lower())
    with _slock:
        for k in [k for k, p in PRES.items() if p["uid"] == uid]:
            PRES.pop(k)
    print(f"[auth] {who(s['email'])} left the chat", flush=True)
    email = s["email"]
    for sid in [k for k, v in SESS.items() if v["email"] == email]:  # every device of this account is signed out
        release(sid)
    session.pop("sid", None)
    stay_forget_account(email)
    resp = Response("", 204)
    resp.delete_cookie("bc_rt")
    return resp


# ---- read position (per member, for the "New messages" line on every device) and pinned messages ----
@app.route("/read", methods=["POST"])
def read():
    s = auth()
    if not s:
        return "", 401
    mid = (request.get_json(silent=True) or {}).get("id")
    if not isinstance(mid, int) or isinstance(mid, bool) or mid < 0:
        return "Bad request", 400
    try:
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    with conn() as c:  # only forward: an older page left open can't move it back
        c.execute("INSERT INTO reads VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET mid=max(mid, excluded.mid)", (uid, mid))
    return "", 204


def pin_list(m):
    nk = nick_map(m)
    with conn() as c:
        ids = [i for (i,) in c.execute("SELECT msg_id FROM pins ORDER BY ts DESC")]
    return [q for q in (quote_of(m, i, nk) for i in ids) if not q.get("gone")]


@app.route("/pins", methods=["GET", "POST"])
def pins():  # GET: pinned messages, newest pin first. POST {id}: pin or unpin a message (anyone can)
    s = auth()
    if not s:
        return "", 401
    try:
        m = master()
        uid = uid_of(s["email"])
    except Exception as e:
        return fail(e)
    if request.method == "POST":
        mid = (request.get_json(silent=True) or {}).get("id")
        if not isinstance(mid, int) or isinstance(mid, bool):
            return "Bad request", 400
        with conn() as c:
            if not c.execute("SELECT 1 FROM messages WHERE id=?", (mid,)).fetchone():
                return "Message not found", 404
            if not c.execute("DELETE FROM pins WHERE msg_id=?", (mid,)).rowcount:
                c.execute("INSERT INTO pins VALUES(?,?,?)", (mid, uid, int(time.time() * 1000)))
        touch_activity()
        publish({"t": "pins"})
    return jsonify(pin_list(m))
