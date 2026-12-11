import os
import secrets
import shutil
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from .db import MEDIA_DIR, POSTER_DIR, connect, init_db
from .security import (check_csrf, csrf_token, current_user, hash_password,
                       require_admin, require_user, verify_password)

BASE = Path(__file__).parent
ON_RENDER = bool(os.getenv("RENDER"))
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "500")) * 1024 * 1024
MAX_POSTER = 5 * 1024 * 1024

# extension -> (kind, content type)
TYPES = {
    ".mp4": ("movie", "video/mp4"),
    ".webm": ("movie", "video/webm"),
    ".mp3": ("music", "audio/mpeg"),
    ".m4a": ("music", "audio/mp4"),
    ".ogg": ("music", "audio/ogg"),
    ".wav": ("music", "audio/wav"),
}
POSTER_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def ensure_admin():
    username = os.getenv("ADMIN_USERNAME", "admin")
    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        raise RuntimeError("Set the ADMIN_PASSWORD environment variable.")
    with connect() as conn:
        conn.execute(
            "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1) "
            "ON CONFLICT(username) DO UPDATE SET password_hash = excluded.password_hash, is_admin = 1",
            (username, hash_password(password)),
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    ensure_admin()
    yield


secret = os.getenv("SECRET_KEY")
if not secret:
    if ON_RENDER:
        raise RuntimeError("Set the SECRET_KEY environment variable.")
    secret = secrets.token_hex(32)

app = FastAPI(title="StreamBox", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=secret, same_site="lax", https_only=ON_RENDER)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


def render(request: Request, name: str, status_code: int = 200, **context):
    context.update(user=current_user(request), csrf=csrf_token(request))
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def redirect(url: str):
    return RedirectResponse(url, status_code=303)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 401 and request.method == "GET":
        return redirect("/login")
    return render(request, "error.html", exc.status_code, message=exc.detail)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


# ---------- accounts ----------

@app.get("/login")
def login_page(request: Request):
    return render(request, "auth.html", mode="login")


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), csrf: str = Form("")):
    check_csrf(request, csrf)
    with connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()
    if not user or not verify_password(password, user["password_hash"]):
        return render(request, "auth.html", 400, mode="login", error="Wrong username or password.")
    request.session.clear()
    request.session["user_id"] = user["id"]
    return redirect("/")


@app.get("/register")
def register_page(request: Request):
    return render(request, "auth.html", mode="register")


@app.post("/register")
def register(request: Request, username: str = Form(...), password: str = Form(...), csrf: str = Form("")):
    check_csrf(request, csrf)
    username = username.strip()
    error = None
    if not 3 <= len(username) <= 30:
        error = "Username must be 3 to 30 characters."
    elif not 8 <= len(password) <= 128:
        error = "Password must be 8 to 128 characters."
    else:
        try:
            with connect() as conn:
                user_id = conn.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                    (username, hash_password(password)),
                ).lastrowid
        except sqlite3.IntegrityError:
            error = "That username is taken."
    if error:
        return render(request, "auth.html", 400, mode="register", error=error)
    request.session.clear()
    request.session["user_id"] = user_id
    return redirect("/")


@app.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    check_csrf(request, csrf)
    request.session.clear()
    return redirect("/login")


# ---------- browsing and playback ----------

def get_media(media_id: int):
    with connect() as conn:
        item = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if not item:
        raise HTTPException(404, "Not found.")
    return item


