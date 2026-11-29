import base64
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
