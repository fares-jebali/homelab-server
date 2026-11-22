"""Appli « Caméra » (PWA) + interrupteur armé / désarmé.

- Connexion par formulaire -> cookie de session signé (180 jours). HTTP Basic
  reste accepté pour les scripts (curl).
- /stream     : vue en direct (proxy du flux MJPEG de motion, réseau interne)
- /api/state  : GET état, POST {"armed": true|false}
- /api/events : derniers événements (photo + vidéo) lus dans /media
- /media/...  : fichiers d'enregistrement (Range pour iOS) ; /api/delete pour supprimer
- L'état est stocké dans /state/armed et appliqué à motion toutes les 10 s
  (detection/start | detection/pause), y compris après un redémarrage de motion.
"""
import base64
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import socketserver
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

USER = os.environ["CAM_USER"]
PASS = os.environ["CAM_PASS"]
STATE = "/state/armed"
KEYFILE = "/state/session.key"
MOTION_HOST = os.environ.get("MOTION_HOST", "motioneye")   # réseau interne du projet camera
MOTION = f"http://{MOTION_HOST}:7999/1/detection/"
STREAM = f"http://{MOTION_HOST}:8081/"
MEDIA = "/media/Camera1"
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
PORT = 8766
SESSION_DAYS = 180
HOOK_TOKEN = os.environ.get("HOOK_TOKEN", "")
APP_URL = os.environ.get("SWITCH_URL", "https://localhost/").rstrip("/")
VAPID_FILE = "/state/vapid.pem"
SUBS_FILE = "/state/push-subscriptions.json"
ALERTS = "/state/alerts"
lock = threading.Lock()
subs_lock = threading.Lock()


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- état
def get_state():
    try:
        with open(STATE) as f:
            return "off" if f.read().strip() == "off" else "on"
    except OSError:
        return "on"


def set_state(value):
    with lock:
        with open(STATE + ".tmp", "w") as f:
            f.write(value)
        os.replace(STATE + ".tmp", STATE)
    log("état ->", value)
    apply_state()


def motion(cmd):
    with urllib.request.urlopen(MOTION + cmd, timeout=5) as r:
        return r.read().decode("utf-8", "replace")


def apply_state():
    want = get_state()
    try:
        status = motion("status").upper()
        active = "ACTIVE" in status and "PAUSE" not in status
        if want == "on" and not active:
            motion("start")
            log("motion: détection activée (armé)")
        elif want == "off" and active:
            motion("pause")
            log("motion: détection en pause (désarmé)")
        return True
    except Exception as e:
        log("motion injoignable:", e)
        return False


def enforcer():
    while True:
        apply_state()
        time.sleep(10)


