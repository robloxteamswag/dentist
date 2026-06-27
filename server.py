"""2 Minute Drill - local server (Python standard library only, no installs needed).

Run with:  py server.py
Then open: http://localhost:5050
"""
import json
import os
import re
import uuid
import base64
import hashlib
import secrets
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
UPLOADS = os.path.join(ROOT, "uploads")
DB_PATH = os.path.join(ROOT, "db.json")
PORT = int(os.environ.get("PORT", "5050"))

COLORS = ["#0ea5a4", "#6366f1", "#f59e0b", "#ec4899", "#10b981", "#ef4444", "#3b82f6", "#8b5cf6"]
DEPTS = {"Hygiene", "Front Office", "Back Office"}

_lock = threading.Lock()


def load_db():
    try:
        with open(DB_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    data.setdefault("users", [])
    data.setdefault("notes", [])
    data.setdefault("items", [])
    data.setdefault("training", [])
    data.setdefault("sessions", {})
    for n in data["notes"]:
        n.setdefault("date", (n.get("createdAt") or "")[:10])
        n.setdefault("thumbs", [])
        n.setdefault("replies", [])
        n.setdefault("order", 0)
        n.setdefault("task", False)
        n.setdefault("done", [])
        n.setdefault("depts", [])
        n.setdefault("pinned", False)
    for it in data["items"]:
        it.setdefault("end", "")
        it.setdefault("recur", False)
        it.setdefault("filled", False)
        it.setdefault("thumbs", [])
        it.setdefault("replies", [])
        it.setdefault("purpose", "")
    for t in data["training"]:
        t.setdefault("takeaways", [])
    return data


def save_db(db):
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2)


db = load_db()


def now():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return str(uuid.uuid4())


def user_by_id(uid):
    return next((u for u in db["users"] if u["id"] == uid), None)


def has_admin():
    return any(u["role"] == "admin" for u in db["users"])


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 100_000).hex()
    return salt, h


def verify_password(password, salt, expected):
    if not salt or not expected:
        return False
    _, h = hash_password(password, salt)
    return secrets.compare_digest(h, expected)


def make_session(uid):
    token = secrets.token_hex(24)
    db["sessions"][token] = {"userId": uid, "createdAt": now()}
    save_db(db)
    return token


def public_user(u):
    """User object safe to send to clients (no password hash)."""
    return {k: u.get(k) for k in ("id", "name", "role", "color", "createdAt")}


def save_data_url(data_url):
    """Decode a base64 image data URL, write it to uploads/, return its /uploads path (or None)."""
    if not isinstance(data_url, str):
        return None
    m = re.match(r"data:image/(png|jpe?g|webp|gif);base64,(.+)$", data_url, re.DOTALL)
    if not m:
        return None
    ext = m.group(1)
    ext = "jpg" if ext in ("jpeg", "jpg") else ext
    try:
        raw = base64.b64decode(m.group(2))
    except Exception:
        return None
    if len(raw) > 10 * 1024 * 1024:  # 10 MB cap
        return None
    os.makedirs(UPLOADS, exist_ok=True)
    name = new_id() + "." + ext
    with open(os.path.join(UPLOADS, name), "wb") as f:
        f.write(raw)
    return "/uploads/" + name


CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
}