@app.get("/")
def home(request: Request, q: str = "", user=Depends(require_user)):
    with connect() as conn:
        items = conn.execute(
            "SELECT * FROM media WHERE title LIKE ? OR genre LIKE ? ORDER BY id DESC",
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
    rows = [
        ("Movies", [i for i in items if i["kind"] == "movie"]),
        ("Music", [i for i in items if i["kind"] == "music"]),
    ]
    return render(request, "home.html", rows=rows, q=q, featured=items[0] if items and not q else None)


@app.get("/watch/{media_id}")
def watch(request: Request, media_id: int, user=Depends(require_user)):
    return render(request, "watch.html", item=get_media(media_id))


@app.get("/stream/{media_id}")
def stream(media_id: int, user=Depends(require_user)):
    item = get_media(media_id)
    path = MEDIA_DIR / item["filename"]
    if not path.is_file():
        raise HTTPException(404, "File is missing.")
    # FileResponse handles Range requests, so seeking works.
    return FileResponse(path, media_type=TYPES[path.suffix][1])


@app.get("/poster/{media_id}")
def poster(media_id: int, user=Depends(require_user)):
    item = get_media(media_id)
    if not item["poster"] or not (POSTER_DIR / item["poster"]).is_file():
        raise HTTPException(404, "No poster.")
    path = POSTER_DIR / item["poster"]
    return FileResponse(path, media_type=POSTER_TYPES[path.suffix])


# ---------- admin ----------

@app.get("/admin")
def admin_page(request: Request, user=Depends(require_admin)):
    with connect() as conn:
        items = conn.execute("SELECT * FROM media ORDER BY id DESC").fetchall()
    disk = shutil.disk_usage(MEDIA_DIR)
    return render(request, "admin.html", items=items, max_mb=MAX_UPLOAD // 1024 // 1024,
                  free_gb=disk.free / 1024**3)


def looks_like(ext: str, head: bytes) -> bool:
    """Basic file signature check so a renamed file is rejected."""
    if ext in (".mp4", ".m4a"):
        return head[4:8] == b"ftyp"
    if ext == ".webm":
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if ext == ".mp3":
        return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    if ext == ".ogg":
        return head[:4] == b"OggS"
    if ext == ".wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if ext == ".jpg":
        return head[:3] == b"\xff\xd8\xff"
    if ext == ".png":
        return head[:8] == b"\x89PNG\r\n\x1a\n"
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False


async def save_body(request: Request, folder: Path, ext: str, limit: int):
    """Stream the raw request body to disk, stopping once it passes the limit."""
    too_big = HTTPException(413, f"File is larger than {limit // 1024 // 1024} MB.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_big
    name = secrets.token_hex(16) + ext
    part = folder / (name + ".part")
    size = 0
    try:
        with part.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise too_big
                out.write(chunk)
        with part.open("rb") as saved:
            if not looks_like(ext, saved.read(16)):
                raise HTTPException(400, f"This is not a valid {ext} file.")
        part.rename(folder / name)
    except OSError:
        raise HTTPException(507, "Could not save the file. The disk may be full.")
    finally:
        part.unlink(missing_ok=True)
    return name, size


@app.put("/admin/upload")
async def upload(request: Request, filename: str, title: str, genre: str = "",
                 description: str = "", user=Depends(require_admin)):
    check_csrf(request, request.headers.get("x-csrf-token"))
    ext = Path(filename).suffix.lower()
    if ext not in TYPES:
        raise HTTPException(400, "Allowed types: " + ", ".join(TYPES))
    title = title.strip()
    if not title:
        raise HTTPException(400, "Title is required.")
    name, size = await save_body(request, MEDIA_DIR, ext, MAX_UPLOAD)
    with connect() as conn:
        media_id = conn.execute(
            "INSERT INTO media (title, kind, genre, description, filename, size) VALUES (?, ?, ?, ?, ?, ?)",
            (title[:120], TYPES[ext][0], genre.strip()[:40], description.strip()[:500], name, size),
        ).lastrowid
    return {"id": media_id}


@app.put("/admin/poster/{media_id}")
async def upload_poster(request: Request, media_id: int, filename: str, user=Depends(require_admin)):
    check_csrf(request, request.headers.get("x-csrf-token"))
    item = get_media(media_id)
    ext = Path(filename).suffix.lower().replace(".jpeg", ".jpg")
    if ext not in POSTER_TYPES:
        raise HTTPException(400, "Poster must be JPG, PNG or WEBP.")
    name, _ = await save_body(request, POSTER_DIR, ext, MAX_POSTER)
    with connect() as conn:
        conn.execute("UPDATE media SET poster = ? WHERE id = ?", (name, media_id))
    if item["poster"]:
        (POSTER_DIR / item["poster"]).unlink(missing_ok=True)
    return {"ok": True}


@app.post("/admin/delete/{media_id}")
def delete(request: Request, media_id: int, csrf: str = Form(""), user=Depends(require_admin)):
    check_csrf(request, csrf)
    item = get_media(media_id)
    with connect() as conn:
        conn.execute("DELETE FROM media WHERE id = ?", (media_id,))
    (MEDIA_DIR / item["filename"]).unlink(missing_ok=True)
    if item["poster"]:
        (POSTER_DIR / item["poster"]).unlink(missing_ok=True)
    return redirect("/admin")
