import os
import re
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["ADMIN_PASSWORD"] = "admin-pass-123"
os.environ["MAX_UPLOAD_MB"] = "1"

import pytest
from fastapi.testclient import TestClient

from app.main import app

MP3 = b"ID3" + bytes(5000)


def token(client, url):
    return re.search(r'name="csrf" value="([^"]+)"|data-csrf="([^"]+)"', client.get(url).text).group(1, 2)


def csrf(client, url="/login"):
    a, b = token(client, url)
    return a or b


def login(client, username, password):
    return client.post("/login", data={"username": username, "password": password, "csrf": csrf(client)})


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        login(c, "admin", "admin-pass-123")
        yield c


@pytest.fixture(scope="module")
def user(admin):
    c = TestClient(app)
    c.post("/register", data={"username": "viewer", "password": "viewer-pass", "csrf": csrf(c, "/register")})
    return c


def upload(client, body=MP3, filename="song.mp3", token_value=None):
    return client.put("/admin/upload", params={"filename": filename, "title": "Test Song"}, content=body,
                      headers={"x-csrf-token": token_value or csrf(client, "/")})


def test_anonymous_is_blocked(admin):
    c = TestClient(app)
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"
    assert c.get("/stream/1", follow_redirects=False).status_code == 303
    assert c.put("/admin/upload?filename=a.mp3&title=a", content=MP3).status_code == 401


def test_user_cannot_use_admin(user):
    assert user.get("/admin").status_code == 403
    assert upload(user).status_code == 403


def test_upload_play_seek_delete(admin, user):
    media_id = upload(admin).json()["id"]
    assert "Test Song" in user.get("/").text
    assert user.get(f"/watch/{media_id}").status_code == 200
    assert user.get(f"/stream/{media_id}").content == MP3
    part = user.get(f"/stream/{media_id}", headers={"Range": "bytes=0-2"})
    assert part.status_code == 206 and part.content == b"ID3"
    png = b"\x89PNG\r\n\x1a\n" + bytes(50)
    assert admin.put(f"/admin/poster/{media_id}?filename=p.png", content=png,
                     headers={"x-csrf-token": csrf(admin, "/admin")}).status_code == 200
    assert user.get(f"/poster/{media_id}").content == png
    admin.post(f"/admin/delete/{media_id}", data={"csrf": csrf(admin, "/admin")})
    assert user.get(f"/stream/{media_id}").status_code == 404


def test_rejects_bad_uploads(admin):
    big = MP3 + bytes(1024 * 1024)
    assert upload(admin, big).status_code == 413
    assert upload(admin, iter([big])).status_code == 413  # no Content-Length
    assert upload(admin, b"not audio").status_code == 400
    assert upload(admin, filename="x.exe").status_code == 400
    assert upload(admin, token_value="wrong").status_code == 403
    from app.db import MEDIA_DIR
    assert list(MEDIA_DIR.iterdir()) == []
