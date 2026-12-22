"""The Flask app, page rendering, icons and assets, the fake 502 gate, PWA files."""
import os, json, hashlib, secrets
from itsdangerous import URLSafeTimedSerializer
from flask import Flask, g, request, redirect, get_flashed_messages, render_template, Response


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # icons/ and sounds/ sit next to app.py
app = Flask(__name__)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_NAME"] = "bunnychat_session"  # cookies are shared across ports: don't clash with Interactive
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.permanent_session_lifetime = 90 * 24 * 3600


ICONS = {
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
    "bunny": '<ellipse cx="8.6" cy="6" rx="2.2" ry="4.2"/><ellipse cx="15.4" cy="6" rx="2.2" ry="4.2"/><ellipse cx="12" cy="15" rx="6.5" ry="5.5"/><path d="M9.5 14.5h.01M14.5 14.5h.01"/><path d="M10.8 17.4q1.2 1 2.4 0"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    "pencil": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
    "clip": '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
    "user": '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "down": '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
    "heart": '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>',
    "reply": '<path d="M9 14 4 9l5-5"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
    "sliders": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    "chev": '<path d="m6 9 6 6 6-6"/>',
    "play": '<path d="M7 4.5v15l12-7.5z" fill="currentColor"/>',
    "alarm": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M5 3 2 6M22 6l-3-3"/>',
    "camera": '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    "pin": '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
}
app.jinja_env.globals["logo"] = '<path fill="currentColor" stroke="none" fill-rule="evenodd" d="M128 112C174.39 112 212 142.89 212 181C212 219.11 174.39 250 128 250C81.61 250 44 219.11 44 181C44 142.89 81.61 112 128 112ZM57.92 74C57.92 36.4 75.78 15.72 103.98 5.38L111.5 24.18C99.27 29.94 91.99 36.24 89.25 43.95C105.28 44.6 118.08 57.81 118.08 74C118.08 90.61 104.61 104.08 88 104.08C71.39 104.08 57.92 90.61 57.92 74ZM131.92 74C131.92 36.4 149.78 15.72 177.98 5.38L185.5 24.18C173.27 29.94 165.99 36.24 163.25 43.95C179.28 44.6 192.08 57.81 192.08 74C192.08 90.61 178.61 104.08 162 104.08C145.39 104.08 131.92 90.61 131.92 74ZM96 163C89.37 163 84 169.27 84 177C84 184.73 89.37 191 96 191C102.63 191 108 184.73 108 177C108 169.27 102.63 163 96 163ZM160 163C153.37 163 148 169.27 148 177C148 184.73 153.37 191 160 191C166.63 191 172 184.73 172 177C172 169.27 166.63 163 160 163ZM118.34 199.82Q117.85 198.02 116.23 197.09Q114.61 196.17 112.82 196.66Q111.02 197.15 110.09 198.77Q109.17 200.39 109.66 202.18Q111.24 207.97 117.07 211.14Q121.87 213.75 128 213.75Q134.13 213.75 138.93 211.14Q144.76 207.97 146.34 202.18Q146.83 200.39 145.91 198.77Q144.98 197.15 143.18 196.66Q141.39 196.17 139.77 197.09Q138.15 198.02 137.66 199.82Q136.31 204.75 128 204.75Q119.69 204.75 118.34 199.82Z"/>'  # the Bunny Tale symbol (icons/, 256 grid)
app.jinja_env.globals["I"] = ICONS


def page(tpl, cls="", **ctx):
    return render_template("layout.html", cls=cls, msgs=get_flashed_messages(), iv=ICON_V, body=render_template(tpl, **ctx))


def asset(name):
    with open(os.path.join(HERE, "static", name), encoding="utf-8") as f:
        return f.read()


# the chat script is kept in parts (static/chat/NN-*.js, in name order) that share one scope: served as one file
CHAT_JS = "(()=>{\n" + "\n".join(asset("chat/" + n) for n in sorted(os.listdir(os.path.join(HERE, "static", "chat")))) + "})();\n"
SW_JS, GATE_HTML = asset("sw.js"), asset("gate.html")
CHAT_VER = hashlib.sha1(CHAT_JS.encode()).hexdigest()[:8]


# ---- pwa / static ----
GATE_TTL = 120  # safety net only: the pass is spent by the first page load it unlocks
_gate_ser = URLSafeTimedSerializer(app.secret_key, salt="bunnychat-gate")


def gate_on():
    return request.cookies.get("bc_gw") == "1"


def gate_passed():
    try:
        _gate_ser.loads(request.cookies.get("bc_gp", ""), max_age=GATE_TTL)
        return True
    except Exception:
        return False