class Handler(BaseHTTPRequestHandler):
    # ---- helpers ----
    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _err(self, msg, status=400):
        self._send_json({"error": msg}, status)

    def _body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _me(self):
        token = self.headers.get("x-token", "")
        sess = db["sessions"].get(token)
        return user_by_id(sess["userId"]) if sess else None

    def log_message(self, *args):
        pass  # quiet

    # ---- routing ----
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self.api_get(parsed.path, parse_qs(parsed.query))
        return self.serve_static(parsed.path)

    def do_POST(self):
        return self.api_post(urlparse(self.path).path)

    def do_PATCH(self):
        return self.api_patch(urlparse(self.path).path)

    def do_DELETE(self):
        return self.api_delete(urlparse(self.path).path)

    # ---- static files ----
    def serve_static(self, path):
        if path == "/":
            path = "/index.html"
        if path.startswith("/uploads/"):
            base, rel = UPLOADS, path[len("/uploads/"):]
        else:
            base, rel = PUBLIC, path.lstrip("/")
        full = os.path.normpath(os.path.join(base, rel))
        if not full.startswith(base) or not os.path.isfile(full):
            self.send_response(404)
            self.end_headers()
            return
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ---- GET ----
    def api_get(self, path, query):
        with _lock:
            if path == "/api/me":
                me = self._me()
                return self._send_json(public_user(me)) if me else self._err("not logged in", 401)

            if path == "/api/users":
                if not self._me():
                    return self._err("not logged in", 401)
                return self._send_json([public_user(u) for u in db["users"]])

            if path == "/api/notes":
                if not self._me():
                    return self._err("not logged in", 401)
                date = (query.get("date") or [""])[0]
                notes = [n for n in db["notes"] if not date or n.get("date") == date]
                notes.sort(key=lambda n: n["createdAt"], reverse=True)
                notes.sort(key=lambda n: n.get("order", 0))
                notes.sort(key=lambda n: 0 if n.get("pinned") else 1)  # ASAP pins float to top
                return self._send_json(notes)

            if path == "/api/items":
                if not self._me():
                    return self._err("not logged in", 401)
                date = (query.get("date") or [""])[0]
                items = []
                for i in db["items"]:
                    if i.get("recur") and not i.get("filled"):
                        if (i.get("date") or "") <= date:  # open slots recur daily until filled
                            items.append(i)
                    elif i.get("date") == date:
                        items.append(i)
                items.sort(key=lambda i: ((i["time"] or "99"), i["createdAt"]))
                return self._send_json(items)

            if path == "/api/training":
                if not self._me():
                    return self._err("not logged in", 401)
                return self._send_json(sorted(db["training"], key=lambda t: t["createdAt"], reverse=True))

            if path == "/api/stats":
                me = self._me()
                if not me:
                    return self._err("not logged in", 401)
                if me["role"] != "admin":
                    return self._err("admin only", 403)
                blank = lambda: {"notes": 0, "items": 0, "replies": 0, "watched": 0, "done": 0, "unread": 0}
                counts = {u["id"]: blank() for u in db["users"]}

                def bucket(uid):
                    return counts.setdefault(uid, blank())
                for n in db["notes"]:
                    bucket(n["author"])["notes"] += 1
                    for r in n.get("replies", []):
                        bucket(r["author"])["replies"] += 1
                    for uid in n.get("done", []):
                        bucket(uid)["done"] += 1
                for it in db["items"]:
                    bucket(it["author"])["items"] += 1
                for t in db["training"]:
                    for v in t.get("views", []):
                        bucket(v["userId"])["watched"] += 1
                # "unread" = posts (not your own) you haven't thumbed
                for u in db["users"]:
                    uid = u["id"]
                    counts[uid]["unread"] = sum(
                        1 for n in db["notes"]
                        if n.get("author") != uid and uid not in n.get("thumbs", [])
                    )
                return self._send_json(counts)

        return self._err("not found", 404)

    # ---- POST ----
    def api_post(self, path):
        body = self._body()
        with _lock:
            if path == "/api/signup":
                name = (body.get("name") or "").strip()
                password = body.get("password") or ""
                if not name or not password:
                    return self._err("Name and password required")
                if len(password) < 4:
                    return self._err("Password must be at least 4 characters")
                if any(u["name"].lower() == name.lower() for u in db["users"]):
                    return self._err("That name is taken — log in instead", 409)
                salt, h = hash_password(password)
                user = {
                    "id": new_id(), "name": name,
                    "role": "member" if has_admin() else "admin",  # first account = the lead
                    "color": COLORS[len(db["users"]) % len(COLORS)],
                    "pwsalt": salt, "pwhash": h, "createdAt": now(),
                }
                db["users"].append(user)
                save_db(db)
                token = make_session(user["id"])
                return self._send_json({"user": public_user(user), "token": token})

            if path == "/api/login":
                name = (body.get("name") or "").strip()
                password = body.get("password") or ""
                if not name or not password:
                    return self._err("Name and password required")
                user = next((u for u in db["users"] if u["name"].lower() == name.lower()), None)
                if not user:
                    return self._err("No account with that name — create one", 404)
                if not user.get("pwhash"):
                    # legacy/seeded account with no password yet — first login claims it
                    user["pwsalt"], user["pwhash"] = hash_password(password)
                    save_db(db)
                elif not verify_password(password, user.get("pwsalt"), user.get("pwhash")):
                    return self._err("Wrong password", 401)
                token = make_session(user["id"])
                return self._send_json({"user": public_user(user), "token": token})

            if path == "/api/logout":
                token = self.headers.get("x-token", "")
                db["sessions"].pop(token, None)
                save_db(db)
                return self._send_json({"ok": True})

            me = self._me()
            if not me:
                return self._err("not logged in", 401)

            if path == "/api/notes":
                text = (body.get("text") or "").strip()
                if not text:
                    return self._err("text required")
                date = body.get("date") or now()[:10]
                same = [n for n in db["notes"] if n["date"] == date]
                order = (min(n.get("order", 0) for n in same) - 1) if same else 0
                depts = [d for d in (body.get("depts") or []) if d in DEPTS]
                note = {
                    "id": new_id(), "text": text, "author": me["id"], "date": date,
                    "thumbs": [], "replies": [], "order": order,
                    "task": bool(body.get("task")), "done": [], "depts": depts,
                    "pinned": bool(body.get("pinned")), "createdAt": now(),
                }
                db["notes"].append(note)
                save_db(db)
                return self._send_json(note)

            if path == "/api/notes/reorder":
                date = body.get("date") or ""
                ids = body.get("ids") or []
                for idx, nid in enumerate(ids):
                    note = next((n for n in db["notes"] if n["id"] == nid and n["date"] == date), None)
                    if note:
                        note["order"] = idx
                save_db(db)
                return self._send_json({"ok": True})

            m = re.fullmatch(r"/api/notes/([^/]+)/thumb", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                th = note.setdefault("thumbs", [])
                if me["id"] in th:
                    th.remove(me["id"])
                else:
                    th.append(me["id"])
                save_db(db)
                return self._send_json(note)

            m = re.fullmatch(r"/api/notes/([^/]+)/pin", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                note["pinned"] = not note.get("pinned", False)
                save_db(db)
                return self._send_json(note)

            m = re.fullmatch(r"/api/notes/([^/]+)/done", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                done = note.setdefault("done", [])
                if me["id"] in done:
                    done.remove(me["id"])
                else:
                    done.append(me["id"])
                save_db(db)
                return self._send_json(note)

            m = re.fullmatch(r"/api/notes/([^/]+)/replies", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                text = (body.get("text") or "").strip()
                img = save_data_url(body.get("image")) if body.get("image") else None
                if not text and not img:
                    return self._err("text or image required")
                reply = {"id": new_id(), "author": me["id"], "text": text, "createdAt": now()}
                if img:
                    reply["image"] = img
                note.setdefault("replies", []).append(reply)
                save_db(db)
                return self._send_json(reply)

            if path == "/api/items":
                date, text = body.get("date"), (body.get("text") or "").strip()
                if not date or not text:
                    return self._err("date and text required")
                item = {
                    "id": new_id(), "date": date, "time": body.get("time") or "",
                    "end": body.get("end") or "", "text": text, "author": me["id"],
                    "recur": bool(body.get("recur")), "filled": False,
                    "purpose": (body.get("purpose") or "").strip()[:40], "createdAt": now(),
                }
                db["items"].append(item)
                save_db(db)
                return self._send_json(item)

            m = re.fullmatch(r"/api/items/([^/]+)/fill", path)
            if m:
                item = next((i for i in db["items"] if i["id"] == m.group(1)), None)
                if not item:
                    return self._err("not found", 404)
                item["filled"] = not item.get("filled", False)
                save_db(db)
                return self._send_json(item)

            m = re.fullmatch(r"/api/items/([^/]+)/thumb", path)
            if m:
                item = next((i for i in db["items"] if i["id"] == m.group(1)), None)
                if not item:
                    return self._err("not found", 404)
                th = item.setdefault("thumbs", [])
                if me["id"] in th:
                    th.remove(me["id"])
                else:
                    th.append(me["id"])
                save_db(db)
                return self._send_json(item)

            m = re.fullmatch(r"/api/items/([^/]+)/replies", path)
            if m:
                item = next((i for i in db["items"] if i["id"] == m.group(1)), None)
                if not item:
                    return self._err("not found", 404)
                text = (body.get("text") or "").strip()
                img = save_data_url(body.get("image")) if body.get("image") else None
                if not text and not img:
                    return self._err("text or image required")
                reply = {"id": new_id(), "author": me["id"], "text": text, "createdAt": now()}
                if img:
                    reply["image"] = img
                item.setdefault("replies", []).append(reply)
                save_db(db)
                return self._send_json(reply)

            if path == "/api/training":
                if me["role"] != "admin":
                    return self._err("admin only", 403)
                title, link = (body.get("title") or "").strip(), (body.get("link") or "").strip()
                if not title or not link:
                    return self._err("title and link required")
                post = {
                    "id": new_id(), "title": title, "link": link,
                    "description": (body.get("description") or "").strip(),
                    "author": me["id"], "views": [], "createdAt": now(),
                }
                db["training"].append(post)
                save_db(db)
                return self._send_json(post)

            m = re.fullmatch(r"/api/training/([^/]+)/watch", path)
            if m:
                post = next((t for t in db["training"] if t["id"] == m.group(1)), None)
                if not post:
                    return self._err("not found", 404)
                if not any(v["userId"] == me["id"] for v in post["views"]):
                    post["views"].append({"userId": me["id"], "at": now()})
                    save_db(db)
                return self._send_json({"ok": True, "views": post["views"]})

            m = re.fullmatch(r"/api/training/([^/]+)/takeaway", path)
            if m:
                post = next((t for t in db["training"] if t["id"] == m.group(1)), None)
                if not post:
                    return self._err("not found", 404)
                text = (body.get("text") or "").strip()
                if not text:
                    return self._err("Add your main takeaway (1 sentence)")
                question = (body.get("question") or "").strip()
                tk = post.setdefault("takeaways", [])
                existing = next((x for x in tk if x["userId"] == me["id"]), None)
                if existing:
                    existing["text"], existing["question"], existing["at"] = text, question, now()
                else:
                    tk.append({"userId": me["id"], "text": text, "question": question, "at": now()})
                # submitting a takeaway also counts as watched
                if not any(v["userId"] == me["id"] for v in post.get("views", [])):
                    post.setdefault("views", []).append({"userId": me["id"], "at": now()})
                save_db(db)
                return self._send_json({"ok": True, "takeaways": tk})

        return self._err("not found", 404)

    # ---- PATCH (edit) ----
    def api_patch(self, path):
        body = self._body()
        with _lock:
            me = self._me()
            if not me:
                return self._err("not logged in", 401)

            m = re.fullmatch(r"/api/notes/([^/]+)", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                if me["role"] != "admin" and note["author"] != me["id"]:
                    return self._err("forbidden", 403)
                text = (body.get("text") or "").strip()
                if not text:
                    return self._err("text required")
                note["text"] = text
                save_db(db)
                return self._send_json(note)

            m = re.fullmatch(r"/api/items/([^/]+)", path)
            if m:
                item = next((i for i in db["items"] if i["id"] == m.group(1)), None)
                if not item:
                    return self._err("not found", 404)
                if me["role"] != "admin" and item["author"] != me["id"]:
                    return self._err("forbidden", 403)
                if "text" in body:
                    t = (body.get("text") or "").strip()
                    if not t:
                        return self._err("text required")
                    item["text"] = t
                if "time" in body:
                    item["time"] = body.get("time") or ""
                if "end" in body:
                    item["end"] = body.get("end") or ""
                save_db(db)
                return self._send_json(item)

            m = re.fullmatch(r"/api/users/([^/]+)/role", path)
            if m:
                if me["role"] != "admin":
                    return self._err("admin only", 403)
                target = user_by_id(m.group(1))
                if not target:
                    return self._err("not found", 404)
                target["role"] = "admin" if body.get("role") == "admin" else "member"
                save_db(db)
                return self._send_json(public_user(target))

        return self._err("not found", 404)

    # ---- DELETE ----
    def api_delete(self, path):
        with _lock:
            me = self._me()
            if not me:
                return self._err("not logged in", 401)

            m = re.fullmatch(r"/api/notes/([^/]+)/replies/([^/]+)", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                reply = next((r for r in note.get("replies", []) if r["id"] == m.group(2)), None)
                if not reply:
                    return self._err("not found", 404)
                if me["role"] != "admin" and reply["author"] != me["id"]:
                    return self._err("forbidden", 403)
                note["replies"] = [r for r in note["replies"] if r["id"] != reply["id"]]
                save_db(db)
                return self._send_json({"ok": True})

            m = re.fullmatch(r"/api/notes/([^/]+)", path)
            if m:
                note = next((n for n in db["notes"] if n["id"] == m.group(1)), None)
                if not note:
                    return self._err("not found", 404)
                if me["role"] != "admin" and note["author"] != me["id"]:
                    return self._err("forbidden", 403)
                db["notes"] = [n for n in db["notes"] if n["id"] != note["id"]]
                save_db(db)
                return self._send_json({"ok": True})

            m = re.fullmatch(r"/api/items/([^/]+)/replies/([^/]+)", path)
            if m:
                item = next((i for i in db["items"] if i["id"] == m.group(1)), None)
                if not item:
                    return self._err("not found", 404)
                reply = next((r for r in item.get("replies", []) if r["id"] == m.group(2)), None)
                if not reply:
                    return self._err("not found", 404)
                if me["role"] != "admin" and reply["author"] != me["id"]:
                    return self._err("forbidden", 403)
                item["replies"] = [r for r in item["replies"] if r["id"] != reply["id"]]
                save_db(db)
                return self._send_json({"ok": True})

            m = re.fullmatch(r"/api/items/([^/]+)", path)
            if m:
                item = next((i for i in db["items"] if i["id"] == m.group(1)), None)
                if not item:
                    return self._err("not found", 404)
                if me["role"] != "admin" and item["author"] != me["id"]:
                    return self._err("forbidden", 403)
                db["items"] = [i for i in db["items"] if i["id"] != item["id"]]
                save_db(db)
                return self._send_json({"ok": True})

            m = re.fullmatch(r"/api/training/([^/]+)", path)
            if m:
                post = next((t for t in db["training"] if t["id"] == m.group(1)), None)
                if not post:
                    return self._err("not found", 404)
                if me["role"] != "admin" and post["author"] != me["id"]:
                    return self._err("forbidden", 403)
                db["training"] = [t for t in db["training"] if t["id"] != post["id"]]
                save_db(db)
                return self._send_json({"ok": True})

        return self._err("not found", 404)


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"\n  2 Minute Drill running -> http://localhost:{PORT}")
    print("  (Press Ctrl+C to stop)\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")
        server.shutdown()


if __name__ == "__main__":
    main()
