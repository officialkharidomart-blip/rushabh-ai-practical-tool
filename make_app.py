from pathlib import Path

BASE_DIR = Path(r"C:\AutoPracticalTool")
TEMPLATES_DIR = BASE_DIR / "templates"
SOUNDS_DIR = BASE_DIR / "sounds"
GUIDES_DIR = BASE_DIR / "static" / "drive_guide"

app_code = r'''import base64
import datetime
import io
import json
import os
import re
import urllib.request
from pathlib import Path
from flask import Flask, request, render_template, send_file
from PIL import Image, ImageOps
import img2pdf

BASE_DIR = Path(__file__).resolve().parent
SOUNDS_DIR = BASE_DIR / "sounds"
GUIDES_DIR = BASE_DIR / "static" / "drive_guide"
app = Flask(__name__, template_folder=str(BASE_DIR / "templates"), static_folder=str(BASE_DIR / "static"))

DEFAULT_WIN_DIR = Path(r"C:\Users\BHAVSAR RUSHABH\Desktop\PracticalPDFs")
if os.name == "nt" and DEFAULT_WIN_DIR.parent.exists():
    OUTPUT_PDF_DIR = DEFAULT_WIN_DIR
else:
    OUTPUT_PDF_DIR = BASE_DIR / "generated_pdfs"

PROFILES_FILE = BASE_DIR / "profiles.json"
META_FILE = BASE_DIR / "pdf_meta.json"
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbwl0QiXxOzSixBTHNFgyilH9UCPizRQKeRpMSSEvHgf7dUIWa4frwFGRlHDTpO1GVYZ3A/exec"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def load_profiles():
    if not PROFILES_FILE.exists():
        PROFILES_FILE.write_text("{}", encoding="utf-8")
    try:
        raw = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, list):
            migrated = {}
            for item in raw:
                em = normalize_email(item.get("email", ""))
                if em:
                    migrated[em] = {
                        "email": em,
                        "name": item.get("name", ""),
                        "folder_name": item.get("folder_name", ""),
                        "folder_link": item.get("folder_link", ""),
                        "folder_id": item.get("folder_id", ""),
                    }
            save_profiles(migrated)
            return migrated
    except Exception:
        pass
    return {}


def save_profiles(profiles_map: dict):
    PROFILES_FILE.write_text(json.dumps(profiles_map, indent=2, ensure_ascii=False), encoding="utf-8")


def load_meta():
    if not META_FILE.exists():
        META_FILE.write_text("{}", encoding="utf-8")
    try:
        data = json.loads(META_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_meta(meta_map: dict):
    META_FILE.write_text(json.dumps(meta_map, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize_folder_id(val: str) -> str:
    s = (val or "").strip()
    m = re.search(r"/folders/([a-zA-Z0-9_-]+)", s)
    if m:
        return m.group(1)
    m2 = re.search(r"[?&]id=([a-zA-Z0-9_-]+)", s)
    if m2:
        return m2.group(1)
    return s


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned.lower().endswith(".pdf"):
        cleaned += ".pdf"
    return cleaned


def safe_pdf_path(filename: str) -> Path:
    clean = Path(filename).name
    target = (OUTPUT_PDF_DIR / clean).resolve()
    if target.parent != OUTPUT_PDF_DIR.resolve() or target.suffix.lower() != ".pdf":
        raise ValueError("Invalid PDF filename")
    return target


def image_bytes_to_white_bg_pdf(raw_img_bytes: bytes) -> bytes:
    with Image.open(io.BytesIO(raw_img_bytes)) as opened:
        img = ImageOps.exif_transpose(opened)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            composited = Image.alpha_composite(white_bg, rgba).convert("RGB")
        else:
            composited = img.convert("RGB")

        margin = max(24, int(min(composited.width, composited.height) * 0.03))
        framed = Image.new(
            "RGB",
            (composited.width + margin * 2, composited.height + margin * 2),
            (255, 255, 255),
        )
        framed.paste(composited, (margin, margin))

        jpg_buf = io.BytesIO()
        framed.save(jpg_buf, format="JPEG", quality=95, optimize=True)
        return img2pdf.convert(jpg_buf.getvalue())


def resolve_sound_file() -> Path | None:
    SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    candidates = [
        SOUNDS_DIR / "upload_done.mp3",
        SOUNDS_DIR / "upload_done",
    ]
    for p in candidates:
        if p.exists() and p.is_file() and p.stat().st_size > 0:
            return p
    for p in SOUNDS_DIR.iterdir():
        if p.is_file() and p.stat().st_size > 0 and p.stem.lower() == "upload_done":
            return p
    return None


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/sound-mp3", methods=["GET"])
def sound_mp3_route():
    mp3_path = resolve_sound_file()
    if mp3_path:
        return send_file(
            io.BytesIO(mp3_path.read_bytes()),
            mimetype="audio/mpeg",
            as_attachment=False,
            download_name="upload_done.mp3",
        )
    return "", 404


@app.route("/student-session", methods=["POST"])
def student_session_route():
    data = request.get_json(force=True)
    email = normalize_email(data.get("email", ""))
    if not email or "@" not in email:
        return {"error": "કૃપા કરીને માન્ય Email ID નાખો."}, 400
    profiles = load_profiles()
    profile = profiles.get(email)
    return {"ok": True, "email": email, "profile": profile}


@app.route("/save-student-profile", methods=["POST"])
def save_student_profile_route():
    data = request.get_json(force=True)
    email = normalize_email(data.get("email", ""))
    name = str(data.get("name", "")).strip()
    folder_name = str(data.get("folder_name", "")).strip()
    folder_link = str(data.get("folder_link", "")).strip()
    folder_id = normalize_folder_id(folder_link)

    if not email or "@" not in email:
        return {"error": "માન્ય Mail ID જરૂરી છે."}, 400
    if not folder_id:
        return {"error": "Drive Folder Link અથવા Folder ID જરૂરી છે."}, 400

    profiles = load_profiles()
    profiles[email] = {
        "email": email,
        "name": name,
        "folder_name": folder_name,
        "folder_link": folder_link,
        "folder_id": folder_id,
    }
    save_profiles(profiles)
    return {"ok": True, "profile": profiles[email]}


@app.route("/build-pdf", methods=["POST"])
def build_pdf_route():
    try:
        data = request.get_json(force=True)
        owner_email = normalize_email(data.get("owner_email", ""))
        if not owner_email or "@" not in owner_email:
            return {"error": "Privacy માટે પહેલાં તમારી Mail ID દાખલ કરો."}, 400

        p_num = str(data.get("practical_num", "")).strip()
        student_name = str(data.get("student_name", "")).strip()
        folder_name = str(data.get("folder_name", "")).strip()
        source_type = str(data.get("source_type", "image")).strip()
        file_data = data.get("file_data", "")

        if not p_num or "," not in file_data:
            return {"error": "Practical Number અને Screenshot અથવા File બંને જરૂરી છે."}, 400

        base_label = student_name or folder_name or owner_email.split("@")[0]
        raw_name = f"{base_label} PRACTICAL - {p_num}.pdf"
        filename = sanitize_filename(raw_name)

        raw_bytes = base64.b64decode(file_data.split(",", 1)[1])
        if source_type == "pdf":
            pdf_bytes = raw_bytes
        else:
            pdf_bytes = image_bytes_to_white_bg_pdf(raw_bytes)

        OUTPUT_PDF_DIR.mkdir(parents=True, exist_ok=True)
        out_path = OUTPUT_PDF_DIR / filename
        out_path.write_bytes(pdf_bytes)

        meta = load_meta()
        meta[filename] = {
            "owner_email": owner_email,
            "folder_id": normalize_folder_id(str(data.get("folder_id", ""))),
            "folder_name": folder_name,
            "uploaded": False,
            "uploaded_folder_name": "",
            "created_at": datetime.datetime.now().strftime("%d-%m-%Y %H:%M"),
        }
        save_meta(meta)

        return {"ok": True, "filename": filename}
    except Exception as e:
        return {"error": str(e)}, 500


@app.route("/delete-pdf", methods=["POST"])
def delete_pdf_route():
    try:
        data = request.get_json(force=True)
        owner_email = normalize_email(data.get("owner_email", ""))
        name = str(data.get("filename", "")).strip()
        if not owner_email:
            return {"error": "Mail ID જરૂરી છે."}, 400

        path = safe_pdf_path(name)
        meta = load_meta()
        info = meta.get(path.name)
        if not info or normalize_email(info.get("owner_email", "")) != owner_email:
            return {"error": "આ PDF remove કરવાની પરવાનગી નથી."}, 403

        if info.get("uploaded"):
            return {"error": "Upload થઈ ગયેલી PDF remove કરી શકાશે નહીં."}, 400

        if path.exists():
            path.unlink()

        if path.name in meta:
            del meta[path.name]
            save_meta(meta)

        return {"ok": True, "filename": path.name}
    except Exception as e:
        return {"error": str(e)}, 500


@app.route("/my-pdfs", methods=["GET"])
def my_pdfs_route():
    owner_email = normalize_email(request.args.get("email", ""))
    if not owner_email:
        return {"files": []}

    OUTPUT_PDF_DIR.mkdir(parents=True, exist_ok=True)
    meta = load_meta()
    files = []

    for p in sorted(OUTPUT_PDF_DIR.glob("*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True):
        info = meta.get(p.name)
        if not info or normalize_email(info.get("owner_email", "")) != owner_email:
            continue
        stat = p.stat()
        files.append({
            "name": p.name,
            "size_kb": max(1, round(stat.st_size / 1024)),
            "modified": datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%d-%m-%Y %H:%M"),
            "uploaded": bool(info.get("uploaded", False)),
            "uploaded_folder_name": info.get("uploaded_folder_name", ""),
        })

    return {"files": files}


@app.route("/download-pdf", methods=["GET"])
def download_pdf_route():
    name = request.args.get("name", "")
    path = safe_pdf_path(name)
    if not path.exists():
        return "File not found", 404
    return send_file(io.BytesIO(path.read_bytes()), mimetype="application/pdf", as_attachment=False, download_name=path.name)


@app.route("/upload-to-drive", methods=["POST"])
def upload_to_drive_route():
    try:
        data = request.get_json(force=True)
        owner_email = normalize_email(data.get("owner_email", ""))
        name = str(data.get("filename", "")).strip()
        folder_id = normalize_folder_id(str(data.get("folder_id", "")))

        if not owner_email:
            return {"error": "Mail ID જરૂરી છે."}, 400
        if not folder_id:
            return {"error": "Drive Folder Link અથવા Folder ID સેટ નથી."}, 400

        src = safe_pdf_path(name)
        if not src.exists():
            return {"error": "PDF ફાઈલ મળી નથી."}, 404

        payload = json.dumps({
            "filename": src.name,
            "base64Data": base64.b64encode(src.read_bytes()).decode("ascii"),
            "folderId": folder_id,
            "userEmail": owner_email,
        }).encode("utf-8")

        req = urllib.request.Request(
            APPS_SCRIPT_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        if not result.get("ok"):
            return {"error": result.get("error", "Drive upload error")}, 500

        uploaded_folder = result.get("folderName", "")
        meta = load_meta()
        if src.name in meta:
            meta[src.name]["uploaded"] = True
            meta[src.name]["uploaded_folder_name"] = uploaded_folder
            save_meta(meta)

        return {
            "ok": True,
            "filename": src.name,
            "url": result.get("url", ""),
            "folderName": uploaded_folder,
            "userEmail": owner_email,
        }
    except Exception as e:
        return {"error": str(e)}, 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
'''

