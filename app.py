# همیار هوشمند سازمان تأمین اجتماعی - سرور Flask (نسخه آزمایشی)
import os, json, hmac, hashlib, time, secrets, tempfile, threading, shutil
import requests
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, session, render_template, send_file

BASE = os.path.dirname(os.path.abspath(__file__))
# Render persistent disk mount path can be supplied through HAMYAR_DATA_DIR.
DATA_DIR = os.environ.get("HAMYAR_DATA_DIR", os.path.join(BASE, "data"))
DB_PATH = os.path.join(DATA_DIR, "db.json")
LOCK = threading.Lock()
FAILS = {}  # ip -> (count, first_time)

app = Flask(__name__, template_folder=".")
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(24)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
PASSWORDS = {
    "admin": (os.environ.get("ADMIN_PASSWORD") or "admin-demo").strip(),
    "expert": (os.environ.get("EXPERT_PASSWORD") or "expert-demo").strip(),
}
STATUSES = ["ثبت‌شده", "در حال بررسی", "نیازمند تکمیل مدارک", "پاسخ داده شد", "بسته شد"]
AUDIENCES = ["بیمه‌شدگان", "مستمری‌بگیران (بازنشستگان، بازماندگان و ازکارافتادگان)", "کارفرمایان"]
FB_TYPES = ["پیشنهاد", "انتقاد", "شکایت"]

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")

def default_db():
    return {"requests": [], "feedback": [], "surveys": [], "guides": [{
        "id": "g1", "title": "نمونهٔ آزمایشی: راهنمای ثبت درخواست",
        "body": "این متن فقط نمونه است. محتوای رسمی راهنما را مدیر سامانه از پنل مدیریت وارد می‌کند.",
        "source": "", "demo": True}]}

# Supabase PostgreSQL stores the complete structured application state.
def _clean_env(value):
    return (value or "").strip().strip('"').strip("'")

SUPABASE_URL = _clean_env(os.environ.get("SUPABASE_URL")).rstrip("/")
SUPABASE_URL = SUPABASE_URL.removesuffix("/rest/v1")
# Accept both the established Render variable name and Supabase's newer secret-key name.
SUPABASE_SERVICE_ROLE_KEY = _clean_env(
    os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SECRET_KEY")
)
SUPABASE_TIMEOUT = 15

def supabase_headers(extra=None):
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("تنظیمات اتصال پایگاه داده در سرور کامل نیست.")
    headers = {"apikey": SUPABASE_SERVICE_ROLE_KEY}
    # New Supabase secret keys (sb_secret_...) are API keys, not JWTs.
    # Do not send them as Bearer tokens; retain Authorization for legacy JWT keys.
    if not SUPABASE_SERVICE_ROLE_KEY.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"
    if extra:
        headers.update(extra)
    return headers

def supabase_configured():
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)

def require_supabase_in_production():
    # Never silently store live user submissions on Render's temporary filesystem.
    if os.environ.get("RENDER") and not supabase_configured():
        raise RuntimeError("متغیرهای اتصال Supabase در Render تنظیم نشده‌اند.")

def load():
    require_supabase_in_production()
    if supabase_configured():
        url = f"{SUPABASE_URL}/rest/v1/hamyar_app_state"
        response = requests.get(
            url, headers=supabase_headers(),
            params={"id": "eq.1", "select": "data"}, timeout=SUPABASE_TIMEOUT
        )
        response.raise_for_status()
        rows = response.json()
        if rows:
            return rows[0]["data"]
        initial = default_db()
        save(initial)
        return initial
    # Local fallback is for local development only.
    if not os.path.exists(DB_PATH):
        return default_db()
    with open(DB_PATH, encoding="utf-8") as f:
        return json.load(f)

