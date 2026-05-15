import os
import re
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path

import markdown
from flask import Flask, abort, g, jsonify, redirect, render_template, request, send_from_directory, url_for
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "nodeblk.db"
UPLOADS_DIR = BASE_DIR / "uploads" / "guides"
IMAGES_DIR = BASE_DIR / "uploads" / "images"
BACKUP_DIR = BASE_DIR / "backups"
ALLOWED_PDF_EXTENSIONS = {"pdf"}
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "svg"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("NODEBLK_SECRET", "change-this-nodeblk-secret")
app.config["MAX_CONTENT_LENGTH"] = 75 * 1024 * 1024
IP_REVEAL_PASSWORD_HASH = os.environ.get("NODEBLK_IP_PASSWORD_HASH") or generate_password_hash(os.environ.get("NODEBLK_IP_PASSWORD", "nodeblk"))

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
IMAGES_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_GUIDES = [
    ("Power Outage", "power-outage", "Power", "HIGH", "Steps for staying safe during grid failure.", """# Power Outage Guide\n\n## First 10 Minutes\n- Check on people first.\n- Turn off sensitive electronics.\n- Use flashlights instead of candles.\n- Keep refrigerator/freezer doors closed.\n\n## Power Safety\n- Never run generators indoors.\n- Keep generators away from doors and windows.\n- Use surge protection when power returns.\n"""),
    ("Flood Response", "flood-response", "Flood", "HIGH", "What to do before, during, and after flooding.", """# Flood Response Guide\n\n## Immediate Action\n- Move to higher ground.\n- Do not walk or drive through flood water.\n- Avoid downed wires and unknown water depth.\n\n## Protect Supplies\n- Move batteries and electronics upward.\n- Place documents in waterproof bags.\n"""),
    ("First Aid", "first-aid", "Medical", "HIGH", "Basic first aid reminders for emergency response.", """# First Aid Guide\n\n## Safety First\n- Make sure the area is safe before helping.\n- Call emergency services when possible.\n- Use gloves or barriers if available.\n\n## Bleeding\n- Apply direct pressure with clean cloth.\n- Elevate the wound if possible.\n"""),
    ("Food + Water", "food-water", "Supplies", "MEDIUM", "Water, food, sanitation, and supply planning.", """# Food + Water Guide\n\n## Water\n- Store at least one gallon per person per day.\n- Prioritize drinking water first.\n- Boil water when advised by authorities.\n\n## Food\n- Use refrigerator food first, then freezer food, then shelf-stable supplies.\n"""),
    ("Radio / Mesh", "radio-mesh", "Comms", "MEDIUM", "Local radio and mesh communication guidance.", """# Radio / Mesh Guide\n\n## Local Comms Plan\n- Pick a family check-in time.\n- Keep messages short.\n- Keep mesh nodes elevated.\n\n## Radio Notes\n- Write down local emergency frequencies.\n- Test equipment before storms.\n"""),
    ("Device Setup", "device-setup", "NodeBlk", "LOW", "How to connect and use the NodeBlk hub.", """# Device Setup Guide\n\n## Connect to the Hub\n1. Open Wi-Fi settings.\n2. Join `NODEBLK-HUB`.\n3. Open a browser.\n4. Visit `http://192.168.4.1:5000`.\n"""),
    ("Entertainment / Kodi", "entertainment-kodi", "Entertainment", "LOW", "How to use the offline entertainment library through Kodi.", """# Entertainment / Kodi Guide\n\n## Purpose\nUse this guide when the hub is being used as an off-grid morale station. The movie and documentary library should be stored locally on the Pi, USB drive, or SSD and played through Kodi.\n\n## Suggested Setup\n- Install Kodi on the Pi or a connected media device.\n- Store media in `/library/movies`, `/library/documentaries`, and `/library/books`.\n- Keep family-safe and emergency-use content organized by folder.\n\n## During an Outage\n- Use entertainment only after safety checks are complete.\n- Preserve power by lowering screen brightness and limiting playback time.\n"""),
    ("Offline Maps", "offline-maps", "Maps", "HIGH", "How to access stored maps when internet service is unavailable.", """# Offline Maps Guide\n\n## Use Case\nOffline maps help people locate shelters, hospitals, evacuation routes, supply points, and family meetup locations when the internet is down.\n\n## Recommended Files\n- Neighborhood PDF maps\n- Evacuation maps\n- Shelter location maps\n- Offline map exports from tools such as Organic Maps or OpenStreetMap-based apps\n"""),
]


def slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "guide"


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def ensure_column(db, table, column, definition):
    columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in columns:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    db = get_db()
    db.execute("""
        CREATE TABLE IF NOT EXISTS guides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'LOW',
            summary TEXT NOT NULL DEFAULT '',
            content_md TEXT NOT NULL DEFAULT '',
            pdf_filename TEXT DEFAULT '',
            pdf_original_name TEXT DEFAULT '',
            image_filename TEXT DEFAULT '',
            image_original_name TEXT DEFAULT '',
            is_featured INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    for col, definition in [
        ("pdf_filename", "TEXT DEFAULT ''"),
        ("pdf_original_name", "TEXT DEFAULT ''"),
        ("image_filename", "TEXT DEFAULT ''"),
        ("image_original_name", "TEXT DEFAULT ''"),
        ("is_featured", "INTEGER NOT NULL DEFAULT 0"),
    ]:
        ensure_column(db, "guides", col, definition)
    db.commit()

    existing_slugs = {r[0] for r in db.execute("SELECT slug FROM guides").fetchall()}
    now = datetime.utcnow().isoformat(timespec="seconds")
    for title, slug, category, priority, summary, content in DEFAULT_GUIDES:
        if slug not in existing_slugs:
            db.execute("""INSERT INTO guides
            (title, slug, category, priority, summary, content_md, is_featured, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (title, slug, category, priority, summary, content, 1, now, now))
    db.commit()


def allowed_ext(filename, allowed):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed


def save_file(file_storage, slug, target_dir, allowed, suffix):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_ext(file_storage.filename, allowed):
        abort(400, f"Unsupported file type for {suffix} upload.")
    original = secure_filename(file_storage.filename)
    ext = original.rsplit(".", 1)[1].lower()
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    stored_name = f"{slugify(slug)}-{timestamp}.{ext}"
    file_storage.save(target_dir / stored_name)
    return stored_name, original


def delete_file(target_dir, filename):
    if filename:
        try:
            (target_dir / filename).unlink(missing_ok=True)
        except Exception:
            pass


def run_cmd(cmd):
    try:
        return subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "Unavailable"


def system_status():
    wifi = run_cmd("iwgetid -r")
    ip = run_cmd("hostname -I | awk '{print $1}'")
    bt = run_cmd("rfkill list bluetooth | grep -i 'Soft blocked' | head -1 | awk '{print $3}'")
    disk = run_cmd("df -h / | awk 'NR==2 {print $4 \" free / \" $2}'")
    return {
        "wifi": wifi if wifi and wifi != "Unavailable" else "NODEBLK-HUB / Local AP",
        "ip": ip if ip and ip != "Unavailable" else "192.168.4.1",
        "bluetooth": "On" if bt == "no" else ("Off" if bt == "yes" else "Unavailable"),
        "disk": disk if disk else "Unavailable",
        "mode": "Local-first / Offline ready",
    }


@app.before_request
def ensure_db():
    init_db()


@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    db = get_db()
    params, where = [], []
    if q:
        where.append("(title LIKE ? OR summary LIKE ? OR category LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
    if category:
        where.append("category = ?")
        params.append(category)
    sql = "SELECT * FROM guides"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY is_featured DESC, CASE priority WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END, title ASC"
    guides = db.execute(sql, params).fetchall()
    categories = db.execute("SELECT DISTINCT category FROM guides ORDER BY category ASC").fetchall()
    return render_template("index.html", guides=guides, categories=categories, q=q, selected_category=category, status=system_status())


@app.route("/guide/<slug>")
def guide(slug):
    row = get_db().execute("SELECT * FROM guides WHERE slug = ?", (slug,)).fetchone()
    if not row:
        abort(404)
    html = markdown.markdown(row["content_md"] or "", extensions=["extra", "toc", "tables"])
    return render_template("guide.html", guide=row, guide_html=html, status=system_status())


@app.route("/admin")
def admin():
    guides = get_db().execute("SELECT * FROM guides ORDER BY updated_at DESC").fetchall()
    return render_template("admin.html", guides=guides)


def write_guide_from_form(db, guide=None):
    now = datetime.utcnow().isoformat(timespec="seconds")
    title = request.form["title"].strip()
    slug = slugify(request.form.get("slug") or title)
    pdf_data = save_file(request.files.get("pdf_file"), slug, UPLOADS_DIR, ALLOWED_PDF_EXTENSIONS, "PDF")
    img_data = save_file(request.files.get("image_file"), slug, IMAGES_DIR, ALLOWED_IMAGE_EXTENSIONS, "image")
    remove_pdf = request.form.get("remove_pdf") == "on"
    remove_img = request.form.get("remove_image") == "on"
    pdf_filename = guide["pdf_filename"] if guide else ""
    pdf_original = guide["pdf_original_name"] if guide else ""
    image_filename = guide["image_filename"] if guide else ""
    image_original = guide["image_original_name"] if guide else ""
    if remove_pdf:
        delete_file(UPLOADS_DIR, pdf_filename); pdf_filename = pdf_original = ""
    if remove_img:
        delete_file(IMAGES_DIR, image_filename); image_filename = image_original = ""
    if pdf_data:
        delete_file(UPLOADS_DIR, pdf_filename); pdf_filename, pdf_original = pdf_data
    if img_data:
        delete_file(IMAGES_DIR, image_filename); image_filename, image_original = img_data
    values = (
        title, slug, request.form["category"].strip(), request.form.get("priority", "LOW"),
        request.form.get("summary", "").strip(), request.form.get("content_md", "").strip(),
        pdf_filename, pdf_original, image_filename, image_original,
        1 if request.form.get("is_featured") else 0, now
    )
    if guide:
        db.execute("""UPDATE guides SET title=?, slug=?, category=?, priority=?, summary=?, content_md=?,
        pdf_filename=?, pdf_original_name=?, image_filename=?, image_original_name=?, is_featured=?, updated_at=? WHERE id=?""", values + (guide["id"],))
    else:
        db.execute("""INSERT INTO guides
        (title, slug, category, priority, summary, content_md, pdf_filename, pdf_original_name, image_filename, image_original_name, is_featured, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", values + (now,))
    db.commit()


@app.route("/admin/new", methods=["GET", "POST"])
def admin_new():
    if request.method == "POST":
        try:
            write_guide_from_form(get_db())
        except sqlite3.IntegrityError:
            abort(400, "A guide with this slug already exists. Please choose a unique slug.")
        return redirect(url_for("admin"))
    return render_template("edit_guide.html", guide=None, action="Create Guide")



    # Editing the route fot he post to get the guide


@app.route("/admin/edit/<int:guide_id>", methods=["GET", "POST"])
def admin_edit(guide_id):
    db = get_db()
    guide = db.execute("SELECT * FROM guides WHERE id = ?", (guide_id,)).fetchone()
    if not guide:
        abort(404)
    if request.method == "POST":
        try:
            write_guide_from_form(db, guide)
        except sqlite3.IntegrityError:
            abort(400, "A guide with this slug already exists. Please choose a unique slug.")
        return redirect(url_for("admin"))
    return render_template("edit_guide.html", guide=guide, action="Update Guide")


@app.post("/admin/delete/<int:guide_id>")
def admin_delete(guide_id):
    db = get_db()
    guide = db.execute("SELECT * FROM guides WHERE id = ?", (guide_id,)).fetchone()
    if not guide:
        abort(404)
    delete_file(UPLOADS_DIR, guide["pdf_filename"])
    delete_file(IMAGES_DIR, guide["image_filename"])
    db.execute("DELETE FROM guides WHERE id = ?", (guide_id,))
    db.commit()
    return redirect(url_for("admin"))


@app.route("/guide/<slug>/pdf")
def guide_pdf(slug):
    row = get_db().execute("SELECT * FROM guides WHERE slug = ?", (slug,)).fetchone()
    if not row or not row["pdf_filename"]:
        abort(404)
    return send_from_directory(UPLOADS_DIR, row["pdf_filename"], as_attachment=False, download_name=row["pdf_original_name"] or row["pdf_filename"])


@app.route("/guide/<slug>/pdf/download")
def guide_pdf_download(slug):
    row = get_db().execute("SELECT * FROM guides WHERE slug = ?", (slug,)).fetchone()
    if not row or not row["pdf_filename"]:
        abort(404)
    return send_from_directory(UPLOADS_DIR, row["pdf_filename"], as_attachment=True, download_name=row["pdf_original_name"] or row["pdf_filename"])


@app.route("/guide-image/<filename>")
def guide_image(filename):
    return send_from_directory(IMAGES_DIR, filename, as_attachment=False)


@app.post("/api/reveal-ip")
def reveal_ip():
    password = (request.json or {}).get("password", "")
    if check_password_hash(IP_REVEAL_PASSWORD_HASH, password):
        return jsonify({"ok": True, "ip": system_status()["ip"]})
    return jsonify({"ok": False, "error": "Incorrect password"}), 403


@app.route("/api/guides")
def api_guides():
    rows = get_db().execute("SELECT id,title,slug,category,priority,summary,pdf_filename,pdf_original_name,image_filename,is_featured,updated_at FROM guides ORDER BY title ASC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/status")
def api_status():
    return jsonify(system_status())


@app.route("/health")
def health():
    return jsonify({"ok": True, "service": "nodeblk-hub", "time": datetime.utcnow().isoformat(timespec="seconds")})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