html_code = r'''<!DOCTYPE html>
<html lang="gu">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rushabh's Python AI Tool — Practical PDF & Drive Hub</title>
    <style>
        :root {
            --canvas-bg: #f6f4ef;
            --surface: #ffffff;
            --surface-soft: #fbfaf7;
            --ink-primary: #18181b;
            --ink-secondary: #52525b;
            --line: #e4e1d8;
            --line-strong: #cfc9ba;
            --royal: #3730a3;
            --amber: #b45309;
            --emerald: #047857;
            --emerald-bg: #d1fae5;
            --emerald-card: #ecfdf5;
            --emerald-border: #6ee7b7;
            --rose: #be123c;
            --rose-bg: #ffe4e6;
            --shadow-card: 0 12px 32px -12px rgba(24, 24, 27, 0.08), 0 2px 6px rgba(24, 24, 27, 0.04);
        }

        * { box-sizing: border-box; }

        body {
            margin: 0;
            min-height: 100vh;
            font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            background:
                radial-gradient(circle at 8% 4%, rgba(217, 119, 6, 0.10), transparent 34%),
                radial-gradient(circle at 92% 10%, rgba(55, 48, 163, 0.10), transparent 36%),
                var(--canvas-bg);
            color: var(--ink-primary);
            padding: 32px 18px 64px;
            display: flex;
            justify-content: center;
        }

        .container {
            width: 100%;
            max-width: 940px;
            display: flex;
            flex-direction: column;
            gap: 22px;
        }

        .hero {
            background: linear-gradient(120deg, #ffffff 0%, #fffbeb 56%, #eef2ff 100%);
            border: 1px solid var(--line-strong);
            border-radius: 22px;
            padding: 26px 30px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 16px;
            box-shadow: var(--shadow-card);
        }

        .brand-kicker {
            display: inline-block;
            font-size: 11.5px;
            font-weight: 800;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: var(--amber);
            margin-bottom: 6px;
        }

        .hero-title {
            margin: 0;
            font-size: 26px;
            font-weight: 800;
            color: var(--ink-primary);
            letter-spacing: -0.02em;
        }

        .hero-sub {
            margin: 6px 0 0;
            color: var(--ink-secondary);
            font-size: 13.5px;
        }

        .status-chip {
            padding: 9px 15px;
            border-radius: 999px;
            background: var(--emerald-bg);
            border: 1px solid #a7f3d0;
            color: var(--emerald);
            font-size: 12.5px;
            font-weight: 700;
        }

        .card {
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 22px;
            padding: 26px 28px;
            box-shadow: var(--shadow-card);
        }

        .card-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 12px;
            margin-bottom: 10px;
        }

        .card-head-left {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .step-num {
            width: 32px;
            height: 32px;
            border-radius: 10px;
            background: linear-gradient(135deg, var(--royal), #4f46e5);
            color: #ffffff;
            font-weight: 800;
            font-size: 14px;
            display: grid;
            place-items: center;
            flex-shrink: 0;
        }

        h2 {
            margin: 0;
            font-size: 18px;
            font-weight: 700;
            color: var(--ink-primary);
        }

        .desc {
            margin: 0 0 14px;
            color: var(--ink-secondary);
            font-size: 13.5px;
            line-height: 1.55;
        }

        .grid-2 {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
            gap: 14px;
        }

        label {
            display: block;
            margin-top: 12px;
            font-size: 13px;
            font-weight: 700;
            color: #27272a;
        }

        input[type="text"], input[type="email"] {
            width: 100%;
            margin-top: 6px;
            padding: 11px 14px;
            border-radius: 12px;
            border: 1px solid var(--line-strong);
            background: var(--surface-soft);
            color: var(--ink-primary);
            font-size: 14px;
            transition: border-color 0.18s, box-shadow 0.18s, background 0.18s;
        }

        input:focus {
            outline: none;
            background: #ffffff;
            border-color: var(--royal);
            box-shadow: 0 0 0 3px rgba(55, 48, 163, 0.14);
        }

        .btn-row {
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            margin-top: 16px;
            align-items: center;
        }

        button {
            border: none;
            border-radius: 12px;
            padding: 11px 18px;
            font-size: 14px;
            font-weight: 700;
            cursor: pointer;
            transition: transform 0.12s, filter 0.15s, opacity 0.15s;
        }

        button:active { transform: scale(0.98); }
        button:hover { filter: brightness(1.04); }
        button:disabled { opacity: 0.45; cursor: not-allowed; }

        .btn-royal {
            background: linear-gradient(135deg, var(--royal), #4f46e5);
            color: #ffffff;
        }

        .btn-paste {
            background: linear-gradient(135deg, #d97706, #b45309);
            color: #ffffff;
            padding: 12px 20px;
        }

        .btn-pc {
            background: #eef2ff;
            color: var(--royal);
            border: 1px solid #c7d2fe;
        }

        .btn-convert {
            background: linear-gradient(135deg, #059669, #047857);
            color: #ffffff;
        }

        .btn-remove-soft {
            background: var(--rose-bg);
            color: var(--rose);
            border: 1px solid #fecdd3;
        }

        .btn-remove-sm {
            background: var(--rose-bg);
            color: var(--rose);
            border: 1px solid #fecdd3;
            padding: 8px 12px;
            font-size: 12.5px;
            border-radius: 10px;
        }

        .btn-drive {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            background: linear-gradient(135deg, #059669, #047857);
            color: #ffffff;
            padding: 8px 14px;
            font-size: 13px;
            border-radius: 10px;
        }

        .btn-spinner {
            width: 14px;
            height: 14px;
            border: 2.4px solid rgba(255, 255, 255, 0.35);
            border-top-color: #ffffff;
            border-radius: 999px;
            animation: spinCircle 0.7s linear infinite;
            display: inline-block;
        }

        @keyframes spinCircle {
            to { transform: rotate(360deg); }
        }

        .live-summary {
            margin-top: 12px;
            padding: 11px 14px;
            border-radius: 12px;
            background: #fefce8;
            border: 1px solid #fde68a;
            color: #78350f;
            font-size: 13px;
        }

        .drop-box {
            margin-top: 14px;
            border: 2px dashed #c7d2fe;
            border-radius: 16px;
            padding: 22px;
            text-align: center;
            background: #fafaf9;
            cursor: pointer;
            transition: border-color 0.2s, background 0.2s;
        }

        .drop-box:hover, .drop-box.ready {
            border-color: #059669;
            background: #ecfdf5;
        }

        img#imgPreview {
            max-width: 100%;
            max-height: 290px;
            margin-top: 14px;
            border-radius: 10px;
            display: none;
            background: #ffffff;
            border: 1px solid var(--line-strong);
        }

        .file-pill {
            display: none;
            margin-top: 12px;
            padding: 10px 14px;
            border-radius: 10px;
            background: #eef2ff;
            color: var(--royal);
            font-size: 13px;
            font-weight: 700;
        }

        .filter-bar {
            display: inline-flex;
            gap: 8px;
            background: var(--surface-soft);
            padding: 5px;
            border-radius: 13px;
            border: 1px solid var(--line);
        }

        .filter-btn {
            padding: 7px 14px;
            font-size: 12.5px;
            border-radius: 9px;
            background: transparent;
            color: var(--ink-secondary);
        }

        .filter-btn.active {
            background: var(--royal);
            color: #ffffff;
        }

        .pdf-list {
            margin-top: 14px;
            display: flex;
            flex-direction: column;
            gap: 12px;
        }

        .pdf-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 14px;
            padding: 14px 16px;
            border-radius: 14px;
            background: var(--surface-soft);
            border: 1px solid var(--line);
            transition: background 0.2s, border-color 0.2s;
        }

        .pdf-row.is-uploaded {
            background: var(--emerald-card);
            border: 1.5px solid var(--emerald-border);
        }

        .pdf-name { font-weight: 700; color: var(--ink-primary); font-size: 14.5px; word-break: break-all; }
        .pdf-meta { font-size: 12px; color: var(--ink-secondary); margin-top: 4px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .pdf-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; flex-wrap: wrap; }

        .tag-uploaded {
            background: var(--emerald-bg);
            color: var(--emerald);
            border: 1px solid #6ee7b7;
            padding: 2px 9px;
            border-radius: 999px;
            font-weight: 700;
            font-size: 11.5px;
        }

        .tag-pending {
            background: #fef3c7;
            color: #92400e;
            border: 1px solid #fcd34d;
            padding: 2px 9px;
            border-radius: 999px;
            font-weight: 700;
            font-size: 11.5px;
        }

        .btn-open {
            text-decoration: none;
            color: var(--royal);
            font-size: 13px;
            font-weight: 700;
            padding: 8px 14px;
            border-radius: 10px;
            background: #eef2ff;
            border: 1px solid #c7d2fe;
        }

        .msg-ok {
            margin-top: 12px;
            padding: 11px 14px;
            border-radius: 12px;
            background: var(--emerald-bg);
            border: 1px solid #a7f3d0;
            color: var(--emerald);
            font-size: 13.5px;
            font-weight: 600;
        }

        .msg-err {
            margin-top: 12px;
            padding: 11px 14px;
            border-radius: 12px;
            background: var(--rose-bg);
            border: 1px solid #fecdd3;
            color: var(--rose);
            font-size: 13.5px;
            font-weight: 600;
        }

        .empty-state {
            padding: 16px;
            border-radius: 12px;
            background: var(--surface-soft);
            border: 1px dashed var(--line-strong);
            color: var(--ink-secondary);
            font-size: 13.5px;
        }

        /* Compact Modal Popup */
        .modal-backdrop {
            position: fixed;
            inset: 0;
            background: rgba(24, 24, 27, 0.45);
            backdrop-filter: blur(4px);
            display: none;
            align-items: center;
            justify-content: center;
            padding: 18px;
            z-index: 999;
        }

        .modal-backdrop.open { display: flex; }

        .modal-box {
            width: 100%;
            max-width: 420px;
            background: #ffffff;
            border: 1px solid var(--line-strong);
            border-radius: 22px;
            padding: 26px;
            text-align: center;
            box-shadow: 0 24px 60px rgba(0, 0, 0, 0.24);
        }

        .tick-circle {
            width: 68px;
            height: 68px;
            margin: 0 auto 14px;
            border-radius: 999px;
            background: var(--emerald-bg);
            border: 2px solid #34d399;
            display: grid;
            place-items: center;
            animation: popIn 0.28s cubic-bezier(0.22, 1, 0.36, 1);
        }

        .tick-svg {
            width: 36px;
            height: 36px;
            stroke: #059669;
            stroke-width: 3.4;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
            stroke-dasharray: 48;
            stroke-dashoffset: 48;
            animation: drawTick 0.42s ease forwards 0.08s;
        }

        @keyframes popIn {
            0% { transform: scale(0.5); opacity: 0; }
            100% { transform: scale(1); opacity: 1; }
        }

        @keyframes drawTick {
            to { stroke-dashoffset: 0; }
        }

        .modal-title {
            margin: 0;
            font-size: 20px;
            font-weight: 800;
            color: var(--ink-primary);
        }

        .modal-text {
            margin: 8px 0 0;
            font-size: 14px;
            color: var(--ink-secondary);
            line-height: 1.5;
        }

        /* Full-Screen Permission Guide Pop-up */
        .fullscreen-backdrop {
            position: fixed;
            inset: 0;
            width: 100vw;
            height: 100vh;
            background: rgba(246, 244, 239, 0.98);
            backdrop-filter: blur(8px);
            display: none;
            flex-direction: column;
            padding: 22px 20px 54px;
            overflow-y: auto;
            z-index: 2000;
        }

        .fullscreen-backdrop.open { display: flex; }

        .fs-top-bar {
            width: 100%;
            max-width: 980px;
            margin: 0 auto 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
        }

        .fs-badge {
            background: var(--rose-bg);
            color: var(--rose);
            border: 1px solid #fecdd3;
            padding: 7px 14px;
            border-radius: 999px;
            font-size: 12.5px;
            font-weight: 800;
        }

        .fs-close-btn {
            width: 44px;
            height: 44px;
            border-radius: 999px;
            padding: 0;
            background: #ffffff;
            color: var(--ink-primary);
            border: 1.5px solid var(--line-strong);
            font-size: 20px;
            line-height: 1;
            display: grid;
            place-items: center;
            box-shadow: 0 6px 18px rgba(0, 0, 0, 0.08);
        }

        .fs-card {
            width: 100%;
            max-width: 980px;
            margin: 0 auto;
            background: #ffffff;
            border: 1.5px solid var(--line-strong);
            border-radius: 24px;
            padding: 26px;
            box-shadow: var(--shadow-card);
        }

        .fs-title {
            margin: 0;
            font-size: 23px;
            font-weight: 800;
            color: var(--ink-primary);
        }

        .fs-sub {
            margin: 8px 0 18px;
            color: var(--ink-secondary);
            font-size: 14px;
            line-height: 1.55;
        }

        .arrow-flow {
            display: flex;
            align-items: center;
            justify-content: center;
            flex-wrap: wrap;
            gap: 10px;
            padding: 14px;
            border-radius: 16px;
            background: #fffbeb;
            border: 1px solid #fde68a;
            margin-bottom: 22px;
        }

        .flow-pill {
            background: #ffffff;
            border: 1.5px solid #f59e0b;
            color: #78350f;
            padding: 8px 13px;
            border-radius: 12px;
            font-size: 12.5px;
            font-weight: 800;
        }

        .flow-arrow {
            font-size: 20px;
            font-weight: 900;
            color: var(--royal);
        }

        .step-stack {
            display: flex;
            flex-direction: column;
            gap: 18px;
        }

        .step-block {
            border: 1.5px solid var(--line);
            border-radius: 18px;
            padding: 18px;
            background: var(--surface-soft);
        }

        .step-block-head {
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
            margin-bottom: 8px;
        }

        .step-pill-num {
            background: var(--royal);
            color: #ffffff;
            font-size: 12px;
            font-weight: 800;
            padding: 4px 11px;
            border-radius: 999px;
        }

        .step-arrow-badge {
            background: #fef3c7;
            border: 1px solid #f59e0b;
            color: #92400e;
            font-size: 12px;
            font-weight: 800;
            padding: 4px 10px;
            border-radius: 999px;
        }

        .step-block h4 {
            margin: 0;
            font-size: 16px;
            color: var(--ink-primary);
        }

        .step-block p {
            margin: 6px 0 12px;
            font-size: 13.5px;
            color: var(--ink-secondary);
            line-height: 1.5;
        }

        .step-svg-wrap {
            width: 100%;
            max-width: 780px;
            margin: 0 auto;
            border-radius: 14px;
            overflow: hidden;
            border: 1.5px solid var(--line-strong);
            background: #ffffff;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.07);
        }

        .step-svg-wrap svg {
            width: 100%;
            height: auto;
            display: block;
        }

        .fs-footer-bar {
            margin-top: 24px;
            padding-top: 16px;
            border-top: 1px solid var(--line);
            display: flex;
            justify-content: flex-end;
            gap: 12px;
        }
    </style>
</head>
<body>
<div class="container">

    <header class="hero">
        <div>
            <span class="brand-kicker">AI Practical &amp; Drive Suite</span>
            <h1 class="hero-title">Rushabh's Python AI Tool</h1>
            <p class="hero-sub">ચોખ્ખા White Background PDFs, Private Mail Vault &amp; Instant Drive Upload</p>
        </div>
        <div class="status-chip" id="sessionChip">Private Mode: Mail ID દાખલ કરો</div>
    </header>

    <section class="card">
        <div class="card-head">
            <div class="card-head-left">
                <div class="step-num">1</div>
                <h2>તમારી Mail ID, Name &amp; Drive Folder Setup</h2>
            </div>
        </div>
        <p class="desc">તમારી Mail ID નાખતાં જ તે Mail ID ની saved setup details આપમેળે લોડ થશે—વારંવાર લખવી નહીં પડે, અને બીજાનો data દેખાશે નહીં.</p>

        <label>તમારી Mail ID:</label>
        <div class="grid-2">
            <input type="email" id="stuEmail" placeholder="yourname@gmail.com" oninput="onEmailInput()">
            <div class="btn-row" style="margin-top: 6px;">
                <button type="button" class="btn-royal" id="btnLoadSession">Load My Setup</button>
            </div>
        </div>

        <div class="grid-2">
            <div>
                <label>તમારું Name (PDF નામમાં વપરાશે):</label>
                <input type="text" id="stuName" placeholder="દા.ત. RUSHABH" oninput="persistDraftAndPreview()">
            </div>
            <div>
                <label>Folder Name:</label>
                <input type="text" id="stuFolderName" placeholder="દા.ત. Electrical Practicals" oninput="persistDraftAndPreview()">
            </div>
        </div>

        <label>તમારો Google Drive Folder Link અથવા Folder ID:</label>
        <input type="text" id="stuFolderLink" placeholder="https://drive.google.com/drive/folders/..." oninput="persistDraftAndPreview()">

        <div class="btn-row">
            <button type="button" class="btn-royal" id="btnSaveSetup">Save My Setup</button>
        </div>
        <div id="setupStatus"></div>
    </section>

    <section class="card">
        <div class="card-head">
            <div class="card-head-left">
                <div class="step-num">2</div>
                <h2>Practical Number &amp; Screenshot / PC File -> White-BG PDF</h2>
            </div>
        </div>
        <p class="desc">નવા પ્રેક્ટિકલ માટે ફક્ત <b>Practical Number</b> બદલો. <b>Paste Screenshot</b> દબાવો (અથવા <b>Ctrl + V</b>), અથવા <b>Upload File from PC</b> પસંદ કરો. <b>Convert PDF</b> થયા પછી બોક્સ આપમેળે ખાલી થઈ જશે.</p>

        <label>Practical Number:</label>
        <input type="text" id="pracNum" placeholder="દા.ત. 1" oninput="refreshPreviewBar()">

        <div class="live-summary" id="liveSummary">પહેલાં તમારી Mail ID દાખલ કરો.</div>

        <div class="btn-row">
            <button type="button" class="btn-paste" id="btnPasteShot">Paste Screenshot</button>
            <button type="button" class="btn-pc" id="btnPickFile">Upload File from PC</button>
            <input type="file" id="pcFileInput" accept="image/*,application/pdf" style="display:none;">
            <button type="button" class="btn-convert" id="btnConvertPdf">Convert PDF</button>
            <button type="button" class="btn-remove-soft" id="btnClearSelection" onclick="clearCurrentSelection(false)" disabled>Remove</button>
        </div>

        <div class="drop-box" id="dropBox" tabindex="0">
            અહીં <b>Ctrl + V</b> થી Screenshot પેસ્ટ કરો અથવા <b>Paste Screenshot</b> બટન દબાવો
            <br><img id="imgPreview" alt="Screenshot Preview">
            <div class="file-pill" id="pcFilePill"></div>
        </div>

        <div id="convertStatus"></div>
    </section>

    <section class="card">
        <div class="card-head">
            <div class="card-head-left">
                <div class="step-num">3</div>
                <h2>તમારી બનેલી PDFs (All / Uploaded / Unuploaded)</h2>
            </div>
            <div class="filter-bar" role="tablist">
                <button type="button" class="filter-btn active" id="flt-all" onclick="setPdfFilter('all')">All</button>
                <button type="button" class="filter-btn" id="flt-uploaded" onclick="setPdfFilter('uploaded')">Uploaded</button>
                <button type="button" class="filter-btn" id="flt-unuploaded" onclick="setPdfFilter('unuploaded')">Unuploaded</button>
            </div>
        </div>

        <div id="myPdfList" class="pdf-list">
            <div class="empty-state">તમારી Mail ID દાખલ કર્યા પછી ફક્ત તમારી જ PDFs અહીં દેખાશે.</div>
        </div>
    </section>

</div>

<!-- Timed Tick Pop-up Modal -->
<div class="modal-backdrop" id="appModal">
    <div class="modal-box">
        <div id="modalVisual"></div>
        <h3 class="modal-title" id="modalTitle">Alert</h3>
        <p class="modal-text" id="modalText"></p>
        <div class="btn-row" id="modalActions" style="justify-content: center;"></div>
    </div>
</div>

<!-- Full-Screen Editor Permission Guide Pop-up -->
<div class="fullscreen-backdrop" id="editorGuideModal">
    <div class="fs-top-bar">
        <span class="fs-badge">Drive Editor Access Required</span>
        <button type="button" class="fs-close-btn" title="Close" onclick="closeEditorGuide()">✕</button>
    </div>

    <div class="fs-card">
        <h2 class="fs-title">Google Drive Folder માં Editor Access કેવી રીતે આપવું?</h2>
        <p class="fs-sub" id="editorGuideReason">
            તમારા Drive Folder માં PDF upload કરવા માટે folder પર <b>Editor</b> access હોવું જરૂરી છે. નીચેના visual steps અને arrows મુજબ કરો:
        </p>

        <div class="arrow-flow">
            <span class="flow-pill">1. My Drive Folder</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-pill">2. Folder Open કરો</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-pill">3. Folder Name ▾ &gt; Share</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-pill">4. Anyone with the link</span>
            <span class="flow-arrow">➔</span>
            <span class="flow-pill">5. Role: Editor &gt; Done</span>
        </div>

        <div class="step-stack">
            <div class="step-block">
                <div class="step-block-head">
                    <span class="step-pill-num">STEP 1</span>
                    <span class="step-arrow-badge">My Drive ➔ Folder</span>
                    <h4>તમારું Google Drive Folder શોધો અને Open કરો</h4>
                </div>
                <p>Google Drive માં <b>My Drive</b> ખોલી તમારું folder (દા.ત. <code>EXAMPLE</code>) double-click કરી open કરો.</p>
                <div class="step-svg-wrap">
                    <svg viewBox="0 0 780 180" xmlns="http://www.w3.org/2000/svg">
                        <rect width="780" height="180" fill="#ffffff"/>
                        <rect x="0" y="0" width="185" height="180" fill="#f8fafc"/>
                        <rect x="14" y="54" width="158" height="34" rx="17" fill="#dbeafe"/>
                        <text x="42" y="76" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700" fill="#1e3a8a">My Drive</text>
                        <text x="215" y="34" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#18181b">My Drive ▾</text>
                        <line x1="215" y1="68" x2="750" y2="68" stroke="#e5e7eb" stroke-width="1.5"/>
                        <rect x="215" y="78" width="535" height="44" rx="10" fill="#eff6ff" stroke="#3b82f6" stroke-width="2"/>
                        <path d="M232 93h12l3 4h15v13h-30z" fill="#5f6368"/>
                        <text x="274" y="105" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#18181b">EXAMPLE</text>
                        <text x="510" y="105" font-family="Segoe UI, sans-serif" font-size="13" fill="#52525b">me</text>
                        <path d="M620 100 L682 100" stroke="#dc2626" stroke-width="4" stroke-linecap="round"/>
                        <polygon points="682,92 698,100 682,108" fill="#dc2626"/>
                        <rect x="550" y="132" width="195" height="30" rx="8" fill="#fef2f2" stroke="#fca5a5"/>
                        <text x="562" y="152" font-family="Segoe UI, sans-serif" font-size="12" font-weight="800" fill="#b91c1c">➔ 1. Folder Open કરો</text>
                    </svg>
                </div>
            </div>

            <div class="step-block">
                <div class="step-block-head">
                    <span class="step-pill-num">STEP 2</span>
                    <span class="step-arrow-badge">Folder Open ➔ Folder Name ▾</span>
                    <h4>Folder અંદર જઈ ઉપર Folder નામ પર ક્લિક કરો</h4>
                </div>
                <p>Folder open થયા પછી ઉપર <code>My Drive &gt; EXAMPLE ▾</code> દેખાશે, તેના drop-down arrow/નામ પર ક્લિક કરો.</p>
                <div class="step-svg-wrap">
                    <svg viewBox="0 0 780 150" xmlns="http://www.w3.org/2000/svg">
                        <rect width="780" height="150" fill="#ffffff"/>
                        <text x="36" y="44" font-family="Segoe UI, sans-serif" font-size="17" font-weight="600" fill="#3f3f46">My Drive   &gt;</text>
                        <rect x="148" y="18" width="150" height="40" rx="10" fill="#f3f4f6" stroke="#2563eb" stroke-width="2"/>
                        <text x="162" y="44" font-family="Segoe UI, sans-serif" font-size="17" font-weight="800" fill="#18181b">EXAMPLE  ▾</text>
                        <path d="M223 66 L223 102" stroke="#dc2626" stroke-width="4" stroke-linecap="round"/>
                        <polygon points="215,102 223,118 231,102" fill="#dc2626"/>
                        <rect x="115" y="120" width="225" height="24" rx="7" fill="#fef2f2" stroke="#fca5a5"/>
                        <text x="126" y="136" font-family="Segoe UI, sans-serif" font-size="12" font-weight="800" fill="#b91c1c">➔ 2. અહીં Click કરો</text>
                    </svg>
                </div>
            </div>

            <div class="step-block">
                <div class="step-block-head">
                    <span class="step-pill-num">STEP 3</span>
                    <span class="step-arrow-badge">Menu ➔ Share ➔ Share</span>
                    <h4>Share મેનૂ ખોલો</h4>
                </div>
                <p>ખુલેલા drop-down મેનૂમાં <b>Share</b> પર જઈ <b>Share</b> પર ક્લિક કરો.</p>
                <div class="step-svg-wrap">
                    <svg viewBox="0 0 780 215" xmlns="http://www.w3.org/2000/svg">
                        <rect width="780" height="215" fill="#ffffff"/>
                        <rect x="120" y="14" width="265" height="186" rx="10" fill="#ffffff" stroke="#d4d4d8" stroke-width="1.5"/>
                        <text x="160" y="42" font-family="Segoe UI, sans-serif" font-size="13" fill="#27272a">New folder</text>
                        <text x="160" y="74" font-family="Segoe UI, sans-serif" font-size="13" fill="#27272a">Download</text>
                        <text x="160" y="106" font-family="Segoe UI, sans-serif" font-size="13" fill="#27272a">Rename</text>
                        <rect x="121" y="120" width="263" height="34" fill="#e4e4e7"/>
                        <text x="160" y="142" font-family="Segoe UI, sans-serif" font-size="13.5" font-weight="800" fill="#18181b">Share            ▸</text>
                        <rect x="392" y="116" width="220" height="72" rx="10" fill="#ffffff" stroke="#2563eb" stroke-width="2"/>
                        <rect x="396" y="120" width="212" height="30" rx="6" fill="#eff6ff"/>
                        <text x="434" y="140" font-family="Segoe UI, sans-serif" font-size="13" font-weight="800" fill="#1d4ed8">Share</text>
                        <text x="434" y="172" font-family="Segoe UI, sans-serif" font-size="13" fill="#27272a">Copy link</text>
                        <path d="M622 135 L666 135" stroke="#dc2626" stroke-width="4" stroke-linecap="round"/>
                        <polygon points="666,127 682,135 666,143" fill="#dc2626"/>
                        <text x="688" y="140" font-family="Segoe UI, sans-serif" font-size="12" font-weight="800" fill="#b91c1c">3. Share</text>
                    </svg>
                </div>
            </div>

            <div class="step-block">
                <div class="step-block-head">
                    <span class="step-pill-num">STEP 4</span>
                    <span class="step-arrow-badge">General access ➔ Anyone with the link</span>
                    <h4>General access માં "Anyone with the link" પસંદ કરો</h4>
                </div>
                <p>Share dialog માં <b>General access</b> હેઠળ <b>Restricted</b> ને બદલે <b>Anyone with the link</b> પસંદ કરો.</p>
                <div class="step-svg-wrap">
                    <svg viewBox="0 0 780 220" xmlns="http://www.w3.org/2000/svg">
                        <rect width="780" height="220" fill="#ffffff"/>
                        <text x="36" y="34" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#27272a">General access</text>
                        <circle cx="58" cy="70" r="16" fill="#e4e4e7"/>
                        <text x="86" y="68" font-family="Segoe UI, sans-serif" font-size="13.5" font-weight="700" fill="#18181b">Restricted ▾</text>
                        <rect x="82" y="84" width="235" height="92" rx="10" fill="#ffffff" stroke="#d4d4d8" stroke-width="1.5"/>
                        <text x="116" y="114" font-family="Segoe UI, sans-serif" font-size="13.5" fill="#27272a">Restricted</text>
                        <rect x="86" y="128" width="227" height="38" rx="7" fill="#eff6ff" stroke="#2563eb" stroke-width="2"/>
                        <text x="116" y="152" font-family="Segoe UI, sans-serif" font-size="13.5" font-weight="800" fill="#1d4ed8">Anyone with the link</text>
                        <path d="M326 147 L380 147" stroke="#dc2626" stroke-width="4" stroke-linecap="round"/>
                        <polygon points="380,139 396,147 380,155" fill="#dc2626"/>
                        <rect x="404" y="128" width="275" height="38" rx="8" fill="#fef2f2" stroke="#fca5a5"/>
                        <text x="416" y="152" font-family="Segoe UI, sans-serif" font-size="12.5" font-weight="800" fill="#b91c1c">➔ 4. Anyone with the link પસંદ કરો</text>
                    </svg>
                </div>
            </div>

            <div class="step-block">
                <div class="step-block-head">
                    <span class="step-pill-num">STEP 5</span>
                    <span class="step-arrow-badge">Role ➔ Editor</span>
                    <h4>Role માં Viewer ને બદલે Editor પસંદ કરો</h4>
                </div>
                <p>ROLE dropdown માં <b>Viewer</b> ને બદલે <b>Editor</b> પર ક્લિક કરો જેથી PDF upload થઈ શકે.</p>
                <div class="step-svg-wrap">
                    <svg viewBox="0 0 780 225" xmlns="http://www.w3.org/2000/svg">
                        <rect width="780" height="225" fill="#ffffff"/>
                        <circle cx="58" cy="75" r="18" fill="#bbf7d0"/>
                        <text x="88" y="72" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#18181b">Anyone with the link ▾</text>
                        <text x="88" y="92" font-family="Segoe UI, sans-serif" font-size="12" fill="#52525b">Anyone on the internet with the link can view</text>
                        <text x="348" y="76" font-family="Segoe UI, sans-serif" font-size="13.5" font-weight="700" fill="#18181b">Viewer ▾</text>
                        <rect x="335" y="18" width="265" height="190" rx="12" fill="#ffffff" stroke="#2563eb" stroke-width="2"/>
                        <text x="355" y="42" font-family="Segoe UI, sans-serif" font-size="11" font-weight="800" fill="#52525b">ROLE</text>
                        <text x="385" y="74" font-family="Segoe UI, sans-serif" font-size="14" fill="#27272a">Viewer</text>
                        <text x="385" y="114" font-family="Segoe UI, sans-serif" font-size="14" fill="#27272a">Commenter</text>
                        <rect x="342" y="132" width="250" height="54" rx="9" fill="#ecfdf5" stroke="#059669" stroke-width="2"/>
                        <text x="385" y="156" font-family="Segoe UI, sans-serif" font-size="14.5" font-weight="800" fill="#047857">Editor</text>
                        <text x="385" y="175" font-family="Segoe UI, sans-serif" font-size="11.5" fill="#065f46">Organize, add, and edit files</text>
                        <path d="M602 159 L642 159" stroke="#dc2626" stroke-width="4" stroke-linecap="round"/>
                        <polygon points="642,151 658,159 642,167" fill="#dc2626"/>
                        <text x="664" y="164" font-family="Segoe UI, sans-serif" font-size="12" font-weight="800" fill="#b91c1c">5. Editor</text>
                    </svg>
                </div>
            </div>

            <div class="step-block">
                <div class="step-block-head">
                    <span class="step-pill-num">STEP 6</span>
                    <span class="step-arrow-badge">Editor Selected ➔ Done</span>
                    <h4>Editor confirm થયા પછી Done દબાવો</h4>
                </div>
                <p>Access <b>Editor</b> set થઈ જાય એટલે Share pop-up માં <b>Done</b> દબાવી પાછા tool માં આવી <b>Upload to Drive</b> ફરી ક્લિક કરો.</p>
                <div class="step-svg-wrap">
                    <svg viewBox="0 0 780 185" xmlns="http://www.w3.org/2000/svg">
                        <rect width="780" height="185" fill="#ffffff"/>
                        <rect x="24" y="34" width="732" height="72" rx="10" fill="#f4f4f5"/>
                        <circle cx="58" cy="70" r="18" fill="#bbf7d0"/>
                        <text x="88" y="64" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#18181b">Anyone with the link ▾</text>
                        <text x="88" y="84" font-family="Segoe UI, sans-serif" font-size="12" fill="#52525b">Anyone on the internet with the link can edit</text>
                        <rect x="530" y="50" width="96" height="36" rx="8" fill="#d1fae5" stroke="#059669" stroke-width="2"/>
                        <text x="554" y="73" font-family="Segoe UI, sans-serif" font-size="14" font-weight="800" fill="#047857">Editor ▾</text>
                        <rect x="625" y="124" width="110" height="42" rx="21" fill="#1a73e8"/>
                        <text x="660" y="150" font-family="Segoe UI, sans-serif" font-size="14" font-weight="800" fill="#ffffff">Done</text>
                        <path d="M555 145 L610 145" stroke="#dc2626" stroke-width="4" stroke-linecap="round"/>
                        <polygon points="610,137 626,145 610,153" fill="#dc2626"/>
                        <text x="455" y="150" font-family="Segoe UI, sans-serif" font-size="12.5" font-weight="800" fill="#b91c1c">➔ 6. Done</text>
                    </svg>
                </div>
            </div>
        </div>

        <div class="fs-footer-bar">
            <button type="button" class="btn-convert" onclick="closeEditorGuide()">Done</button>
        </div>
    </div>
</div>

<script>
const STORAGE_LAST_EMAIL_KEY = "rushabh_ai_tool_last_email";
const STORAGE_PROFILES_KEY = "rushabh_ai_tool_profiles";

let selectedPayloadDataUrl = null;
let selectedPayloadType = "image";
let myPdfFiles = [];
let currentFilter = "all";
let pendingConfirmAction = null;
let autoPopupTimer = null;
let uploadingFilename = "";

const dropBox = document.getElementById("dropBox");
const imgPreview = document.getElementById("imgPreview");
const pcFilePill = document.getElementById("pcFilePill");
const pcFileInput = document.getElementById("pcFileInput");
const btnClearSelection = document.getElementById("btnClearSelection");
const appModal = document.getElementById("appModal");
const editorGuideModal = document.getElementById("editorGuideModal");

dropBox.addEventListener("click", () => dropBox.focus());
document.getElementById("btnLoadSession").addEventListener("click", () => loadStudentSession(true));
document.getElementById("btnSaveSetup").addEventListener("click", saveStudentSetup);
document.getElementById("btnPasteShot").addEventListener("click", handlePasteButton);
document.getElementById("btnPickFile").addEventListener("click", () => pcFileInput.click());
pcFileInput.addEventListener("change", handlePcFileSelected);
document.getElementById("btnConvertPdf").addEventListener("click", convertToPdf);

async function playBigVolumeUploadSound() {
    try {
        const audioEl = new Audio("/sound-mp3");
        audioEl.volume = 1.0;
        await audioEl.play();
        return;
    } catch (_) {
        // Fallback to Web Audio chime
    }

    try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        if (ctx.state === "suspended") {
            await ctx.resume();
        }
        const masterGain = ctx.createGain();
        masterGain.gain.setValueAtTime(1.0, ctx.currentTime);
        masterGain.connect(ctx.destination);

        const chimeNotes = [
            { freq: 659.25, start: 0.00, dur: 0.16 },
            { freq: 880.00, start: 0.14, dur: 0.18 },
            { freq: 1174.66, start: 0.28, dur: 0.38 }
        ];
        chimeNotes.forEach((n) => {
            const osc = ctx.createOscillator();
            const g = ctx.createGain();
            osc.type = "triangle";
            osc.frequency.setValueAtTime(n.freq, ctx.currentTime + n.start);
            g.gain.setValueAtTime(0.01, ctx.currentTime + n.start);
            g.gain.exponentialRampToValueAtTime(0.9, ctx.currentTime + n.start + 0.025);
            g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + n.start + n.dur);
            osc.connect(g);
            g.connect(masterGain);
            osc.start(ctx.currentTime + n.start);
            osc.stop(ctx.currentTime + n.start + n.dur + 0.03);
        });
    } catch (_) {
        // Ignore audio errors
    }
}

function showUploadTickPopup(pdfName, folderLabel) {
    clearTimeout(autoPopupTimer);
    pendingConfirmAction = null;

    document.getElementById("modalVisual").innerHTML = `
        <div class="tick-circle">
            <svg class="tick-svg" viewBox="0 0 36 36">
                <polyline points="7,19 15,27 29,10"></polyline>
            </svg>
        </div>
    `;
    document.getElementById("modalTitle").textContent = "Uploaded!";
    document.getElementById("modalText").innerHTML =
        `<b>${escapeHtml(pdfName)}</b> successfully uploaded!` +
        (folderLabel ? `<br><span style="font-size:12.5px;color:#047857;">Folder: ${escapeHtml(folderLabel)}</span>` : "");
    document.getElementById("modalActions").innerHTML = "";
    appModal.classList.add("open");

    playBigVolumeUploadSound();

    autoPopupTimer = setTimeout(() => {
        closeModal();
    }, 2500);
}

function showConfirmRemovePopup(pdfName, onConfirmed) {
    clearTimeout(autoPopupTimer);
    pendingConfirmAction = onConfirmed;
    document.getElementById("modalVisual").innerHTML = "";
    document.getElementById("modalTitle").textContent = "Confirm Remove";
    document.getElementById("modalText").innerHTML =
        `તમે ખરેખર <b>${escapeHtml(pdfName)}</b> PDF remove કરવા માંગો છો?`;
    document.getElementById("modalActions").innerHTML =
        `<button type="button" class="btn-pc" onclick="closeModal()">Cancel</button>` +
        `<button type="button" class="btn-remove-soft" id="btnConfirmRemoveNow">Yes, Remove</button>`;
    document.getElementById("btnConfirmRemoveNow").onclick = async () => {
        const fn = pendingConfirmAction;
        closeModal();
        if (typeof fn === "function") await fn();
    };
    appModal.classList.add("open");
}

function showErrorPopup(messageText) {
    clearTimeout(autoPopupTimer);
    pendingConfirmAction = null;
    document.getElementById("modalVisual").innerHTML = "";
    document.getElementById("modalTitle").textContent = "Notice";
    document.getElementById("modalText").innerHTML = escapeHtml(messageText);
    document.getElementById("modalActions").innerHTML =
        `<button type="button" class="btn-royal" onclick="closeModal()">OK</button>`;
    appModal.classList.add("open");
}

function closeModal() {
    clearTimeout(autoPopupTimer);
    pendingConfirmAction = null;
    appModal.classList.remove("open");
}

function openEditorGuide(detailErr) {
    document.getElementById("editorGuideReason").innerHTML =
        `તમારા Drive Folder માં PDF upload કરવા માટે folder પર <b>Editor</b> access હોવું જરૂરી છે` +
        (detailErr ? ` (<i>${escapeHtml(detailErr)}</i>)` : "") +
        `. નીચેના visual steps અને arrows મુજબ કરો:`;
    editorGuideModal.classList.add("open");
    editorGuideModal.scrollTop = 0;
}

function closeEditorGuide() {
    editorGuideModal.classList.remove("open");
}

function isPermissionErrorText(errMsg) {
    const s = String(errMsg || "").toLowerCase();
    return (
        s.includes("permission") ||
        s.includes("not found") ||
        s.includes("given id") ||
        s.includes("editor") ||
        s.includes("access") ||
        s.includes("સેટ નથી")
    );
}

function clearCurrentSelection(afterConvert) {
    selectedPayloadDataUrl = null;
    selectedPayloadType = "image";
    pcFileInput.value = "";
    imgPreview.src = "";
    imgPreview.style.display = "none";
    pcFilePill.textContent = "";
    pcFilePill.style.display = "none";
    dropBox.classList.remove("ready");
    btnClearSelection.disabled = true;
    if (!afterConvert) {
        document.getElementById("convertStatus").innerHTML =
            '<div class="msg-ok">પસંદ કરેલ Screenshot / File remove થઈ ગઈ.</div>';
    }
}

function markPayloadReady() {
    btnClearSelection.disabled = false;
    dropBox.classList.add("ready");
}

function getLocalProfilesMap() {
    try {
        const raw = JSON.parse(localStorage.getItem(STORAGE_PROFILES_KEY) || "{}");
        return raw && typeof raw === "object" ? raw : {};
    } catch (_) {
        return {};
    }
}

function saveLocalProfile(profileObj) {
    if (!profileObj || !profileObj.email) return;
    const map = getLocalProfilesMap();
    map[profileObj.email.toLowerCase()] = {
        email: profileObj.email.toLowerCase(),
        name: profileObj.name || "",
        folder_name: profileObj.folder_name || "",
        folder_link: profileObj.folder_link || ""
    };
    localStorage.setItem(STORAGE_PROFILES_KEY, JSON.stringify(map));
    localStorage.setItem(STORAGE_LAST_EMAIL_KEY, profileObj.email.toLowerCase());
}

function applyProfileFields(profile) {
    document.getElementById("stuName").value = (profile && profile.name) || "";
    document.getElementById("stuFolderName").value = (profile && profile.folder_name) || "";
    document.getElementById("stuFolderLink").value = (profile && (profile.folder_link || profile.folder_id)) || "";
}

function persistDraftAndPreview() {
    const email = document.getElementById("stuEmail").value.trim().toLowerCase();
    if (email && email.includes("@")) {
        saveLocalProfile({
            email,
            name: document.getElementById("stuName").value.trim(),
            folder_name: document.getElementById("stuFolderName").value.trim(),
            folder_link: document.getElementById("stuFolderLink").value.trim()
        });
    }
    refreshPreviewBar();
}

let emailDebounce = null;
function onEmailInput() {
    const em = document.getElementById("stuEmail").value.trim().toLowerCase();
    if (em && em.includes("@")) {
        localStorage.setItem(STORAGE_LAST_EMAIL_KEY, em);
        const localMap = getLocalProfilesMap();
        if (localMap[em]) {
            applyProfileFields(localMap[em]);
        }
    }
    clearTimeout(emailDebounce);
    emailDebounce = setTimeout(() => {
        const current = document.getElementById("stuEmail").value.trim().toLowerCase();
        if (current.includes("@") && current.includes(".")) {
            loadStudentSession(false);
        } else {
            document.getElementById("sessionChip").textContent = "Private Mode: Mail ID દાખલ કરો";
            document.getElementById("myPdfList").innerHTML =
                '<div class="empty-state">તમારી Mail ID દાખલ કર્યા પછી ફક્ત તમારી જ PDFs અહીં દેખાશે.</div>';
            refreshPreviewBar();
        }
    }, 300);
}

async function loadStudentSession(showFeedback) {
    const email = document.getElementById("stuEmail").value.trim().toLowerCase();
    const st = document.getElementById("setupStatus");
    if (!email || !email.includes("@")) {
        if (showFeedback) st.innerHTML = '<div class="msg-err">કૃપા કરીને સાચી Mail ID નાખો.</div>';
        return;
    }

    localStorage.setItem(STORAGE_LAST_EMAIL_KEY, email);
    document.getElementById("sessionChip").textContent = `Private Vault: ${email}`;

    const localMap = getLocalProfilesMap();
    if (localMap[email]) {
        applyProfileFields(localMap[email]);
    }

    try {
        const res = await fetch("/student-session", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email })
        });
        const data = await res.json();
        if (res.ok && data.profile) {
            applyProfileFields(data.profile);
            saveLocalProfile(data.profile);
            if (showFeedback) {
                st.innerHTML = `<div class="msg-ok">${escapeHtml(email)} નો saved setup લોડ થઈ ગયો.</div>`;
            }
        } else if (showFeedback) {
            st.innerHTML = `<div class="msg-ok">${escapeHtml(email)} માટે વિગતો ભરી Save My Setup દબાવો.</div>`;
        }
    } catch (_) {
        // Fallback already applied
    }

    refreshPreviewBar();
    await loadMyPdfs();
}

async function saveStudentSetup() {
    const email = document.getElementById("stuEmail").value.trim().toLowerCase();
    const name = document.getElementById("stuName").value.trim();
    const folder_name = document.getElementById("stuFolderName").value.trim();
    const folder_link = document.getElementById("stuFolderLink").value.trim();
    const st = document.getElementById("setupStatus");

    saveLocalProfile({ email, name, folder_name, folder_link });

    const res = await fetch("/save-student-profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, name, folder_name, folder_link })
    });
    const data = await res.json();
    if (!res.ok) {
        st.innerHTML = `<div class="msg-err">${escapeHtml(data.error || "Save error")}</div>`;
        return;
    }
    if (data.profile) {
        saveLocalProfile(data.profile);
    }
    document.getElementById("sessionChip").textContent = `Private Vault: ${email}`;
    st.innerHTML = `<div class="msg-ok">${escapeHtml(email)} નો setup ખાનગી રીતે સેવ થઈ ગયો!</div>`;
    refreshPreviewBar();
    await loadMyPdfs();
}

function refreshPreviewBar() {
    const email = document.getElementById("stuEmail").value.trim().toLowerCase();
    const name = document.getElementById("stuName").value.trim();
    const folderName = document.getElementById("stuFolderName").value.trim();
    const folderLink = document.getElementById("stuFolderLink").value.trim();
    const num = document.getElementById("pracNum").value.trim() || "<number>";

    if (!email) {
        document.getElementById("liveSummary").innerHTML = "પહેલાં Step 1 માં તમારી Mail ID દાખલ કરો.";
        return;
    }
    const base = name || folderName || email.split("@")[0];
    const outPdf = `${base} PRACTICAL - ${num}.pdf`;
    document.getElementById("liveSummary").innerHTML =
        `PDF Name: <b>${escapeHtml(outPdf)}</b> &nbsp;|&nbsp; White BG: <b>ON</b> &nbsp;|&nbsp; Folder: <b>${escapeHtml(folderName || folderLink || "Not set")}</b>`;
}

function applyImageDataUrl(dataUrl) {
    selectedPayloadDataUrl = dataUrl;
    selectedPayloadType = "image";
    pcFileInput.value = "";
    pcFilePill.style.display = "none";
    imgPreview.src = dataUrl;
    imgPreview.style.display = "inline-block";
    markPayloadReady();
    document.getElementById("convertStatus").innerHTML =
        '<div class="msg-ok">Screenshot paste થઈ ગયો! હવે Convert PDF દબાવો (અથવા ભૂલ હોય તો Remove દબાવો).</div>';
}

document.addEventListener("paste", function (e) {
    const cd = e.clipboardData || window.clipboardData;
    if (!cd || !cd.items) return;
    for (let i = 0; i < cd.items.length; i++) {
        const item = cd.items[i];
        if (item.type && item.type.startsWith("image/")) {
            const file = item.getAsFile();
            if (!file) continue;
            const reader = new FileReader();
            reader.onload = (ev) => applyImageDataUrl(ev.target.result);
            reader.readAsDataURL(file);
            e.preventDefault();
            break;
        }
    }
});

async function handlePasteButton() {
    const st = document.getElementById("convertStatus");
    if (navigator.clipboard && navigator.clipboard.read) {
        try {
            const items = await navigator.clipboard.read();
            for (const item of items) {
                const imgMime = item.types.find((t) => t.startsWith("image/"));
                if (imgMime) {
                    const blob = await item.getType(imgMime);
                    const reader = new FileReader();
                    reader.onload = (ev) => applyImageDataUrl(ev.target.result);
                    reader.readAsDataURL(blob);
                    return;
                }
            }
            st.innerHTML = '<div class="msg-err">Clipboard માં screenshot મળ્યો નથી. પહેલાં screenshot લઈને ફરી Paste Screenshot દબાવો.</div>';
            return;
        } catch (_) {
            // Fallback below
        }
    }
    dropBox.focus();
    st.innerHTML = '<div class="msg-ok">બોક્સ focus થઈ ગયું છે—હવે Ctrl + V દબાવો (અથવા Upload File from PC વાપરો).</div>';
}

function handlePcFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
    selectedPayloadType = isPdf ? "pdf" : "image";

    const reader = new FileReader();
    reader.onload = (ev) => {
        selectedPayloadDataUrl = ev.target.result;
        if (isPdf) {
            imgPreview.style.display = "none";
            pcFilePill.style.display = "block";
            pcFilePill.textContent = `PC File Selected: ${file.name}`;
        } else {
            pcFilePill.style.display = "none";
            imgPreview.src = selectedPayloadDataUrl;
            imgPreview.style.display = "inline-block";
        }
        markPayloadReady();
        document.getElementById("convertStatus").innerHTML =
            `<div class="msg-ok">${escapeHtml(file.name)} પસંદ થઈ ગઈ! હવે Convert PDF દબાવો.</div>`;
    };
    reader.readAsDataURL(file);
}

async function convertToPdf() {
    const owner_email = document.getElementById("stuEmail").value.trim().toLowerCase();
    const student_name = document.getElementById("stuName").value.trim();
    const folder_name = document.getElementById("stuFolderName").value.trim();
    const folder_id = document.getElementById("stuFolderLink").value.trim();
    const practical_num = document.getElementById("pracNum").value.trim();
    const st = document.getElementById("convertStatus");

    if (!owner_email) {
        st.innerHTML = '<div class="msg-err">પહેલાં તમારી Mail ID દાખલ કરો.</div>';
        return;
    }
    if (!practical_num || !selectedPayloadDataUrl) {
        st.innerHTML = '<div class="msg-err">Practical Number અને Screenshot અથવા PC File બંને જરૂરી છે.</div>';
        return;
    }

    st.innerHTML = '<div class="live-summary">White-background PDF તૈયાર થઈ રહી છે...</div>';
    const res = await fetch("/build-pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            owner_email,
            student_name,
            folder_name,
            folder_id,
            practical_num,
            source_type: selectedPayloadType,
            file_data: selectedPayloadDataUrl
        })
    });
    const data = await res.json();
    if (!res.ok) {
        st.innerHTML = `<div class="msg-err">${escapeHtml(data.error || "PDF conversion error")}</div>`;
        return;
    }

    clearCurrentSelection(true);
    st.innerHTML = `<div class="msg-ok">${escapeHtml(data.filename)} (White Background) બની ગઈ! હવે નવો Screenshot / File ઉમેરી શકો છો.</div>`;
    await loadMyPdfs();
}

function setPdfFilter(mode) {
    currentFilter = mode;
    ["all", "uploaded", "unuploaded"].forEach((k) => {
        const el = document.getElementById(`flt-${k}`);
        if (el) el.classList.toggle("active", k === mode);
    });
    renderFilteredPdfs();
}

function renderFilteredPdfs() {
    const owner_email = document.getElementById("stuEmail").value.trim().toLowerCase();
    const box = document.getElementById("myPdfList");
    if (!owner_email) {
        box.innerHTML = '<div class="empty-state">તમારી Mail ID દાખલ કર્યા પછી ફક્ત તમારી જ PDFs અહીં દેખાશે.</div>';
        return;
    }

    const filtered = myPdfFiles.filter((f) => {
        if (currentFilter === "uploaded") return !!f.uploaded;
        if (currentFilter === "unuploaded") return !f.uploaded;
        return true;
    });

    if (!filtered.length) {
        const label = currentFilter === "all"
            ? `${escapeHtml(owner_email)} માટે હજુ સુધી કોઈ PDF બની નથી.`
            : `${currentFilter.toUpperCase()} filter માં કોઈ PDF નથી.`;
        box.innerHTML = `<div class="empty-state">${label}</div>`;
        return;
    }

    box.innerHTML = filtered.map((f) => {
        const encoded = encodeURIComponent(f.name);
        const isUploaded = !!f.uploaded;
        const isBusy = uploadingFilename === f.name;
        const rowClass = isUploaded ? "pdf-row is-uploaded" : "pdf-row";
        const statusBadge = isUploaded
            ? `<span class="tag-uploaded">Uploaded${f.uploaded_folder_name ? " • " + escapeHtml(f.uploaded_folder_name) : ""}</span>`
            : `<span class="tag-pending">Unuploaded / બાકી છે</span>`;

        const uploadBtnHtml = isBusy
            ? `<button type="button" class="btn-drive" disabled><span class="btn-spinner"></span><span>Processing...</span></button>`
            : `<button type="button" class="btn-drive" onclick="uploadPdfToDrive('${escapeJs(f.name)}')">Upload to Drive</button>`;

        const actionButtons = isUploaded
            ? `<a class="btn-open" href="/download-pdf?name=${encoded}" target="_blank">Open</a>`
            : `
                <a class="btn-open" href="/download-pdf?name=${encoded}" target="_blank">Open</a>
                ${uploadBtnHtml}
                <button type="button" class="btn-remove-sm" ${isBusy ? "disabled" : ""} onclick="askRemovePdf('${escapeJs(f.name)}')">Remove</button>
              `;

        return `
            <div class="${rowClass}">
                <div>
                    <div class="pdf-name">${escapeHtml(f.name)}</div>
                    <div class="pdf-meta">
                        ${statusBadge}
                        <span>${f.size_kb} KB • ${f.modified}</span>
                    </div>
                    <div class="pdf-meta" id="msg-${escapeAttr(f.name)}">${isBusy ? '<span style="color:#047857;font-weight:700;">Processing upload to Google Drive...</span>' : ''}</div>
                </div>
                <div class="pdf-actions">
                    ${actionButtons}
                </div>
            </div>
        `;
    }).join("");
}

async function loadMyPdfs() {
    const owner_email = document.getElementById("stuEmail").value.trim().toLowerCase();
    if (!owner_email) {
        myPdfFiles = [];
        renderFilteredPdfs();
        return;
    }
    const res = await fetch(`/my-pdfs?email=${encodeURIComponent(owner_email)}`);
    const data = await res.json();
    myPdfFiles = data.files || [];
    renderFilteredPdfs();
}

function askRemovePdf(filename) {
    showConfirmRemovePopup(filename, async () => {
        const owner_email = document.getElementById("stuEmail").value.trim().toLowerCase();
        const res = await fetch("/delete-pdf", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ owner_email, filename })
        });
        const data = await res.json();
        if (!res.ok) {
            showErrorPopup(data.error || "Remove failed");
            return;
        }
        await loadMyPdfs();
    });
}

async function uploadPdfToDrive(filename) {
    const owner_email = document.getElementById("stuEmail").value.trim().toLowerCase();
    const folder_id = document.getElementById("stuFolderLink").value.trim();

    if (!folder_id) {
        openEditorGuide("Drive Folder Link અથવા Folder ID દાખલ કરેલ નથી.");
        return;
    }

    uploadingFilename = filename;
    renderFilteredPdfs();

    try {
        const res = await fetch("/upload-to-drive", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ owner_email, filename, folder_id })
        });
        const data = await res.json();
        uploadingFilename = "";

        if (!res.ok) {
            await loadMyPdfs();
            const errText = data.error || "Upload failed";
            if (isPermissionErrorText(errText)) {
                openEditorGuide(errText);
            } else {
                showErrorPopup(errText);
            }
            return;
        }

        await loadMyPdfs();
        showUploadTickPopup(filename, data.folderName || document.getElementById("stuFolderName").value.trim());
    } catch (err) {
        uploadingFilename = "";
        await loadMyPdfs();
        showErrorPopup(err.message || "Upload failed");
    }
}

function escapeHtml(str) {
    return String(str).replace(/[&<>"']/g, (m) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    }[m]));
}

function escapeAttr(str) {
    return String(str).replace(/[^a-zA-Z0-9_-]/g, "_");
}

function escapeJs(str) {
    return String(str).replace(/\\/g, "\\\\").replace(/'/g, "\\'");
}

(function initSessionFromStorage() {
    const lastEmail = (localStorage.getItem(STORAGE_LAST_EMAIL_KEY) || "").trim().toLowerCase();
    if (lastEmail) {
        document.getElementById("stuEmail").value = lastEmail;
        loadStudentSession(false);
    } else {
        refreshPreviewBar();
    }
})();
</script>
</body>
</html>
'''

BASE_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
GUIDES_DIR.mkdir(parents=True, exist_ok=True)

(BASE_DIR / "web_app.py").write_text(app_code, encoding="utf-8")
(TEMPLATES_DIR / "index.html").write_text(html_code, encoding="utf-8")
print("SAVED OK: web_app.py and templates/index.html")