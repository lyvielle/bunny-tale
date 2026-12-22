"""Link previews: fetched by the server, thumbnails proxied, kept in memory only (never on disk)."""
import re, time, json, secrets, threading, socket, ipaddress
from collections import OrderedDict
from html.parser import HTMLParser
from urllib.parse import quote, urlparse, urljoin
import requests
from flask import request, Response, jsonify
from .web import app
from .auth import auth


# ---- link previews: fetched by the server, thumbnails proxied, kept in memory only (never on disk) ----
PV_UA = "Mozilla/5.0 (compatible; BunnyChatLinkPreview/1.0)"
PV_TTL, PV_FAIL_TTL, IMG_TTL, IMG_MAX_TOTAL = 3600, 300, 4000, 60 * 1024 * 1024
_pv, _imgs = OrderedDict(), OrderedDict()
_pvlock = threading.Lock()
_img_total = 0
_stripes = [threading.Lock() for _ in range(32)]
YT_RE = re.compile(r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|embed/|live/)|youtu\.be/)([\w-]{11})")
TT_RE = re.compile(r"^https?://(?:www\.|m\.)?tiktok\.com/@[\w.\-]+/video/(\d{6,25})")
IG_RE = re.compile(r"^https?://(?:www\.)?instagram\.com/(?:[\w.]+/)?(p|reel|reels|tv)/([\w-]{5,20})")
VIDEO_EXT = re.compile(r"\.(?:mp4|m4v|webm|mov|ogv)$", re.I)
IMG_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}


def pv_get(url):
    with _pvlock:
        e = _pv.get(url)
        if e and e[0] > time.time():
            _pv.move_to_end(url)
            return e[1]
        _pv.pop(url, None)
    return None


def pv_put(url, data):
    with _pvlock:
        _pv[url] = (time.time() + (PV_TTL if data.get("ok") else PV_FAIL_TTL), data)
        while len(_pv) > 500:
            _pv.popitem(last=False)


def img_put(ctype, data):
    global _img_total
    tok = secrets.token_urlsafe(12)
    with _pvlock:
        _imgs[tok] = (time.time() + IMG_TTL, ctype, data)
        _img_total += len(data)
        while _imgs and (len(_imgs) > 200 or _img_total > IMG_MAX_TOTAL):
            _, v = _imgs.popitem(last=False)
            _img_total -= len(v[2])
    return tok


def img_get(tok):
    with _pvlock:
        e = _imgs.get(tok)
    return (e[1], e[2]) if e and e[0] > time.time() else None


def pv_clear():
    global _img_total
    with _pvlock:
        _pv.clear()
        _imgs.clear()
        _img_total = 0


