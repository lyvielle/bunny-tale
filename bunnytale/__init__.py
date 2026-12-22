"""Bunny Tale. Importing the package registers every route on `app`; gunicorn serves app:app (see ../app.py)."""
from . import store  # first: it pulls in auth, which needs store only at run time
from . import web, auth, live, previews, push, alarms, media, chat  # noqa: F401 (routes register on import)
from .web import app  # noqa: F401

auth.load_sessions()  # sessions saved before the last restart / redeploy
