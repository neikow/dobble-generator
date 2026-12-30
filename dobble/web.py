"""Web app: one shared password, one shared deck."""

import hashlib
import hmac
import io
import os
import secrets
import threading
import time
from collections import deque
from datetime import timedelta
from pathlib import Path

from flask import Flask, Response, abort, redirect, render_template, request, send_file, session, url_for
from flask.sessions import SecureCookieSessionInterface
from werkzeug.middleware.proxy_fix import ProxyFix

from .colors import ink_for, make_palette
from .deck import DIFFERENCE_SETS, generate_deck, symbols_needed
from .images import MAX_BACK_SIDE, ImageError, process_image
from .layout import layout_card
from .pdf import render_pdf
from .sheet import CUSTOM, PAPERS, SheetError, plan_sheet
from .store import Store

MAX_SEED = 999_999_999
MAX_SLOTS = max(map(symbols_needed, DIFFERENCE_SETS))
MAX_IDEA, MAX_CATEGORY = 100, 40  # characters
MAX_FAILURES, FAILURE_WINDOW = 10, 60  # wrong passwords allowed per address, per seconds
HEARTBEAT = 15  # seconds; keeps proxies from cutting /events, and notices closed pages


class SessionInterface(SecureCookieSessionInterface):
    def get_cookie_secure(self, app):
        return request.is_secure  # HTTPS-only online, still usable on http://localhost


