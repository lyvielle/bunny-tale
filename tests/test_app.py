"""Smoke tests: the server starts, every page renders, every script parses, and the chat loads in a real browser
without errors. Run: python -m unittest discover -s tests   (needs requirements.txt, node; Chrome for the browser test)

No Bunny server is needed: BUNNY_API points nowhere, the master key is set directly and the session is made in memory.
"""
import os, re, sys, json, shutil, secrets, subprocess, tempfile, threading, time, unittest, logging

TMP = tempfile.mkdtemp(prefix="bunnytale-test-")
os.environ.update(DATA_DIR=TMP, HWID_SALT="test", SECRET_KEY="test", AUTOWIPE_HOURS="0",
                  BUNNY_API="http://127.0.0.1:9", FCM_SERVICE_ACCOUNT="")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bunnytale import app as APP, auth as AU, store as ST, alarms as AL  # noqa: E402

logging.getLogger("werkzeug").setLevel(logging.ERROR)  # no request log in the output
ST._master = os.urandom(32)  # instead of the key file on Bunny
ST.check_db(ST._master)
EMAIL = "tester@example.com"
CHROME = os.environ.get("CHROME") or next(filter(None, map(shutil.which, (
    "google-chrome-stable", "google-chrome", "chromium", "chromium-browser"))), None)


def new_sid(email=EMAIL):
    sid = secrets.token_hex(16)
    now = time.time()
    AU.SESS[sid] = {"email": email, "name": email.split("@")[0], "last": now, "chk": now, "stay": True}
    return sid


def client(sid=None, gate=False):
    c = APP.test_client()
    if sid:
        with c.session_transaction() as s:
            s["sid"] = sid
    if gate:
        c.set_cookie("bc_gw", "1")
    return c


def pics(n):  # attachment references as the upload route makes them (the files themselves are not needed)
    return [{"ref": f"bc-{secrets.token_hex(12)}.jpg", "name": f"p{i}.jpg", "size": 1} for i in range(n)]


def inline_scripts(html):
    return [s for a, s in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S) if "src=" not in a and s.strip()]


