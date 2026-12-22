"""Smoke tests: the server starts, every page renders, every script parses, and the chat loads in a real browser
without errors. Run: python -m unittest discover -s tests   (needs requirements.txt, node; Chrome for the browser test)

No Bunny server is needed: BUNNY_API points nowhere, the master key is set directly and the session is made in memory.
"""
import os, re, sys, json, shutil, secrets, subprocess, tempfile, threading, time, unittest, logging

TMP = tempfile.mkdtemp(prefix="bunnytale-test-")
os.environ.update(DATA_DIR=TMP, HWID_SALT="test", SECRET_KEY="test", AUTOWIPE_HOURS="0",
                  BUNNY_API="http://127.0.0.1:9", FCM_SERVICE_ACCOUNT="")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bunnytale import app as APP, auth as AU, store as ST  # noqa: E402

logging.getLogger("werkzeug").setLevel(logging.ERROR)  # no request log in the output
ST._master = os.urandom(32)  # instead of the key file on Bunny
ST.check_db(ST._master)
EMAIL = "tester@example.com"
CHROME = os.environ.get("CHROME") or next(filter(None, map(shutil.which, (
    "google-chrome-stable", "google-chrome", "chromium", "chromium-browser"))), None)


def new_sid():
    sid = secrets.token_hex(16)
    now = time.time()
    AU.SESS[sid] = {"email": EMAIL, "name": "tester", "last": now, "chk": now, "stay": True}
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
        client(sid).post("/send", json={"text": "browser smoke test"})
        client(sid).post("/send", json={"media": pics(3), "grp": True})
        client(sid).post("/send", json={"media": pics(1)})
        dom = self.load("/", self.session_cookie(sid))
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
