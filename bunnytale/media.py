"""Attachments: stored on the Bunny server under random names, referenced from the database."""
import re, time, secrets, mimetypes
from urllib.parse import quote, unquote
from flask import request, Response, jsonify
from .config import H_FILENAME
from .web import app
from .auth import auth, api, fail, reason, AuthError, BunnyError
from .store import conn
from . import live


# ---- helpers / UI ----
KINDS = {
    "image": "jpg jpeg png gif webp bmp avif svg",
    "video": "mp4 webm m4v mov ogv",
    "audio": "mp3 m4a aac ogg opus wav flac weba",
}
mimetypes.add_type("audio/webm", ".weba")  # voice messages recorded as audio-only WebM
# python:3.12-slim has no /etc/mime.types, and Python's own table lacks these: they went out as octet-stream
# (Android then saved an .apk as .bin)
for _t, _e in (("application/vnd.android.package-archive", ".apk"), ("application/x-7z-compressed", ".7z"),
               ("application/vnd.rar", ".rar"), ("application/epub+zip", ".epub"), ("application/vnd.oasis.opendocument.text", ".odt"),
               ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
               ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
               ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
               ("audio/mp4", ".m4a"), ("audio/flac", ".flac"), ("audio/ogg", ".ogg"), ("audio/ogg", ".opus"),
               ("video/x-matroska", ".mkv"), ("image/webp", ".webp"), ("image/heic", ".heic"), ("text/calendar", ".ics"),
               ("application/x-msi", ".msi"), ("application/x-apple-diskimage", ".dmg"),
               ("application/vnd.debian.binary-package", ".deb"), ("application/x-iso9660-image", ".iso"),
               ("application/x-bittorrent", ".torrent")):
    if not mimetypes.guess_type("x" + _e)[0]:
        mimetypes.add_type(_t, _e)
MEDIA_PREFIX = ".bunnyc."  # lets file clients hide chat files; older "bc-..." names stay valid
MEDIA_RE = re.compile(r"^(?:\.bunnyc\.)?bc-[0-9a-f]{24}\.[a-z0-9]{1,8}$")


def kind_of(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return next((k for k, v in KINDS.items() if ext in v.split()), "file")


# ---- media (stored on the Bunny server under random names, referenced from the database) ----
@app.route("/media/upload", methods=["POST"])
def media_upload():
    if not auth():
        return "", 401
    if time.time() < live.WIPE_UNTIL:
        return "The chat was just wiped, please wait a moment", 423
    orig = unquote(request.headers.get("X-File-Name", "")) or "file"
    ext = orig.rsplit(".", 1)[-1].lower() if "." in orig else ""
    ext = ext if re.fullmatch(r"[a-z0-9]{1,8}", ext) else "bin"
    ref = f"{MEDIA_PREFIX}bc-{secrets.token_hex(12)}.{ext}"
    boundary = secrets.token_hex(16)
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{ref}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()

    def body():
        yield head
        while chunk := request.stream.read(65536):
            yield chunk
        yield tail

    try:
        r = api("POST", "/api/upload", data=body(), timeout=(30, None), headers={
            "File-Size": str(request.content_length or 0),
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
    except (AuthError, BunnyError) as e:
        return fail(e)
    if not r.ok:
        return reason(r), 400
    return jsonify({"ref": ref, "k": kind_of(ref)})


@app.route("/media/discard", methods=["POST"])
def media_discard():  # removes an attachment that was uploaded but never sent
    if not auth():
        return "", 401
    ref = str((request.get_json(silent=True) or {}).get("ref", ""))
    if not MEDIA_RE.match(ref):
        return "Bad request", 400
    with conn() as c:
        if c.execute("SELECT 1 FROM media WHERE ref=?", (ref,)).fetchone():
            return "", 409
    try:
        api("GET", "/api/delete", headers={H_FILENAME: ref})
    except (AuthError, BunnyError) as e:
        return fail(e)
    return "", 200


@app.route("/media/<ref>")
def media_get(ref):
    if not MEDIA_RE.match(ref):
        return "", 404
    if not auth():
        return "", 401
    with conn() as c:
        if not c.execute("SELECT 1 FROM media WHERE ref=?", (ref,)).fetchone():
            return "", 404  # only files that belong to a message are served
    try:
        r = api("GET", "/api/download", headers={H_FILENAME: ref}, stream=True, timeout=(30, None))
    except (AuthError, BunnyError) as e:
        return fail(e)
    if not r.ok:
        return reason(r), 400
    total = int(r.headers.get("Content-Length") or 0)
    start, end, status = 0, total - 1, 200
    m = re.match(r"bytes=(\d*)-(\d*)$", request.headers.get("Range", "")) if total else None
    if m and (m[1] or m[2]):
        if m[1]:
            start = int(m[1])
            if m[2]:
                end = min(int(m[2]), end)
        else:
            start = max(total - int(m[2]), 0)
        if start > end:
            r.close()
            return "", 416, {"Content-Range": f"bytes */{total}"}
        status = 206

    def gen():  # upstream has no range support: skip bytes up to `start`, stop after `end`
        skip, left = start, (end - start + 1) if total else float("inf")
        try:
            for chunk in r.iter_content(262144):
                if skip:
                    if len(chunk) <= skip:
                        skip -= len(chunk)
                        continue
                    chunk, skip = chunk[skip:], 0
                if len(chunk) >= left:
                    yield chunk[:int(left)]
                    return
                left -= len(chunk)
                yield chunk
        finally:
            r.close()

    inline = kind_of(ref) != "file" and not request.args.get("dl")
    disp = "inline"
    if not inline:
        n = re.sub(r'[\x00-\x1f"\\/]', "_", request.args.get("n") or ref)[:120]
        ascii_n = re.sub(r"[^\x20-\x7e]", "_", n)  # plain filename= too: Android's WebView only reads that one
        disp = f"attachment; filename=\"{ascii_n}\"; filename*=UTF-8''{quote(n)}"
    h = {"Accept-Ranges": "bytes", "Content-Disposition": disp, "Cache-Control": "private, max-age=86400",
         "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"}
    if total:
        h["Content-Length"] = str(end - start + 1)
    if status == 206:
        h["Content-Range"] = f"bytes {start}-{end}/{total}"
    return Response(gen(), status=status, headers=h,
                    content_type=mimetypes.guess_type(ref)[0] or "application/octet-stream")