def node_check(test, name, js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", dir=TMP, delete=False) as f:
        f.write(js)
    r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
    test.assertEqual(r.returncode, 0, f"{name} does not parse:\n{r.stderr}")


class Pages(unittest.TestCase):
    def test_signed_out(self):
        c = client()
        self.assertEqual(c.get("/").status_code, 302)
        for u in ("/login", "/offline", "/manifest.webmanifest", "/sw.js", "/app.js", "/icon-192.png", "/favicon.ico"):
            self.assertEqual(c.get(u).status_code, 200, u)

    def test_chat_page(self):
        r = client(new_sid()).get("/")
        self.assertEqual(r.status_code, 200)
        me = json.loads(re.search(r"window\.ME=(\{.*?\});window\.IC", r.text).group(1))
        self.assertEqual(me["uid"], ST.uid_of(EMAIL))

    def test_gate_page(self):
        r = client(new_sid(), gate=True).get("/")
        self.assertEqual(r.status_code, 502)
        self.assertIn("Bad Gateway", r.text)

    def test_send_and_read(self):
        c = client(new_sid())
        self.assertEqual(c.post("/send", json={"text": "hello from the tests"}).status_code, 200)
        self.assertIn("hello from the tests", [m.get("t") for m in c.get("/messages").get_json()["msgs"]])

    def test_photo_group(self):
        c = client(new_sid())
        g = c.post("/send", json={"text": "grouped", "media": pics(3), "grp": True}).get_json()
        one = c.post("/send", json={"text": "one photo", "media": pics(1), "grp": True}).get_json()
        plain = c.post("/send", json={"text": "separate", "media": pics(2)}).get_json()
        self.assertEqual((g["gr"], one["gr"], plain["gr"]), (1, None, None))
        self.assertEqual({m["id"]: m.get("gr") for m in c.get("/messages").get_json()["msgs"]}[g["id"]], 1)
        mixed = pics(1) + [{"ref": f"bc-{secrets.token_hex(12)}.mp4", "name": "v.mp4", "size": 1}]
        self.assertEqual(c.post("/send", json={"media": mixed, "grp": True}).get_json()["gr"], 1)
        files = pics(1) + [{"ref": f"bc-{secrets.token_hex(12)}.pdf", "name": "a.pdf", "size": 1}]
        self.assertIsNone(c.post("/send", json={"media": files, "grp": True}).get_json()["gr"])


class Features(unittest.TestCase):
    def test_sessions_survive_restart(self):
        with APP.test_request_context():
            sid = AU.new_session("stay@example.com", stay=True)
            other = AU.new_session("brief@example.com")
        AU.pool_set({"license": "L", "email": "stay@example.com", "password": "pw"}, "tok1", stay=True)
        AU.pool_set({"license": "L", "email": "brief@example.com", "password": "pw"}, "tok2")
        AU.SESS.clear(); AU.POOL.clear()  # what a restart loses
        AU.load_sessions()
        self.assertEqual(AU.SESS[sid]["email"], "stay@example.com")
        self.assertIn(other, AU.SESS)
        self.assertEqual(AU.POOL["stay@example.com"]["creds"]["password"], "pw")
        self.assertIsNone(AU.POOL["brief@example.com"]["creds"], "a password without stay signed in must not be stored")
        with APP.test_request_context():
            AU.release(sid)
        AU.SESS.clear(); AU.load_sessions()
        self.assertNotIn(sid, AU.SESS)

    def test_devices_and_members_survive_new_key(self):
        c = client(new_sid())
        c.get("/")  # registers the member
        ep = "https://fcm.googleapis.com/fcm/send/" + secrets.token_hex(8)
        self.assertEqual(c.post("/push/subscribe", json={"endpoint": ep, "keys": {"p256dh": "x", "auth": "y"}}).status_code, 204)
        old = ST._master
        try:
            ST._master = os.urandom(32)  # what an auto-wipe does to the blanket key
            ST.rekey()
            uid = ST.uid_of(EMAIL)
            self.assertIn(ep, [d[2].get("endpoint") for d in __import__("bunnytale.push").push.push_devices(uid)])
            self.assertIn(uid, AL.members(ST._master))
        finally:
            ST._master = old
            ST.rekey()
            c.post("/push/unsubscribe", json={"endpoint": ep})  # later tests must not push to it

    def test_read_position(self):
        c = client(new_sid())
        for i in (7, 3):
            self.assertEqual(c.post("/read", json={"id": i}).status_code, 204)
        me = json.loads(re.search(r"window\.ME=(\{.*?\});window\.IC", c.get("/").text).group(1))
        self.assertEqual(me["read"], 7, "the read position only moves forward")

    def test_pins(self):
        c = client(new_sid())
        mid = c.post("/send", json={"text": "pin me"}).get_json()["id"]
        self.assertIn(mid, [p["id"] for p in c.post("/pins", json={"id": mid}).get_json()])
        self.assertNotIn(mid, [p["id"] for p in c.post("/pins", json={"id": mid}).get_json()])
        c.post("/pins", json={"id": mid})
        c.post("/delete", json={"id": mid})
        self.assertNotIn(mid, [p["id"] for p in c.get("/pins").get_json()], "a deleted message stays pinned")

    def test_scheduled_alarms(self):
        me, other = client(new_sid()), client(new_sid("partner@example.com"))
        me.get("/"); other.get("/")
        ts = me.get("/alarm/targets").get_json()
        mine = next(t["u"] for t in ts if t.get("me"))
        theirs = next(t["u"] for t in ts if not t.get("me"))
        soon = int(time.time() * 1000) + 60_000
        self.assertEqual(me.post("/alarm/sched", json={"at": soon - 120_000, "to": [mine]}).status_code, 400)
        lst = me.post("/alarm/sched", json={"at": soon, "to": [mine, theirs]}).get_json()
        self.assertEqual(len(lst), 1)
        self.assertEqual([t["me"] for t in other.get("/alarm/sched").get_json()[0]["to"]], [False, True])
        self.assertEqual(other.post("/alarm/sched/cancel", json={"id": lst[0]["id"]}).get_json(), [], "a target leaves it")
        self.assertEqual(len(me.get("/alarm/sched").get_json()[0]["to"]), 1)
        with ST.conn() as db:
            db.execute("UPDATE sched SET at=?", (int(time.time()) - 1,))
        AL.tick()
        a = next(a for a in AL.ALARMS.values() if a["to"] == mine)
        self.assertEqual(a["line"], "Your scheduled alarm")
        self.assertEqual(me.get("/alarm/sched").get_json(), [])
        AL.ALARMS.clear(); AL.load()  # a restart
        self.assertEqual(AL.ALARMS[a["id"]]["state"], "ringing")
        self.assertEqual(me.post("/alarm/respond", json={"id": a["id"], "action": "snooze", "mins": 5}).status_code, 204)
        AL.ALARMS.clear(); AL.load()
        self.assertEqual(AL.ALARMS[a["id"]]["state"], "snoozed")
        AL.ALARMS[a["id"]]["wake"] = 0
        AL.tick()
        self.assertEqual(AL.ALARMS[a["id"]]["state"], "ringing", "a snooze must ring again after a restart")
        me.post("/alarm/respond", json={"id": a["id"], "action": "dismiss"})
        self.assertNotIn(a["id"], AL.ALARMS)
        AL.ALARMS.clear(); AL.load()
        self.assertNotIn(a["id"], AL.ALARMS)


class Media(unittest.TestCase):
    def test_download_keeps_name_and_type(self):
        from unittest import mock
        from bunnytale import media as M
        c = client(new_sid())
        ref = f"bc-{secrets.token_hex(12)}.apk"
        c.post("/send", json={"media": [{"ref": ref, "name": "Bunny Tale 14.apk", "size": 3}]})
        up = mock.Mock(ok=True, headers={"Content-Length": "3"})
        up.iter_content.return_value = [b"abc"]
        with mock.patch.object(M, "api", return_value=up):
            r = c.get(f"/media/{ref}?dl=1&n=Bunny%20Tale%2014.apk")
        self.assertEqual(r.data, b"abc")
        self.assertEqual(r.mimetype, "application/vnd.android.package-archive", "an .apk saved as .bin on Android")
        self.assertIn('filename="Bunny Tale 14.apk"', r.headers["Content-Disposition"])


class Previews(unittest.TestCase):
    def preview(self, meta):
        from unittest import mock
        from bunnytale import previews as P
        html = f"<html><head><meta property='og:title' content='T'>{meta}</head></html>".encode()
        page = ("https://example.com/v", 200, {"Content-Type": "text/html"}, html)
        with mock.patch.object(P, "safe_get", return_value=page):
            return P.build_preview("https://example.com/v")

    def test_og_video_file_plays(self):
        e = self.preview("<meta property='og:video' content='/f/media.mp4'><meta property='og:video:type' content='video/mp4'>")["embed"]
        self.assertEqual(e, {"k": "video", "src": "https://example.com/f/media.mp4"})
        self.assertEqual(self.preview("<meta property='og:video' content='https://cdn.example.com/a.webm'>")["embed"]["k"], "video")

    def test_og_video_player_page_not_framed(self):
        self.assertIsNone(self.preview("<meta property='og:video' content='https://player.example.com/1'><meta property='og:video:type' content='text/html'>")["embed"])
        self.assertIsNone(self.preview("<meta property='og:video' content='http://example.com/a.mp4'>")["embed"], "plain http")


class Scripts(unittest.TestCase):
    """Syntax of everything the browser runs (node catches duplicate let/const, which esprima did not)."""

    def test_parse(self):
        c, sid = client(), new_sid()
        node_check(self, "/app.js", c.get("/app.js").text)
        node_check(self, "/sw.js", c.get("/sw.js").text)
        pages = {"/login": client(), "/offline": client(), "chat": client(sid), "gate": client(sid, gate=True)}
        for name, cl in pages.items():
            for i, js in enumerate(inline_scripts(cl.get("/" if name in ("chat", "gate") else name).text)):
                node_check(self, f"{name} inline script {i}", js)


@unittest.skipUnless(CHROME and shutil.which("node"), "no Chrome found (set CHROME=/path/to/chrome)")
class Browser(unittest.TestCase):
    """Loads pages in headless Chrome and fails on any uncaught error, e.g. a script that stops the chat from loading."""

    @classmethod
    def setUpClass(cls):
        from werkzeug.serving import make_server
        cls.cookie = {}

        def wsgi(env, start):  # the browser gets the test session without a login
            if cls.cookie.get("v"):
                env["HTTP_COOKIE"] = cls.cookie["v"]
            if env["PATH_INFO"] == "/events":  # the live stream never ends, and Chrome's virtual time waits for open requests
                start("204 No Content", [])
                return [b""]
            return APP(env, start)

        cls.srv = make_server("127.0.0.1", 0, wsgi, threaded=True)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def load(self, path, cookies=""):
        self.cookie["v"] = cookies
        prof = tempfile.mkdtemp(dir=TMP)
        r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run", "--mute-audio",
                            f"--user-data-dir={prof}", "--enable-logging=stderr", "--v=0", "--virtual-time-budget=10000",
                            "--dump-dom", self.base + path], capture_output=True, text=True, timeout=90)
        errs = [l for l in r.stderr.splitlines() if "CONSOLE" in l and "Uncaught" in l]
        self.assertEqual(errs, [], f"{path}: errors in the page")
        return r.stdout

    def session_cookie(self, sid):
        return APP.config["SESSION_COOKIE_NAME"] + "=" + APP.session_interface.get_signing_serializer(APP).dumps({"sid": sid})

    def test_chat_loads(self):
        sid = new_sid()
        first = client(sid).post("/send", json={"text": "browser smoke test"}).get_json()["id"]
        client(sid).post("/send", json={"media": pics(3), "grp": True})
        client(sid).post("/send", json={"media": pics(1)})
        client(sid).post("/pins", json={"id": first})
        client(sid).post("/read", json={"id": 10 ** 6})
        client(new_sid("partner@example.com")).post("/send", json={"text": "unread one"})
        with ST.conn() as db:  # read up to just before the partner's message
            db.execute("UPDATE reads SET mid=(SELECT max(id) - 1 FROM messages) WHERE uid=?", (ST.uid_of(EMAIL),))
        dom = self.load("/", self.session_cookie(sid))
        self.assertIn('class="newdiv"', dom, "no New messages line above the unread message")
        self.assertIn("Pinned message", dom)
        self.assertIn("browser smoke test", dom, "the chat did not render its messages")
        self.assertIn('class="att grp"', dom, "a photo group was not rendered")
        self.assertIn("3 photos", dom)

    def test_gate_and_login(self):
        self.load("/", self.session_cookie(new_sid()) + "; bc_gw=1")
        self.load("/login")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