def give_pass(resp):
    resp.set_cookie("bc_gp", _gate_ser.dumps(1), max_age=GATE_TTL, httponly=True, samesite="Lax")
    return resp


@app.before_request
def gate():  # optional disguise: pages look like a broken proxy until the secret tap sequence (GATE_HTML)
    if request.method == "GET" and request.path in ("/", "/login") and gate_on():
        if gate_passed():
            g.gate_used = True  # single use: this page load spends the pass
        else:
            return Response(GATE_HTML, status=502, mimetype="text/html", headers={"Cache-Control": "no-store"})


@app.route("/gate/pass", methods=["POST"])
def gate_pass():
    return give_pass(Response("", 204))


@app.after_request
def headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "microphone=(self)")  # voice messages
    if request.path in ("/", "/login"):
        resp.headers.setdefault("Cache-Control", "no-store")  # a reload must always reach the gate
    if getattr(g, "gate_used", False) and resp.status_code == 200:
        resp.delete_cookie("bc_gp")  # one pass = one page load
    return resp


@app.route("/manifest.webmanifest")
def manifest():
    return Response(json.dumps({
        "id": "/", "name": "Bunny Tale", "short_name": "Bunny Tale", "start_url": "/", "scope": "/", "display": "standalone",
        "share_target": {"action": "/share-target", "method": "POST", "enctype": "multipart/form-data",
                         "params": {"title": "title", "text": "text", "url": "url",
                                    "files": [{"name": "files", "accept": ["image/*", "video/*", "audio/*", "application/*", "text/*"]}]}},
        "background_color": "#09090b", "theme_color": "#09090b",
        "icons": [
            {"src": f"/icon-192.png?v={ICON_V}", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": f"/icon-512.png?v={ICON_V}", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": f"/icon-maskable.png?v={ICON_V}", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}),
        mimetype="application/manifest+json", headers={"Cache-Control": "no-cache"})


@app.route("/sw.js")
def sw():
    # the icon address changes with the icons, so notifications (and the worker itself) pick up a new icon
    return Response(SW_JS.replace("'/icon-192.png'", f"'/icon-192.png?v={ICON_V}'"), mimetype="text/javascript", headers={"Cache-Control": "no-cache"})


@app.route("/app.js")
def appjs():
    return Response(CHAT_JS, mimetype="text/javascript", headers={"Cache-Control": "no-cache"})


@app.route("/notification.wav")
def notification_sound():
    if not NOTIF:
        return "", 404
    return Response(NOTIF, mimetype="audio/wav", headers={"Cache-Control": "public, max-age=86400"})


@app.route("/icon-<name>.png")
def icon(name):
    data = {"192": ICON_192, "512": ICON_512, "maskable": ICON_MASK}.get(name)
    if not data:
        return "", 404
    return Response(data, mimetype="image/png", headers={"Cache-Control": "no-cache"})


@app.route("/favicon.ico")
def favicon():
    return Response(FAVICON, mimetype="image/x-icon", headers={"Cache-Control": "no-cache"})


@app.route("/share-target", methods=["POST"])
def share_target():  # normally answered by the service worker; this only catches a share that arrives without it
    return redirect("/", 303)


@app.route("/offline")
def offline():  # rendered without flash messages so the service worker's install fetch can't consume any
    return render_template("layout.html", cls="auth", msgs=[], iv=ICON_V, body=render_template("offline.html"))


# --- PWA icons: plain files in the "icons" folder next to this file ---
ICON_DIR = os.path.join(ROOT, "icons")


def _icon(name):
    try:
        with open(os.path.join(ICON_DIR, name), "rb") as f:
            return f.read()
    except OSError:
        raise RuntimeError(f"Icon file {name} not found in {ICON_DIR}. Copy the 'icons' folder next to app.py (Dockerfile: COPY icons ./icons).")


ICON_192, ICON_512, ICON_MASK, FAVICON = (_icon(n) for n in ("icon-192.png", "icon-512.png", "icon-maskable.png", "favicon.ico"))
ICON_V = hashlib.sha1(ICON_192 + ICON_512 + ICON_MASK + FAVICON).hexdigest()[:8]  # changes whenever the icons change

# --- message sound: sounds/notification.wav next to this file (optional; without it the setting is hidden) ---
try:
    with open(os.path.join(ROOT, "sounds", "notification.wav"), "rb") as f:
        NOTIF = f.read()
except OSError:
    NOTIF = b""
SOUND_URL = f"/notification.wav?v={hashlib.sha1(NOTIF).hexdigest()[:8]}" if NOTIF else None
