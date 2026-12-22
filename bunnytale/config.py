"""Settings from the environment (same Bunny API conventions as Bunny Interactive)."""
import os, re


# ---- config (same Bunny API conventions as Bunny Interactive) ----
API = os.environ.get("BUNNY_API", "https://cutebunny.io").rstrip("/")
H_LOGIN = "Login-Content"
H_FILENAME = "File-Name"
HWID_SALT = os.environ.get("HWID_SALT", "change-me")  # must equal the salt used by Bunny Interactive
VERIFY = os.environ.get("VERIFY_TLS", "1") == "1"
DATA_DIR = os.environ.get("DATA_DIR", "/data")
AUTOWIPE_HOURS = float(os.environ.get("AUTOWIPE_HOURS", "48"))  # 0 disables the idle auto-wipe
JANITOR_SECONDS = int(os.environ.get("JANITOR_SECONDS", "300"))
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", API)
FCM_SA = os.environ.get("FCM_SERVICE_ACCOUNT", "").strip()  # Firebase service-account JSON (or path to it); enables push to the Android app
KEYFILE = ".bunnyc"
MAX_TEXT = 4000
MAX_ATT = 10
WIPE_LOCK = 5  # seconds nobody can write after a wipe
GIPHY_KEY = os.environ.get("GIPHY_API_KEY", "").strip()  # GIF picker is off without it
GIPHY_RATING = os.environ.get("GIPHY_RATING", "pg-13").strip().lower()  # also used for Klipy
if GIPHY_RATING not in ("g", "pg", "pg-13", "r"):
    GIPHY_RATING = "pg-13"
KLIPY_KEY = os.environ.get("KLIPY_API_KEY", "").strip()  # optional; either, both or no GIF key may be set
KLIPY_URL = re.compile(r"https://static\.klipy\.com/[A-Za-z0-9/_.\-]{1,200}\.(?:webp|gif)")
SSE_MAX_AGE = int(os.environ.get("SSE_MAX_AGE", "300"))  # live streams are renewed this often (frees dead connections)
