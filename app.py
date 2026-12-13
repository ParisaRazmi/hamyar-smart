# همیار هوشمند سازمان تأمین اجتماعی - سرور Flask (نسخه آزمایشی)
import os, json, hmac, hashlib, time, secrets, tempfile, threading, shutil, io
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

def pg_connect():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url: return None
    if url.startswith("postgres://"): url = "postgresql://" + url[len("postgres://"):]
    import psycopg
    return psycopg.connect(url)

def ensure_pg(conn):
    from psycopg.types.json import Jsonb
    with conn.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS hamyar_state (id SMALLINT PRIMARY KEY CHECK (id = 1), data JSONB NOT NULL)")
        cur.execute("CREATE TABLE IF NOT EXISTS hamyar_audio (filename TEXT PRIMARY KEY, content BYTEA NOT NULL, mime TEXT NOT NULL)")
        cur.execute("SELECT data FROM hamyar_state WHERE id = 1")
        if cur.fetchone() is None:
            legacy_db = os.path.join(BASE, "data", "db.json")
            data = default_db()
            if os.path.isfile(legacy_db):
                try:
                    with open(legacy_db, encoding="utf-8") as f: data = json.load(f)
                except Exception: pass
            cur.execute("INSERT INTO hamyar_state (id, data) VALUES (1, %s) ON CONFLICT (id) DO NOTHING", (Jsonb(data),))
            legacy_audio = os.path.join(BASE, "data", "audio")
            if os.path.isdir(legacy_audio):
                for filename in os.listdir(legacy_audio):
                    path = os.path.join(legacy_audio, filename)
                    if os.path.isfile(path):
                        with open(path, "rb") as f: raw = f.read()
                        ext = os.path.splitext(filename)[1].lower()
                        mime = {".webm":"audio/webm",".m4a":"audio/mp4",".ogg":"audio/ogg",".wav":"audio/wav",".mp3":"audio/mpeg"}.get(ext,"application/octet-stream")
                        cur.execute("INSERT INTO hamyar_audio(filename,content,mime) VALUES(%s,%s,%s) ON CONFLICT(filename) DO NOTHING", (filename, raw, mime))

def store_audio(filename, raw, mime):
    conn = pg_connect()
    if conn:
        try:
            with conn:
                ensure_pg(conn)
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO hamyar_audio(filename,content,mime) VALUES(%s,%s,%s) ON CONFLICT(filename) DO UPDATE SET content=EXCLUDED.content,mime=EXCLUDED.mime", (filename, raw, mime))
        finally: conn.close()
        return
    audio_dir = os.path.join(DATA_DIR, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    with open(os.path.join(audio_dir, filename), "wb") as f: f.write(raw)

def read_audio(filename):
    conn = pg_connect()
    if conn:
        try:
            with conn:
                ensure_pg(conn)
                with conn.cursor() as cur:
                    cur.execute("SELECT content,mime FROM hamyar_audio WHERE filename=%s", (filename,))
                    row = cur.fetchone()
                    return (bytes(row[0]), row[1]) if row else None
        finally: conn.close()
    path = os.path.join(DATA_DIR, "audio", os.path.basename(filename))
    if not os.path.isfile(path): return None
    with open(path, "rb") as f: return f.read(), "application/octet-stream"

def remove_audio(filename):
    conn = pg_connect()
    if conn:
        try:
            with conn:
                ensure_pg(conn)
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM hamyar_audio WHERE filename=%s", (filename,))
        finally: conn.close()
        return
    path = os.path.join(DATA_DIR, "audio", os.path.basename(filename))
    if os.path.isfile(path): os.remove(path)

def load():
    conn = pg_connect()
    if conn:
        try:
            with conn:
                ensure_pg(conn)
                with conn.cursor() as cur:
                    cur.execute("SELECT data FROM hamyar_state WHERE id = 1")
                    row = cur.fetchone()
                    return row[0] if row else default_db()
        finally: conn.close()
    # Copy existing local data once when a Render persistent disk is mounted.
    legacy_db = os.path.join(BASE, "data", "db.json")
    legacy_audio = os.path.join(BASE, "data", "audio")
    if DB_PATH != legacy_db and not os.path.exists(DB_PATH) and os.path.isfile(legacy_db):
        os.makedirs(DATA_DIR, exist_ok=True)
        shutil.copy2(legacy_db, DB_PATH)
        if os.path.isdir(legacy_audio):
            target_audio = os.path.join(DATA_DIR, "audio")
            if not os.path.exists(target_audio):
                shutil.copytree(legacy_audio, target_audio)
    if not os.path.exists(DB_PATH):
        return default_db()
    with open(DB_PATH, encoding="utf-8") as f:
        return json.load(f)

def save(db):
    conn = pg_connect()
    if conn:
        from psycopg.types.json import Jsonb
        try:
            with conn:
                ensure_pg(conn)
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO hamyar_state (id,data) VALUES (1,%s) ON CONFLICT (id) DO UPDATE SET data=EXCLUDED.data", (Jsonb(db),))
        finally: conn.close()
        return
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(DB_PATH))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DB_PATH)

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
        filename = secrets.token_hex(16) + ext
        store_audio(filename, audio.read(), mime)
        item["audio_file"] = filename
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
        stored = read_audio(item["audio_file"])
        if not stored:
            return err("فایل صوتی در دسترس نیست؛ ممکن است فضای ذخیره‌سازی موقت پاک شده باشد.", 404)
        item.setdefault("audio_viewed_at", now())
        save(db)
        mime = item.get("audio_type", stored[1])
    return send_file(io.BytesIO(stored[0]), mimetype=mime, as_attachment=False)