def create_app(password: str | None = None, data_dir: str | Path | None = None) -> Flask:
    password = password or os.environ.get("DOBBLE_PASSWORD")
    if not password:
        raise RuntimeError("Set DOBBLE_PASSWORD (see .env.example)")
    store = Store(Path(data_dir or os.environ.get("DOBBLE_DATA") or "data").resolve())

    app = Flask(__name__)
    version = _version(Path(app.root_path))
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0)
    app.session_interface = SessionInterface()
    # Mixing the password in means changing it signs everyone out.
    app.secret_key = hashlib.sha256(_secret(store.root) + password.encode()).digest()
    app.config.update(
        MAX_CONTENT_LENGTH=30 * 1024 * 1024,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_NAME="dobble",
        SESSION_COOKIE_SAMESITE="Lax",
    )
    failures: dict[str, deque[float]] = {}  # by client address
    failures_lock = threading.Lock()

    @app.before_request
    def guard():
        if request.method == "POST" and request.headers.get("Sec-Fetch-Site") not in (
            None,
            "none",
            "same-origin",
        ):
            abort(403)  # a form on another site
        if request.endpoint in ("login", "static", "healthz") or session.get("ok"):
            return None
        return redirect(url_for("login")) if request.method == "GET" else abort(401)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return render_template("login.html")
        with failures_lock:
            now = time.monotonic()
            for address, times in list(failures.items()):
                while times and now - times[0] > FAILURE_WINDOW:
                    times.popleft()
                if not times:
                    del failures[address]
            mine = failures.get(request.remote_addr, deque())
            if len(mine) >= MAX_FAILURES:
                message = "Too many wrong passwords. Try again in a minute."
                return render_template("login.html", error=message), 429
            given = request.form.get("password", "")
            if not hmac.compare_digest(given.encode(), password.encode()):
                mine.append(now)
                failures[request.remote_addr] = mine
                return render_template("login.html", error="Wrong password."), 401
        session.permanent = True
        session["ok"] = True
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/healthz")
    def healthz():
        store.load()
        return "ok"

    @app.get("/events")
    def events():
        """Server-sent events: the revision, now and after every change.

        Holds a server thread for as long as the page is open.
        """

        def stream():
            sent = None
            while True:
                revision = store.wait_for_change(sent, HEARTBEAT) if sent else store.revision()
                yield f"data: {revision}\n\n" if revision != sent else ": still here\n\n"
                sent = revision

        # no-transform: a proxy compressing this could hold messages back.
        headers = {"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"}
        return Response(stream(), mimetype="text/event-stream", headers=headers)

    @app.get("/")
    def index():
        """The collection: photos and ideas, by category."""
        revision = store.revision()  # before load(): at worst the page refreshes once too often
        state = store.load()
        total = symbols_needed(state.per_card)
        filled = [slot for slot, image in enumerate(state.slots) if image]
        # Slots past the deck size are listed too if they hold something.
        slot_count = max(total, len(state.slots), *(slot + 1 for slot in state.ideas))
        groups = {name: [] for name in (*state.categories, "")}
        blank = []
        for slot in range(slot_count):
            category = state.slot_categories.get(slot, "")
            if category or slot in filled or slot in state.ideas:
                groups[category].append(slot)
            elif slot < total:
                blank.append(slot)
        return render_template(
            "collection.html",
            revision=revision,
            version=version,
            state=state,
            total=total,
            groups=groups,
            blank=blank,
            filled=filled,
            photos=sum(slot < total for slot in filled),
            ideas=sum(slot < total and slot not in filled for slot in state.ideas),
            colors=_colors(total),
            max_idea=MAX_IDEA,
            max_category=MAX_CATEGORY,
        )

    @app.get("/cards")
    def cards():
        revision = store.revision()
        state = store.load()
        total = symbols_needed(state.per_card)
        deck = generate_deck(range(total), state.per_card, state.seed)
        return render_template(
            "cards.html",
            revision=revision,
            version=version,
            state=state,
            cards=[
                list(zip(card, layout_card(len(card), state.seed, i), strict=True))
                for i, card in enumerate(deck.cards)
            ],
            colors=_colors(total),
            sizes={k: symbols_needed(k) for k in DIFFERENCE_SETS},
            max_seed=MAX_SEED,
            papers=PAPERS,
            custom=CUSTOM,
        )

    @app.get("/print")
    def print_plan():
        """What the PDF would contain with these settings."""
        try:
            sheet = plan_sheet(request.args)
        except SheetError as error:
            return {"error": str(error)}, 400
        state = store.load()
        total = symbols_needed(state.per_card)
        missing = sum(not state.image(slot) for slot in range(total))
        return {
            "per_sheet": len(sheet.spots),
            "sheets": sheet.count(total),
            "back": bool(state.back),
            "missing": missing,
        }

    @app.get("/cards.pdf")
    def export_pdf():
        try:
            sheet = plan_sheet(request.args)
        except SheetError as error:
            abort(400, str(error))
        state, files = store.load_with_files()
        response = send_file(
            io.BytesIO(render_pdf(state, files, sheet)),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"dobble-{state.seed}-{sheet.paper}-{sheet.diameter / 10:g}cm.pdf",
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/back")
    def set_back():
        file = request.files.get("image")
        if not file:
            return {"error": "no file received"}, 400
        try:
            image = process_image(file.read(), MAX_BACK_SIDE)
        except ImageError as error:
            return {"error": str(error)}, 400
        store.set_back((file.filename or "image")[:100], image)
        return {}

    @app.post("/back/delete")
    def delete_back():
        store.remove_back()
        return redirect(url_for("cards"))

    @app.post("/deck")
    def set_deck():
        per_card = request.form.get("per_card", type=int)
        if request.form.get("random"):
            seed = secrets.randbelow(1_000_000)
        else:
            seed = request.form.get("seed", type=int)
        if seed is None or not 0 <= seed <= MAX_SEED or per_card not in DIFFERENCE_SETS:
            abort(400, "Invalid seed or card size")
        store.set_deck(seed, per_card)
        return redirect(url_for("cards"))

    @app.post("/images")
    def upload():
        """One file per request, so a big batch can't hit a size limit or fail as a whole."""
        slot = None
        if "slot" in request.form:
            slot = request.form.get("slot", type=int)
            if slot is None or not 0 <= slot < MAX_SLOTS:
                return {"error": "no such slot"}, 400
        file = request.files.get("image")
        if not file:
            return {"error": "no file received"}, 400
        name = (file.filename or "image")[:100]
        try:
            return {"slot": store.add(name, process_image(file.read()), slot)}
        except ImageError as error:
            return {"error": str(error)}, 400

    @app.post("/ideas/<int:slot>")
    def set_idea(slot):
        if slot >= MAX_SLOTS:
            abort(404)
        idea = " ".join(request.form.get("idea", "").split())[:MAX_IDEA]
        store.set_idea(slot, idea)
        return {"idea": idea}

    @app.post("/categories")
    def add_category():
        name = " ".join(request.form.get("name", "").split())[:MAX_CATEGORY]
        if not name:
            abort(400, "A category needs a name")
        store.add_category(name)
        return redirect(url_for("index"))

    @app.post("/categories/delete")
    def delete_category():
        store.delete_category(request.form.get("name", ""))
        return redirect(url_for("index"))

    @app.post("/move")
    def move():
        slot = request.form.get("slot", type=int)
        if slot is None or not 0 <= slot < MAX_SLOTS:
            abort(400)
        moved = store.move(slot, request.form.get("category", ""), request.form.get("image", ""))
        return {} if moved else ({}, 409)

    @app.post("/swap")
    def swap():
        a, b = request.form.get("a", type=int), request.form.get("b", type=int)
        if a is None or b is None or not (0 <= a < MAX_SLOTS and 0 <= b < MAX_SLOTS):
            abort(400)
        seen = request.form.get("a_image", ""), request.form.get("b_image", "")
        return {} if store.swap(a, b, seen) else ({}, 409)

    @app.get("/images/<image_id>")
    def image(image_id):
        state = store.load()
        if not any(known and known.id == image_id for known in (*state.slots, state.back)):
            abort(404)
        response = send_file(store.path(image_id), mimetype="image/webp")
        # The id is a hash of the content, so it can be cached forever.
        response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        return response

    @app.post("/images/<image_id>/delete")
    def delete_image(image_id):
        store.remove(image_id)
        return redirect(url_for("index"))

    return app


def _colors(total: int) -> list[tuple[str, str]]:
    """Background and text color of each slot's number."""
    return [(color, ink_for(color)) for color in make_palette(total)]


def _version(root: Path) -> str:
    """Changes when the page or its scripts do, so open pages know to reload."""
    files = sorted(p for folder in ("static", "templates") for p in (root / folder).rglob("*.*"))
    return hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()[:12]


def _secret(root: Path) -> bytes:
    path = root / "secret_key"
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(secrets.token_bytes(32))
    except FileExistsError:
        pass
    return path.read_bytes()