def save(db):
    require_supabase_in_production()
    if supabase_configured():
        url = f"{SUPABASE_URL}/rest/v1/hamyar_app_state"
        response = requests.post(
            url,
            headers=supabase_headers({
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal"
            }),
            params={"on_conflict": "id"},
            json={"id": 1, "data": db}, timeout=SUPABASE_TIMEOUT
        )
        response.raise_for_status()
        return
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(DB_PATH))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DB_PATH)


# ---------- ذخیره‌سازی خصوصی فایل‌های صوتی ----------
AUDIO_BUCKET = "hamyar-audio"
AUDIO_MAX_BYTES = 10 * 1024 * 1024

def _audio_storage_headers(extra=None):
    headers = supabase_headers(extra)
    headers.setdefault("Cache-Control", "no-store")
    return headers

def _ensure_audio_bucket():
    """Create the private bucket on first use; keep service credentials server-side."""
    url = f"{SUPABASE_URL}/storage/v1/bucket/{AUDIO_BUCKET}"
    response = requests.get(url, headers=_audio_storage_headers(), timeout=SUPABASE_TIMEOUT)
    if response.status_code == 200:
        return
    if response.status_code != 404:
        response.raise_for_status()
    created = requests.post(
        f"{SUPABASE_URL}/storage/v1/bucket",
        headers=_audio_storage_headers({"Content-Type": "application/json"}),
        json={"id": AUDIO_BUCKET, "name": AUDIO_BUCKET, "public": False,
              "file_size_limit": AUDIO_MAX_BYTES,
              "allowed_mime_types": ["audio/webm", "audio/mp4", "audio/ogg",
                                     "audio/wav", "audio/x-wav", "audio/mpeg"]},
        timeout=SUPABASE_TIMEOUT
    )
    if created.status_code not in (200, 201, 409):
        created.raise_for_status()

def store_audio(audio, mime, namespace, extension):
    """Store production audio privately; local disk is only for local development."""
    filename = secrets.token_hex(16)
    if supabase_configured():
        _ensure_audio_bucket()
        object_path = f"{namespace}/{filename}{extension}"
        content = audio.read(AUDIO_MAX_BYTES + 1)
        if len(content) > AUDIO_MAX_BYTES:
            raise ValueError("حجم فایل صوتی بیش از حد مجاز است.")
        response = requests.post(
            f"{SUPABASE_URL}/storage/v1/object/{AUDIO_BUCKET}/{object_path}",
            headers=_audio_storage_headers({"Content-Type": mime, "x-upsert": "false"}),
            data=content, timeout=SUPABASE_TIMEOUT
        )
        response.raise_for_status()
        return "sb:" + object_path
    audio_dir = os.path.join(DATA_DIR, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    local_name = filename + extension
    audio.save(os.path.join(audio_dir, local_name))
    return local_name

def read_audio(audio_file):
    """Read private Supabase objects or legacy local files."""
    if str(audio_file).startswith("sb:"):
        object_path = str(audio_file)[3:]
        response = requests.get(
            f"{SUPABASE_URL}/storage/v1/object/authenticated/{AUDIO_BUCKET}/{object_path}",
            headers=_audio_storage_headers(), timeout=SUPABASE_TIMEOUT
        )
        response.raise_for_status()
        from io import BytesIO
        return BytesIO(response.content)
    path = os.path.join(DATA_DIR, "audio", os.path.basename(str(audio_file)))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    return path

def remove_audio(audio_file):
    """Delete from private Supabase storage or legacy local disk."""
    if str(audio_file).startswith("sb:"):
        object_path = str(audio_file)[3:]
        response = requests.delete(
            f"{SUPABASE_URL}/storage/v1/object/{AUDIO_BUCKET}",
            headers=_audio_storage_headers({"Content-Type": "application/json"}),
            json={"prefixes": [object_path]}, timeout=SUPABASE_TIMEOUT
        )
        response.raise_for_status()
        return
    path = os.path.join(DATA_DIR, "audio", os.path.basename(str(audio_file)))
    if os.path.isfile(path):
        os.remove(path)

def txt(v, n):
    return str(v or "").strip()[:n]

def err(msg, code=400):
    return jsonify(error=msg), code

def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        def w(*a, **k):
            if session.get("role") not in roles:
                return err("دسترسی مجاز نیست. لطفاً وارد شوید.", 401)
            return fn(*a, **k)
        return w
    return deco

# ---------- صفحه‌ها ----------
@app.get("/")
def home():
    return render_template("index.html")

@app.get("/panel")
def panel():
    return render_template("admin.html")

# ---------- بخش عمومی (کلاینت) ----------
@app.get("/api/env-check")
def env_check():
    """Safe environment diagnostic; never returns credential values."""
    url = _clean_env(os.environ.get("SUPABASE_URL")).rstrip("/")
    url = url.removesuffix("/rest/v1")
    key = _clean_env(
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SECRET_KEY")
    )
    return jsonify(
        names_seen=sorted(k for k in os.environ if k.startswith("SUPABASE")),
        url_present=bool(url),
        url_valid=url.startswith("https://") and url.endswith(".supabase.co"),
        key_present=bool(key),
        key_length=len(key),
        key_kind=("sb_secret" if key.startswith("sb_secret_") else
                  "legacy_jwt" if key.startswith("eyJ") else
                  "unknown" if key else "missing")
    )

@app.get("/api/health")
def health():
    """Safe diagnostic: reports storage connectivity without exposing credentials."""
    if not supabase_configured():
        return jsonify(ok=False, storage="not_configured",
                       message="متغیرهای SUPABASE_URL و SUPABASE_SERVICE_ROLE_KEY کامل نیستند."), 503
    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/hamyar_app_state",
            headers=supabase_headers(),
            params={"id": "eq.1", "select": "id"},
            timeout=SUPABASE_TIMEOUT
        )
        response.raise_for_status()
        return jsonify(ok=True, storage="supabase", connected=True)
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        app.logger.exception("Supabase health check failed (HTTP %s)", status)
        detail = type(exc).__name__
        if status:
            detail += f" (HTTP {status})"
        else:
            # Exception class distinguishes DNS, TLS, and timeout failures without exposing credentials.
            detail += ": " + str(exc)[:240]
        return jsonify(ok=False, storage="supabase", connected=False,
                       message="اتصال Supabase ناموفق است.", diagnostic=detail), 503