@app.get("/api/track/<code>")
def track(code):
    # کد رهگیری به‌تنهایی برای پیگیری استفاده می‌شود؛ ارقام فارسی و عربی نیز پذیرفته می‌شوند.
    normalized = str(code or "").strip().upper()
    normalized = normalized.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    normalized = "".join(normalized.split())
    for r in load()["requests"]:
        if str(r.get("code", "")).strip().upper() == normalized:
            return jsonify(code=r["code"], status=r["status"], note=r.get("note", ""),
                           updated=r.get("updated", ""), subject=r.get("subject", ""),
                           message=r.get("message", ""), created=r.get("created", ""),
                           has_audio=bool(r.get("audio_file")))
    return err("این کد در فهرست درخواست‌ها پیدا نشد. کد رهگیری را دقیقاً مانند رسید ثبت درخواست وارد کنید.", 404)

@app.get("/api/track/<code>/audio")
def track_request_audio(code):
    # Playback by the request owner must not count as staff review or block deletion.
    for r in load()["requests"]:
        if r["code"] == code.strip().upper() and r.get("audio_file"):
            stored = read_audio(r["audio_file"])
            if not stored:
                return err("فایل صوتی در دسترس نیست؛ ممکن است فضای ذخیره‌سازی موقت پاک شده باشد.", 404)
            return send_file(io.BytesIO(stored[0]), mimetype=r.get("audio_type", stored[1]),
                             as_attachment=False)
    return err("برای این درخواست فایل صوتی در دسترس نیست.", 404)

@app.post("/api/feedback")
def feedback():
    d = request.get_json(silent=True) or {}
    contact = txt(d.get("contact"), 60)
    if d.get("type") not in FB_TYPES or not txt(d.get("message"), 2000):
        return err("نوع پیام و متن آن را وارد کنید.")
    if d.get("type") == "شکایت" and len(contact) < 7:
        return err("برای ثبت شکایت، شماره همراه معتبر را وارد کنید.")
    with LOCK:
        db = load()
        audio_token = secrets.token_urlsafe(32)
        delete_code = secrets.token_urlsafe(16)
        feedback_id = "FB-" + secrets.token_hex(4).upper()
        db["feedback"].append({"id": feedback_id, "type": d["type"], "message": txt(d.get("message"), 2000),
                               "contact": contact, "created": now(),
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
        filename = secrets.token_hex(16) + ext
        store_audio(filename, audio.read(), mime)
        item["audio_file"] = filename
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
        except OSError:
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
        stored = read_audio(item["audio_file"])
        if not stored:
            return err("فایل صوتی در دسترس نیست؛ ممکن است فضای ذخیره‌سازی موقت پاک شده باشد.", 404)
        item.setdefault("audio_viewed_at", now())
        save(db)
        mime = item.get("audio_type", stored[1])
    return send_file(io.BytesIO(stored[0]), mimetype=mime, as_attachment=False)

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