# ---------------------------------------------------------------- session
def session_key():
    if not os.path.exists(KEYFILE):
        with open(KEYFILE, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(KEYFILE, 0o600)
    with open(KEYFILE) as f:
        return bytes.fromhex(f.read().strip()) + PASS.encode()  # changer le mdp invalide les sessions


KEY = None


def make_token():
    exp = str(int(time.time()) + SESSION_DAYS * 86400)
    sig = hmac.new(KEY, exp.encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def check_token(tok):
    try:
        exp, sig = tok.split(".", 1)
        good = hmac.new(KEY, exp.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and int(exp) > time.time()
    except Exception:
        return False


def check_credentials(u, p):
    return hmac.compare_digest(u.encode(), USER.encode()) & hmac.compare_digest(p.encode(), PASS.encode())


# ---------------------------------------------------------------- Web Push (RFC 8291 + VAPID RFC 8292)
# Le contenu est chiffré pour l'appareil : le service push d'Apple ne voit qu'un bloc opaque.
def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def raw_pub(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def load_vapid():
    if not os.path.exists(VAPID_FILE):
        k = ec.generate_private_key(ec.SECP256R1())
        with open(VAPID_FILE, "wb") as f:
            f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
        os.chmod(VAPID_FILE, 0o600)
    with open(VAPID_FILE, "rb") as f:
        return serialization.load_pem_private_key(f.read(), None)


VAPID = None
VAPID_PUB = b""


def hmac256(k, m):
    return hmac.new(k, m, hashlib.sha256).digest()


def vapid_auth(endpoint):
    p = urllib.parse.urlsplit(endpoint)
    enc = lambda o: b64u(json.dumps(o, separators=(",", ":")).encode())
    signing = enc({"typ": "JWT", "alg": "ES256"}) + "." + enc(
        {"aud": f"{p.scheme}://{p.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": APP_URL})
    r, s = decode_dss_signature(VAPID.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    jwt = signing + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={jwt}, k={b64u(VAPID_PUB)}"


def encrypt_push(sub, payload):
    ua_pub = unb64u(sub["keys"]["p256dh"])
    auth = unb64u(sub["keys"]["auth"])
    eph = ec.generate_private_key(ec.SECP256R1())
    as_pub = raw_pub(eph)
    shared = eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = hmac256(hmac256(auth, shared), b"WebPush: info\x00" + ua_pub + as_pub + b"\x01")
    salt = os.urandom(16)
    prk = hmac256(salt, ikm)
    cek = hmac256(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = hmac256(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    ct = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack(">I", 4096) + bytes([len(as_pub)]) + as_pub + ct


def send_push(sub, data, ttl=3600):
    req = urllib.request.Request(sub["endpoint"], method="POST", data=encrypt_push(sub, json.dumps(data).encode()),
                                 headers={"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                                          "TTL": str(ttl), "Urgency": "high", "Authorization": vapid_auth(sub["endpoint"])})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        log("push refusé", e.code, e.read()[:200])
        return e.code
    except Exception as e:
        log("push erreur", e)
        return 0


def load_subs():
    try:
        with open(SUBS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_subs(subs):
    with open(SUBS_FILE + ".tmp", "w") as f:
        json.dump(subs, f)
    os.replace(SUBS_FILE + ".tmp", SUBS_FILE)


def push_all(data, only=None):
    with subs_lock:
        subs = load_subs()
    gone, ok = [], 0
    for ep, s in subs.items():
        if only and ep != only:
            continue
        code = send_push(s, data)
        ok += 200 <= code < 300
        if code in (403, 404, 410):  # abonnement expiré ou révoqué
            gone.append(ep)
    if gone:
        with subs_lock:
            subs = load_subs()
            for ep in gone:
                subs.pop(ep, None)
            save_subs(subs)
    log(f"push envoyé: {ok} ok, {len(gone)} supprimé(s)")
    return ok


def valid_subscription(s):
    try:
        ep = s["endpoint"]
        return (ep.startswith("https://") and len(ep) < 1024 and len(unb64u(s["keys"]["p256dh"])) == 65
                and len(unb64u(s["keys"]["auth"])) == 16)
    except Exception:
        return False


# ---------------------------------------------------------------- alertes (photo au moment de l'alerte)
def save_alert(t, img):
    os.makedirs(ALERTS, exist_ok=True)
    if img:
        with open(f"{ALERTS}/{t}.jpg", "wb") as f:
            f.write(img)
    cutoff = (time.time() - 7 * 86400) * 1000
    files = sorted(os.listdir(ALERTS))
    for i, name in enumerate(files):
        try:
            if int(name.split(".")[0]) < cutoff or i < len(files) - 200:
                os.remove(f"{ALERTS}/{name}")
        except (ValueError, OSError):
            pass


def list_alerts(limit=20):
    try:
        names = sorted((n for n in os.listdir(ALERTS) if re.fullmatch(r"\d+\.jpg", n)), reverse=True)[:limit]
    except FileNotFoundError:
        return []
    return [{"t": int(n[:-4]), "photo": f"/alert/{n}"} for n in names]


def on_motion(img):
    t = int(time.time() * 1000)
    save_alert(t, img)
    push_all({"title": "Mouvement détecté", "body": "Détecté à " + time.strftime("%H:%M:%S"),
              "url": f"/?alerte={t}", "tag": "motion", "ts": t})


# ---------------------------------------------------------------- icônes PNG
def png(size):
    """Icône générée : fond sombre, objectif de caméra avec point rouge."""
    c = size / 2
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            dx, dy = x - c + 0.5, y - c + 0.5
            d = (dx * dx + dy * dy) ** 0.5 / size
            rx, ry = x - size * 0.70 + 0.5, y - size * 0.30 + 0.5
            if (rx * rx + ry * ry) ** 0.5 / size < 0.075:
                px = (229, 57, 53)          # voyant rouge
            elif d < 0.13:
                px = (20, 24, 32)           # pupille
            elif d < 0.20:
                px = (96, 165, 250)         # iris bleu
            elif d < 0.30:
                px = (226, 232, 240)        # bague claire
            else:
                px = (17, 24, 39)           # fond
            row += bytes(px)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


ICONS = {}
icon_lock = threading.Lock()


def get_icon(size):
    """Générée une seule fois puis gardée sur disque (/state) : le dessin est lent sous limite CPU."""
    with icon_lock:
        if size not in ICONS:
            path = f"/state/icon-{size}.png"
            try:
                with open(path, "rb") as f:
                    ICONS[size] = f.read()
            except OSError:
                ICONS[size] = png(size)
                with open(path + ".tmp", "wb") as f:
                    f.write(ICONS[size])
                os.replace(path + ".tmp", path)
        return ICONS[size]

MANIFEST = json.dumps({
    "name": "Caméra",
    "short_name": "Caméra",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#0b0f17",
    "theme_color": "#0b0f17",
    "lang": "fr",
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
    ],
}).encode()


# ---------------------------------------------------------------- événements
NAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})/(\d{2})-(\d{2})-(\d{2})")


def list_events(limit=40):
    files = []
    try:
        for day in sorted(os.listdir(MEDIA), reverse=True)[:8]:
            dpath = os.path.join(MEDIA, day)
            if not os.path.isdir(dpath):
                continue
            for name in os.listdir(dpath):
                if name.startswith(".") or not name.endswith((".jpg", ".mp4")):
                    continue
                full = os.path.join(dpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                files.append((st.st_mtime, f"{day}/{name}", name.rsplit(".", 1)[1], st.st_size))
    except FileNotFoundError:
        return []
    videos = sorted([f for f in files if f[2] == "mp4"], reverse=True)
    photos = sorted([f for f in files if f[2] == "jpg"], reverse=True)
    used = set()
    events = []
    for mt, rel, _, size in videos:
        # photo la plus proche (la « meilleure » image est écrite en fin d'événement)
        best = None
        for p in photos:
            if p[1] in used:
                continue
            if abs(p[0] - mt) <= 90:
                if best is None or abs(p[0] - mt) < abs(best[0] - mt):
                    best = p
        if best:
            used.add(best[1])
        events.append({"t": int(start_time(rel, mt) * 1000), "video": rel, "size": size,
                       "photo": best[1] if best else None})
    for p in photos:
        if p[1] not in used:
            events.append({"t": int(start_time(p[1], p[0]) * 1000), "video": None, "size": 0, "photo": p[1]})
    events.sort(key=lambda e: e["t"], reverse=True)
    return events[:limit]


def start_time(rel, fallback):
    m = NAME_RE.match(rel)
    if not m:
        return fallback
    try:
        return time.mktime(time.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4)}", "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return fallback


def safe_media_path(rel):
    rel = urllib.parse.unquote(rel)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}/[\w\-]+\.(jpg|mp4)", rel):
        return None
    full = os.path.realpath(os.path.join(MEDIA, rel))
    return full if full.startswith(os.path.realpath(MEDIA) + os.sep) and os.path.isfile(full) else None


def delete_media(all_files=False, files=()):
    """Supprime des enregistrements et leurs miniatures motionEye. all_files : tout, photos d'alerte comprises."""
    targets = []
    if all_files:
        for root, _dirs, names in os.walk(MEDIA):
            targets += [os.path.join(root, x) for x in names if x.endswith((".jpg", ".mp4", ".thumb"))]
        if os.path.isdir(ALERTS):
            targets += [os.path.join(ALERTS, x) for x in os.listdir(ALERTS)]
    else:
        for rel in list(files)[:500]:
            full = safe_media_path(str(rel))
            if full:
                targets += [full, full + ".thumb"]
    n = 0
    for t in targets:
        try:
            os.remove(t)
            n += not t.endswith(".thumb")
        except OSError:
            pass
    if os.path.isdir(MEDIA):
        for day in os.listdir(MEDIA):
            d = os.path.join(MEDIA, day)
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
    return n


# ---------------------------------------------------------------- HTTP
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # -- utilitaires
    def cookie(self, name):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def authed(self):
        if check_token(self.cookie("cam_session") or ""):
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                u, _, p = base64.b64decode(h[6:]).decode().partition(":")
                return check_credentials(u, p)
            except Exception:
                return False
        return False

    def send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj).encode(), "application/json")

    def static(self, name, ctype):
        with open(os.path.join(STATIC, name), "rb") as f:
            self.send(200, f.read(), ctype, cache="no-cache")

    def read_body(self, limit=4096):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(min(n, limit))

    # -- routes
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.split("?")[0]
        # ressources publiques (nécessaires à l'installation et à l'écran de connexion)
        if path == "/manifest.webmanifest":
            return self.send(200, MANIFEST, "application/manifest+json", cache="max-age=3600")
        if path in ("/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
            size = {"/icon-192.png": 192, "/icon-512.png": 512, "/apple-touch-icon.png": 180}[path]
            return self.send(200, get_icon(size), "image/png", cache="max-age=86400")
        if path == "/sw.js":
            return self.static("sw.js", "text/javascript; charset=utf-8")
        if path == "/login":
            return self.static("login.html", "text/html; charset=utf-8")

        if not self.authed():
            if path in ("/", "/index.html"):
                return self.send(303, headers={"Location": "/login"})
            return self.send(401, b"auth")

        if path in ("/", "/index.html"):
            return self.static("index.html", "text/html; charset=utf-8")
        if path in ("/state", "/api/state"):
            if path == "/state":
                return self.send(200, get_state().encode())
            return self.json({"armed": get_state() == "on"})
        if path == "/api/events":
            return self.json(list_events())
        if path == "/api/alerts":
            return self.json(list_alerts())
        if path == "/api/push/key":
            return self.json({"key": b64u(VAPID_PUB)})
        if path.startswith("/alert/"):
            name = path[len("/alert/"):]
            if not re.fullmatch(r"\d+\.jpg", name) or not os.path.isfile(f"{ALERTS}/{name}"):
                return self.send(404, b"introuvable")
            with open(f"{ALERTS}/{name}", "rb") as f:
                return self.send(200, f.read(), "image/jpeg", cache="private, max-age=86400")
        if path == "/stream":
            return self.stream()
        if path == "/snapshot":
            try:
                with urllib.request.urlopen(STREAM + "current", timeout=5) as r:
                    return self.send(200, r.read(), "image/jpeg")
            except Exception:
                return self.send(503, b"camera indisponible")
        if path.startswith("/media/"):
            return self.media(path[len("/media/"):])
        return self.send(404, b"introuvable")

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/internal/motion":
            # appelé par scripts/notify.sh (même espace réseau que motion) avec la photo du moment
            if not HOOK_TOKEN or not hmac.compare_digest(self.headers.get("X-Hook-Token", ""), HOOK_TOKEN):
                return self.send(403, b"interdit")
            img = self.read_body(limit=3_000_000)
            if get_state() == "off":
                return self.send(200, b"desarme")
            threading.Thread(target=on_motion, args=(img,), daemon=True).start()
            return self.send(202, b"ok")
        if path == "/login":
            data = urllib.parse.parse_qs(self.read_body().decode("utf-8", "replace"))
            u = (data.get("user") or [""])[0]
            p = (data.get("password") or [""])[0]
            if check_credentials(u, p):
                log("connexion réussie")
                return self.send(303, headers={
                    "Location": "/",
                    "Set-Cookie": f"cam_session={make_token()}; Max-Age={SESSION_DAYS * 86400}; "
                                  "Path=/; HttpOnly; Secure; SameSite=Strict"})
            log("connexion refusée")
            time.sleep(1.5)
            return self.send(303, headers={"Location": "/login?erreur=1"})
        if path == "/logout":
            return self.send(303, headers={"Location": "/login",
                                           "Set-Cookie": "cam_session=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict"})

        if not self.authed():
            return self.send(401, b"auth")
        if path == "/api/state":
            if self.headers.get("X-Requested-With") != "cam" and "Authorization" not in self.headers:
                return self.send(403, b"csrf")
            try:
                armed = bool(json.loads(self.read_body() or b"{}")["armed"])
            except Exception:
                return self.send(400, b"json attendu: {\"armed\": true|false}")
            set_state("on" if armed else "off")
            return self.json({"armed": get_state() == "on"})
        if path.startswith("/api/push/"):
            if self.headers.get("X-Requested-With") != "cam":
                return self.send(403, b"csrf")
            try:
                data = json.loads(self.read_body(8192) or b"{}")
            except ValueError:
                return self.send(400, b"json")
            if path == "/api/push/subscribe":
                sub = data.get("subscription") or {}
                if not valid_subscription(sub):
                    return self.send(400, b"abonnement invalide")
                with subs_lock:
                    subs = load_subs()
                    new = sub["endpoint"] not in subs
                    subs[sub["endpoint"]] = {"endpoint": sub["endpoint"], "keys": sub["keys"],
                                             "label": str(data.get("label", ""))[:40], "since": int(time.time())}
                    save_subs(subs)
                if new:
                    log("nouvel appareil abonné aux alertes:", data.get("label", ""))
                return self.json({"ok": True, "devices": len(subs)})
            if path == "/api/push/unsubscribe":
                with subs_lock:
                    subs = load_subs()
                    subs.pop(data.get("endpoint", ""), None)
                    save_subs(subs)
                return self.json({"ok": True})
            if path == "/api/push/test":
                n = push_all({"title": "Caméra", "body": "Test : les alertes arrivent bien ✓",
                              "url": "/", "tag": "test", "ts": int(time.time() * 1000)}, only=data.get("endpoint"))
                return self.json({"sent": n})
            return self.send(404, b"introuvable")
        if path == "/api/delete":
            if self.headers.get("X-Requested-With") != "cam":
                return self.send(403, b"csrf")
            try:
                data = json.loads(self.read_body(65536) or b"{}")
            except ValueError:
                return self.send(400, b"json")
            everything = data.get("all") is True
            n = delete_media(all_files=everything, files=data.get("files") or [])
            log(f"suppression: {n} fichier(s)" + (" (tout)" if everything else ""))
            return self.json({"deleted": n})
        # compatibilité scripts : POST /arm, /disarm
        if path in ("/arm", "/on", "/disarm", "/off"):
            self.read_body()
            set_state("on" if path in ("/arm", "/on") else "off")
            return self.send(200, get_state().encode())
        return self.send(404, b"introuvable")

    # -- flux en direct
    def stream(self):
        try:
            up = urllib.request.urlopen(STREAM, timeout=10)
        except Exception:
            return self.send(503, b"camera indisponible")
        ctype = up.headers.get("Content-Type", "multipart/x-mixed-replace; boundary=BoundaryString")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                chunk = up.read1(65536) if hasattr(up, "read1") else up.read(16384)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass
        finally:
            up.close()

    # -- fichiers d'enregistrement (avec Range, indispensable pour la vidéo sur iOS)
    def media(self, rel):
        full = safe_media_path(rel)
        if not full:
            return self.send(404, b"introuvable")
        size = os.path.getsize(full)
        ctype = "video/mp4" if full.endswith(".mp4") else "image/jpeg"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        code = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):
                    start = max(0, size - int(m.group(2)))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=3600")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(full, "rb") as f:
            f.seek(start)
            left = length
            try:
                while left > 0:
                    buf = f.read(min(65536, left))
                    if not buf:
                        break
                    self.wfile.write(buf)
                    left -= len(buf)
            except (BrokenPipeError, ConnectionResetError):
                pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    global KEY, VAPID, VAPID_PUB
    KEY = session_key()
    VAPID = load_vapid()
    VAPID_PUB = raw_pub(VAPID)
    if not os.path.exists(STATE):
        set_state("on")
    threading.Thread(target=enforcer, daemon=True).start()
    threading.Thread(target=lambda: [get_icon(s) for s in (180, 192, 512)], daemon=True).start()
    log("appli prête sur le port", PORT, "- état:", get_state())
    Server(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