def public_host(host):
    """True only if every address of the host is a normal public one (no loopback, LAN, link-local, ...)."""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    for i in infos:
        ip = ipaddress.ip_address(i[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global:
            return False
    return bool(infos)


def safe_get(url, max_bytes, hdrs=None, hops=4):
    """GET a public web page/file: only http(s) on 80/443, every redirect hop re-checked, size and time capped."""
    for _ in range(hops + 1):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.port not in (None, 80, 443) or not public_host(u.hostname):
            raise ValueError("blocked")
        r = requests.get(url, headers={"User-Agent": PV_UA, "Accept-Language": "en", **(hdrs or {})},
                         timeout=(4, 6), allow_redirects=False, stream=True)
        if r.status_code in (301, 302, 303, 307, 308):
            loc = r.headers.get("Location")
            r.close()
            if not loc:
                raise ValueError("bad redirect")
            url = urljoin(url, loc)
            continue
        body, t0 = b"", time.time()
        try:
            for chunk in r.iter_content(16384):
                body += chunk
                if len(body) >= max_bytes or time.time() - t0 > 10:
                    break
        finally:
            r.close()
        return url, r.status_code, r.headers, body
    raise ValueError("too many redirects")


class _Meta(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.m, self.title, self._t = {}, "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            k, v = (a.get("property") or a.get("name") or "").lower(), a.get("content")
            if k and v and k not in self.m:
                self.m[k] = v
        elif tag == "title":
            self._t = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._t = False

    def handle_data(self, d):
        if self._t:
            self.title += d


def og_data(url):
    u, st, hd, body = safe_get(url, 400_000, {"Accept": "text/html,application/xhtml+xml"})
    if st != 200 or "html" not in hd.get("Content-Type", "").lower():
        return {}
    cs = re.search(r"charset=([\w-]+)", hd.get("Content-Type", ""), re.I)
    try:
        text = body.decode(cs[1] if cs else "utf-8", "replace")
    except LookupError:
        text = body.decode("utf-8", "replace")
    p = _Meta()
    try:
        p.feed(text)
    except Exception:
        pass
    g = lambda *ks: next((p.m[k].strip() for k in ks if p.m.get(k, "").strip()), "")
    img = g("og:image", "twitter:image", "twitter:image:src")
    vid, vt = g("og:video:secure_url", "og:video:url", "og:video"), g("og:video:type").lower()
    vid = urljoin(u, vid) if vid else ""
    # a plain video file plays in a <video> after a tap; a player page (text/html, e.g. Vimeo) is not framed
    ok = vid.startswith("https://") and len(vid) < 2048 and (vt.startswith("video/") or (not vt and VIDEO_EXT.search(urlparse(vid).path)))
    return {"video": vid if ok else None, "site": g("og:site_name") or (urlparse(u).hostname or "").removeprefix("www."),
            "title": g("og:title", "twitter:title") or p.title.strip(), "desc": g("og:description", "twitter:description", "description"),
            "img": urljoin(u, img) if img else None}


def oembed(endpoint, url):
    try:
        _, st, _, body = safe_get(f"{endpoint}?format=json&url={quote(url, safe='')}", 100_000)
        return json.loads(body) if st == 200 else None
    except Exception:
        return None


def build_preview(url):
    final = url
    if (urlparse(url).hostname or "").lower().endswith("tiktok.com") and not TT_RE.match(url):
        final = safe_get(url, 60_000)[0]  # short links: follow the redirects to the real video address
    out = {"ok": False, "site": "", "title": "", "desc": "", "img": None, "embed": None}
    img_url, y, tt, ig = None, YT_RE.match(final), TT_RE.match(final), IG_RE.match(final)
    if y:
        out.update(site="YouTube", title="YouTube video", embed={"k": "youtube", "src": f"https://www.youtube-nocookie.com/embed/{y[1]}?autoplay=1&rel=0"})
        img_url = f"https://i.ytimg.com/vi/{y[1]}/hqdefault.jpg"
        j = oembed("https://www.youtube.com/oembed", final)
        if j:
            out["title"], out["desc"] = j.get("title") or out["title"], j.get("author_name") or ""
            img_url = j.get("thumbnail_url") or img_url
    elif tt:
        out.update(site="TikTok", title="TikTok video", embed={"k": "tiktok", "src": f"https://www.tiktok.com/embed/v2/{tt[1]}"})
        img_url = None
        j = oembed("https://www.tiktok.com/oembed", final)
        if j:
            out["title"], out["desc"] = j.get("title") or out["title"], j.get("author_name") or ""
            img_url = j.get("thumbnail_url")
    elif ig:
        kind = {"reels": "reel"}.get(ig[1], ig[1])
        out.update(site="Instagram", title={"reel": "Instagram reel", "tv": "Instagram video"}.get(kind, "Instagram post"),
                   embed={"k": "instagram", "src": f"https://www.instagram.com/{kind}/{ig[2]}/embed/"})
        img_url = None
        try:  # Instagram usually answers with a login page; use its data only when it really describes the post
            d = og_data(final)
            if d.get("title") and d["title"].strip().lower() not in ("instagram", "login • instagram") and not d["title"].lower().startswith("login"):
                out["title"], out["desc"], img_url = d["title"], d.get("desc", ""), d.get("img")
        except Exception:
            pass
    else:
        img_url = None
        d = og_data(final)
        out.update(site=d.get("site", ""), title=d.get("title", ""), desc=d.get("desc", ""))
        img_url = d.get("img")
        if d.get("video"):
            out["embed"] = {"k": "video", "src": d["video"]}
    if img_url:
        try:
            _, st, hd, body = safe_get(img_url, 2_500_000, {"Accept": "image/*"})
            ct = hd.get("Content-Type", "").split(";")[0].strip().lower()
            if st == 200 and ct in IMG_TYPES and 0 < len(body) < 2_500_000:
                out["img"] = "/preview/img/" + img_tok(ct, body)
        except Exception:
            pass
    out["title"], out["desc"] = out["title"][:200], out["desc"][:300]
    out["ok"] = bool(out["title"] or out["desc"] or out["img"] or out["embed"])
    return out


img_tok = img_put


@app.route("/preview")
def preview():
    if not auth():
        return "", 401
    url = request.args.get("u", "")[:2048]
    if not re.match(r"^https?://", url):
        return jsonify({"ok": False})
    got = pv_get(url)
    if got is None:
        with _stripes[hash(url) % len(_stripes)]:  # one fetch per link even when many people open it at once
            got = pv_get(url)
            if got is None:
                try:
                    got = build_preview(url)
                except Exception:
                    got = {"ok": False}
                pv_put(url, got)
    return jsonify(got)


@app.route("/preview/img/<tok>")
def preview_img(tok):
    if not auth():
        return "", 401
    e = img_get(tok)
    if not e:
        return "", 404
    return Response(e[1], mimetype=e[0], headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
                                                  "Content-Security-Policy": "sandbox"})