@app.get("/api/meta")
def meta():
    return jsonify(statuses=STATUSES, audiences=AUDIENCES, fb_types=FB_TYPES)

@app.post("/api/requests")
def new_request():
    d = request.get_json(silent=True) or {}
    name, msg = txt(d.get("name"), 80), txt(d.get("message"), 2000)
    aud = d.get("audience")
    if not name or not msg or aud not in AUDIENCES:
        return err("نام، گروه مخاطب و شرح درخواست را کامل کنید.")
    with LOCK:
        db = load()
        code = "HM-" + "".join(secrets.choice("0123456789") for _ in range(6))
        audio_token = secrets.token_urlsafe(32)
        db["requests"].append({"code": code, "name": name, "audience": aud,
            "subject": txt(d.get("subject"), 120), "message": msg,
            "contact": txt(d.get("contact"), 60), "status": STATUSES[0],
            "audio_token_hash": hashlib.sha256(audio_token.encode()).hexdigest(),
            "note": "", "created": now(), "updated": now()})
        save(db)
    return jsonify(code=code, audio_token=audio_token)

@app.post("/api/requests/<code>/audio")
def upload_request_audio(code):
    code = code.strip().upper()
    audio = request.files.get("audio")
    supplied_token = request.form.get("audio_token", "")
    if not audio or not audio.filename:
        return err("فایل صوتی دریافت نشد.")
    mime = (audio.mimetype or "").lower().split(";")[0].strip()
    allowed = {"audio/webm": ".webm", "audio/mp4": ".m4a", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3"}
    ext = allowed.get(mime)
    if not ext:
        return err("قالب فایل صوتی پشتیبانی نمی‌شود.")
    with LOCK:
        db = load()
        item = next((r for r in db["requests"] if r["code"] == code), None)
        if not item:
            return err("درخواست پیدا نشد.", 404)
        expected = item.get("audio_token_hash", "")
        actual = hashlib.sha256(supplied_token.encode()).hexdigest()
        legacy_actual = hmac.new(app.secret_key.encode(), supplied_token.encode(), "sha256").hexdigest()
        if not expected or not (hmac.compare_digest(expected, actual) or hmac.compare_digest(expected, legacy_actual)):
            return err("اجازه بارگذاری صدا معتبر نیست.", 403)
        if item.get("audio_file"):
            return err("برای این درخواست قبلاً پیام صوتی ثبت شده است.")
        try:
            item["audio_file"] = store_audio(audio, mime, f"requests/{code}", ext)
        except (requests.RequestException, OSError, ValueError):
            app.logger.exception("Request audio storage failed")
            return err("ذخیره فایل صوتی انجام نشد؛ لطفاً بعداً دوباره تلاش کنید.", 503)
        item["audio_type"] = mime
        save(db)
    return jsonify(ok=True)

@app.get("/api/admin/requests/<code>/audio")
@role_required("admin", "expert")
def admin_request_audio(code):
    with LOCK:
        db = load()
        item = next((r for r in db["requests"] if r["code"] == code.strip().upper()), None)
        if not item or not item.get("audio_file"):
            return err("فایل صوتی برای این درخواست وجود ندارد.", 404)
        try:
            source = read_audio(item["audio_file"])
        except FileNotFoundError:
            return err("فایل صوتی در فضای ذخیره‌سازی پیدا نشد.", 404)
        except requests.RequestException:
            app.logger.exception("Request audio download failed")
            return err("دریافت فایل صوتی از فضای ذخیره‌سازی ناموفق بود.", 503)
        item.setdefault("audio_viewed_at", now())
        save(db)
        mime = item.get("audio_type", "application/octet-stream")
    return send_file(source, mimetype=mime, as_attachment=False, download_name="message-audio")
@app.get("/api/track/<code>")
def track(code):
    # کدهای HM (درخواست) و FB (پیشنهاد، انتقاد و شکایت)؛ ارقام فارسی و عربی نیز پذیرفته می‌شوند.
    normalized = str(code or "").strip().upper()
    normalized = normalized.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    normalized = "".join(normalized.split())
    db = load()
    for r in db["requests"]:
        if str(r.get("code", "")).strip().upper() == normalized:
            return jsonify(kind="request", code=r["code"], status=r["status"], note=r.get("note", ""),
                           updated=r.get("updated", ""), subject=r.get("subject", ""),
                           message=r.get("message", ""), created=r.get("created", ""),
                           has_audio=bool(r.get("audio_file")))
    for item in db["feedback"]:
        if str(item.get("id", "")).strip().upper() == normalized:
            return jsonify(kind="feedback", code=item["id"],
                           status=item.get("admin_status", "دریافت شد"),
                           note=item.get("admin_note", ""),
                           updated=item.get("admin_updated", item.get("created", "")),
                           subject=item.get("type", "پیشنهاد یا شکایت"),
                           message=item.get("message", ""), created=item.get("created", ""),
                           has_audio=bool(item.get("audio_file")))
    return err("این کد در فهرست پیام‌ها پیدا نشد. کد مرجع را دقیقاً مانند رسید ثبت وارد کنید.", 404)

@app.get("/api/track/<code>/audio")
def track_request_audio(code):
    # پخش ویس توسط صاحب پیام نباید به‌عنوان مشاهده کارشناس ثبت شود.
    normalized = str(code or "").strip().upper()
    db = load()
    item = next((r for r in db["requests"] if r.get("code", "").strip().upper() == normalized), None)
    if item is None:
        item = next((r for r in db["feedback"] if r.get("id", "").strip().upper() == normalized), None)
    if item and item.get("audio_file"):
        try:
            source = read_audio(item["audio_file"])
        except FileNotFoundError:
            return err("فایل صوتی در فضای ذخیره‌سازی پیدا نشد.", 404)
        except requests.RequestException:
            app.logger.exception("Public audio playback failed")
            return err("دریافت فایل صوتی از فضای ذخیره‌سازی ناموفق بود.", 503)
        return send_file(source, mimetype=item.get("audio_type", "application/octet-stream"),
                         as_attachment=False, download_name="message-audio")
    return err("برای این پیام فایل صوتی در دسترس نیست.", 404)

@app.post("/api/feedback")
def feedback():
    d = request.get_json(silent=True) or {}
    contact = txt(d.get("contact"), 60)
    if d.get("type") not in FB_TYPES or not txt(d.get("message"), 2000):
        return err("نوع پیام و متن آن را وارد کنید.")
    with LOCK:
        db = load()
        audio_token = secrets.token_urlsafe(32)
        delete_code = secrets.token_urlsafe(16)
        feedback_id = "FB-" + secrets.token_hex(4).upper()
        created = now()
        db["feedback"].append({"id": feedback_id, "type": d["type"], "message": txt(d.get("message"), 2000),
                               "contact": contact, "created": created,
                               "admin_status": "دریافت شد", "admin_note": "", "admin_updated": created,
                               "audio_token_hash": hashlib.sha256(audio_token.encode()).hexdigest(),
                               })
        save(db)
    return jsonify(ok=True, audio_token=audio_token, feedback_id=feedback_id)

@app.post("/api/feedback/audio")
def upload_feedback_audio():
    audio = request.files.get("audio")
    supplied_token = request.form.get("audio_token", "")
    if not audio or not audio.filename:
        return err("فایل صوتی دریافت نشد.")
    mime = (audio.mimetype or "").lower().split(";")[0].strip()
    allowed = {"audio/webm": ".webm", "audio/mp4": ".m4a", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3"}
    ext = allowed.get(mime)
    if not ext:
        return err("قالب فایل صوتی پشتیبانی نمی‌شود.")
    with LOCK:
        db = load()
        item = next((r for r in db["feedback"] if r.get("id") == request.form.get("feedback_id")), None)
        if not item:
            return err("پیام پیدا نشد.", 404)
        expected = item.get("audio_token_hash", "")
        actual = hashlib.sha256(supplied_token.encode()).hexdigest()
        legacy_actual = hmac.new(app.secret_key.encode(), supplied_token.encode(), "sha256").hexdigest()
        if not expected or not (hmac.compare_digest(expected, actual) or hmac.compare_digest(expected, legacy_actual)):
            return err("اجازه بارگذاری صدا معتبر نیست.", 403)
        if item.get("audio_file"):
            return err("برای این پیام قبلاً فایل صوتی ثبت شده است.")
        try:
            item["audio_file"] = store_audio(audio, mime, f"feedback/{item['id']}", ext)
        except (requests.RequestException, OSError, ValueError):
            app.logger.exception("Feedback audio storage failed")
            return err("ذخیره فایل صوتی انجام نشد؛ لطفاً بعداً دوباره تلاش کنید.", 503)
        item["audio_type"] = mime
        save(db)
    return jsonify(ok=True)

@app.post("/api/audio/delete")
def delete_submitted_audio():
    d = request.get_json(silent=True) or {}
    kind = txt(d.get("kind"), 20)
    reference = txt(d.get("reference"), 80).upper()
    if kind not in ("request", "feedback") or not reference:
        return err("نوع پیام و کد مرجع را کامل وارد کنید.")
    with LOCK:
        db = load()
        collection = db["requests"] if kind == "request" else db["feedback"]
        key = "code" if kind == "request" else "id"
        item = next((x for x in collection if str(x.get(key, "")).upper() == reference), None)
        if not item:
            return err("پیامی با این کد پیدا نشد.", 404)
        if item.get("audio_viewed_at"):
            return err("این پیام صوتی توسط مرجع مشاهده شده است و دیگر امکان حذف آن وجود ندارد.", 409)
        filename = item.get("audio_file")
        if not filename:
            return err("برای این پیام فایل صوتی فعالی وجود ندارد.", 404)
        try:
            remove_audio(filename)
        except (requests.RequestException, OSError):
            app.logger.exception("Audio deletion failed")
            return err("حذف فایل صوتی از فضای ذخیره‌سازی انجام نشد؛ دوباره تلاش کنید.", 500)
        item.pop("audio_file", None)
        item.pop("audio_type", None)
        item.pop("audio_token_hash", None)
        item["audio_deleted"] = now()
        save(db)
    return jsonify(ok=True, message="فایل صوتی از فضای ذخیره‌سازی حذف شد.")

@app.get("/api/admin/feedback/<feedback_id>/audio")
@role_required("admin", "expert")
def admin_feedback_audio(feedback_id):
    with LOCK:
        db = load()
        item = next((r for r in db["feedback"] if r.get("id") == feedback_id), None)
        if not item or not item.get("audio_file"):
            return err("فایل صوتی برای این پیام وجود ندارد.", 404)
        try:
            source = read_audio(item["audio_file"])
        except FileNotFoundError:
            return err("فایل صوتی در فضای ذخیره‌سازی پیدا نشد.", 404)
        except requests.RequestException:
            app.logger.exception("Feedback audio download failed")
            return err("دریافت فایل صوتی از فضای ذخیره‌سازی ناموفق بود.", 503)
        item.setdefault("audio_viewed_at", now())
        save(db)
        mime = item.get("audio_type", "application/octet-stream")
    return send_file(source, mimetype=mime, as_attachment=False, download_name="message-audio")

@app.post("/api/survey")
def survey():
    d = request.get_json(silent=True) or {}
    try:
        rating = int(d.get("rating"))
    except (TypeError, ValueError):
        rating = 0
    if rating not in range(1, 6):
        return err("یکی از گزینه‌های ۱ تا ۵ را انتخاب کنید.")
    with LOCK:
        db = load()
        db["surveys"].append({"rating": rating, "comment": txt(d.get("comment"), 1000), "created": now()})
        save(db)
    return jsonify(ok=True)

@app.get("/api/guides")
def guides():
    return jsonify(load()["guides"])

@app.post("/api/assistant")  # نمونهٔ آزمایشی: جست‌وجوی ساده در راهنماها، نه پاسخ رسمی
def assistant():
    q = txt((request.get_json(silent=True) or {}).get("q"), 300)
    words = {w for w in q.replace("؟", " ").split() if len(w) > 2}
    best, score = None, 0
    for g in load()["guides"]:
        s = sum(1 for w in words if w in g["title"] + " " + g["body"])
        if s > score:
            best, score = g, s
    note = "این پاسخ آزمایشی است و پاسخ رسمی سازمان نیست."
    if not best:
        return jsonify(answer="مطلب مرتبطی در راهنماها پیدا نشد. لطفاً درخواست خود را ثبت کنید.", note=note)
    return jsonify(answer=best["body"], title=best["title"], source=best.get("source", ""), note=note)

# ---------- ورود و پنل ----------
@app.post("/api/login")
def login():
    ip, d = request.remote_addr, request.get_json(silent=True) or {}
    c, t = FAILS.get(ip, (0, time.time()))
    if c >= 5 and time.time() - t < 60:
        return err("تلاش‌های ناموفق زیاد بود. یک دقیقه بعد دوباره تلاش کنید.", 429)
    role, pw = d.get("role"), str(d.get("password", "")).strip()
    if role in PASSWORDS and hmac.compare_digest(pw, PASSWORDS[role]):
        FAILS.pop(ip, None)
        session.clear(); session["role"] = role
        return jsonify(role=role)
    FAILS[ip] = (c + 1 if time.time() - t < 60 else 1, t if time.time() - t < 60 else time.time())
    return err("نقش یا رمز عبور درست نیست.", 401)

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)

@app.get("/api/me")
def me():
    return jsonify(role=session.get("role"))

@app.get("/api/admin/requests")
@role_required("admin", "expert")
def a_requests():
    rows = load()["requests"][::-1]
    for row in rows:
        row["has_audio"] = bool(row.get("audio_file"))
        row["audio_viewed"] = bool(row.get("audio_viewed_at"))
    return jsonify(rows)

@app.patch("/api/admin/requests/<code>")
@role_required("admin", "expert")
def a_status(code):
    d = request.get_json(silent=True) or {}
    if d.get("status") not in STATUSES:
        return err("وضعیت نامعتبر است.")
    with LOCK:
        db = load()
        for r in db["requests"]:
            if r["code"] == code:
                r.update(status=d["status"], note=txt(d.get("note"), 500), updated=now())
                save(db)
                return jsonify(ok=True)
    return err("درخواست پیدا نشد.", 404)

@app.get("/api/admin/feedback")
@role_required("admin", "expert")
def a_feedback():
    rows = load()["feedback"][::-1]
    for row in rows:
        row["has_audio"] = bool(row.get("audio_file"))
        row["audio_viewed"] = bool(row.get("audio_viewed_at"))
    return jsonify(rows)

@app.patch("/api/admin/feedback/<feedback_id>")
@role_required("admin", "expert")
def a_feedback_update(feedback_id):
    d = request.get_json(silent=True) or {}
    with LOCK:
        db = load()
        item = next((r for r in db["feedback"] if r.get("id") == feedback_id), None)
        if not item:
            return err("پیام پیدا نشد.", 404)
        item["admin_note"] = txt(d.get("note"), 1000)
        item["admin_status"] = txt(d.get("status"), 40) or "در حال بررسی"
        item["admin_updated"] = now()
        save(db)
    return jsonify(ok=True)
@app.get("/api/admin/report")
@role_required("admin", "expert")
def a_report():
    db = load()
    cnt = lambda items, key, opts: {o: sum(1 for i in items if i[key] == o) for o in opts}
    s = [x["rating"] for x in db["surveys"]]
    return jsonify(requests=len(db["requests"]), by_status=cnt(db["requests"], "status", STATUSES),
        by_feedback=cnt(db["feedback"], "type", FB_TYPES), surveys=len(s),
        avg_rating=round(sum(s) / len(s), 2) if s else None,
        comments=[x["comment"] for x in db["surveys"] if x["comment"]][-20:])

@app.post("/api/admin/guides")
@role_required("admin")
def g_add():
    d = request.get_json(silent=True) or {}
    if not txt(d.get("title"), 150) or not txt(d.get("body"), 4000):
        return err("عنوان و متن راهنما لازم است.")
    with LOCK:
        db = load()
        db["guides"].append({"id": "g" + secrets.token_hex(3), "title": txt(d["title"], 150),
            "body": txt(d["body"], 4000), "source": txt(d.get("source"), 300), "demo": False})
        save(db)
    return jsonify(ok=True)

@app.put("/api/admin/guides/<gid>")
@role_required("admin")
def g_update(gid):
    d = request.get_json(silent=True) or {}
    title, body = txt(d.get("title"), 150), txt(d.get("body"), 4000)
    if not title or not body:
        return err("عنوان و متن راهنما لازم است.")
    with LOCK:
        db = load()
        item = next((g for g in db["guides"] if g.get("id") == gid), None)
        if not item:
            return err("راهنما پیدا نشد.", 404)
        item.update(title=title, body=body, source=txt(d.get("source"), 300), demo=False)
        save(db)
    return jsonify(ok=True)

@app.delete("/api/admin/guides/<gid>")
@role_required("admin")
def g_del(gid):
    with LOCK:
        db = load()
        db["guides"] = [g for g in db["guides"] if g["id"] != gid]
        save(db)
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
