import os
import random
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, EmailStr
import psycopg
from psycopg.rows import dict_row

load_dotenv()

TOTAL_PARTICIPANTS = int(os.getenv("TOTAL_PARTICIPANTS", "10"))
DATABASE_URL = os.getenv("DATABASE_URL", "")
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
SENDER_EMAIL = os.getenv("SENDER_EMAIL", "onboarding@resend.dev")

app = FastAPI(title="Blind Exchange Gift")


def get_conn():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set.")
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS participants (
                id SERIAL PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                codename TEXT UNIQUE NOT NULL,
                wishlist TEXT NOT NULL,
                assigned_to_id INTEGER,
                email_sent BOOLEAN NOT NULL DEFAULT FALSE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        conn.execute("""
            INSERT INTO meta (key, value)
            VALUES ('draw_completed', 'false')
            ON CONFLICT (key) DO NOTHING
        """)
        conn.commit()


@app.on_event("startup")
def on_startup():
    init_db()


class Submission(BaseModel):
    email: EmailStr
    codename: str
    wishlist: str


def generate_derangement(ids: list[int]) -> dict[int, int]:
    if len(ids) < 2:
        raise ValueError("At least 2 participants are required.")
    receivers = ids[:]
    while True:
        random.shuffle(receivers)
        if all(giver != receiver for giver, receiver in zip(ids, receivers)):
            return dict(zip(ids, receivers))


def send_assignment_email(to_email: str, target_codename: str, target_wishlist: str):
    if not RESEND_API_KEY:
        raise RuntimeError("RESEND_API_KEY is not set.")

    body_text = (
        "Everyone has submitted their codenames and wishlists!\n\n"
        "Here is who you will be gifting for the Christmas exchange:\n"
        f"Codename: {target_codename}\n"
        f"Wishlist:\n{target_wishlist}\n\n"
        "Remember: nobody knows who anyone else is until the reveal!"
    )

    resp = httpx.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {RESEND_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "from": SENDER_EMAIL,
            "to": [to_email],
            "subject": "Your Christmas Exchange Gift Assignment",
            "text": body_text,
        },
        timeout=15.0,
    )
    resp.raise_for_status()


@app.get("/api/status")
def get_status():
    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM participants").fetchone()["c"]
        draw_done = (
            conn.execute("SELECT value FROM meta WHERE key = 'draw_completed'").fetchone()["value"]
            == "true"
        )
    return {
        "submitted_count": count,
        "total_participants": TOTAL_PARTICIPANTS,
        "draw_completed": draw_done,
    }


@app.post("/api/submit")
def submit_entry(data: Submission):
    email = data.email.strip().lower()
    codename = data.codename.strip()
    wishlist = data.wishlist.strip()

    if not codename or not wishlist:
        raise HTTPException(status_code=400, detail="Codename and wishlist are required.")

    with get_conn() as conn:
        draw_done = (
            conn.execute("SELECT value FROM meta WHERE key = 'draw_completed'").fetchone()["value"]
            == "true"
        )
        if draw_done:
            raise HTTPException(
                status_code=409,
                detail="All submissions are already complete and emails have been sent.",
            )

        count = conn.execute("SELECT COUNT(*) AS c FROM participants").fetchone()["c"]
        if count >= TOTAL_PARTICIPANTS:
            raise HTTPException(status_code=409, detail="Participant limit has already been reached.")

        try:
            conn.execute(
                "INSERT INTO participants (email, codename, wishlist) VALUES (%s, %s, %s)",
                (email, codename, wishlist),
            )
            conn.commit()
        except psycopg.IntegrityError:
            conn.rollback()
            raise HTTPException(
                status_code=400,
                detail="That email or codename has already been submitted.",
            )

        rows = conn.execute("SELECT id, email, codename, wishlist FROM participants ORDER BY id").fetchall()
        if len(rows) == TOTAL_PARTICIPANTS:
            ids = [r["id"] for r in rows]
            by_id = {r["id"]: r for r in rows}
            mapping = generate_derangement(ids)

            for giver_id, receiver_id in mapping.items():
                giver = by_id[giver_id]
                receiver = by_id[receiver_id]
                send_assignment_email(
                    to_email=giver["email"],
                    target_codename=receiver["codename"],
                    target_wishlist=receiver["wishlist"],
                )
                conn.execute(
                    "UPDATE participants SET assigned_to_id = %s, email_sent = TRUE WHERE id = %s",
                    (receiver_id, giver_id),
                )

            conn.execute("UPDATE meta SET value = 'true' WHERE key = 'draw_completed'")
            conn.commit()
            return {
                "message": "Final submission received! Assignment emails have now been sent to everyone.",
                "draw_completed": True,
            }

    remaining = TOTAL_PARTICIPANTS - (count + 1)
    return {
        "message": f"Saved! Waiting for {remaining} more family member(s) before emails are sent.",
        "draw_completed": False,
    }


@app.get("/", response_class=HTMLResponse)
def home():
    return """
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1" />
      <title>Blind Exchange Gift</title>
      <style>
        body { font-family: system-ui, sans-serif; max-width: 520px; margin: 40px auto; padding: 0 16px; }
        label { display: block; margin-top: 14px; font-weight: 600; }
        input, textarea { width: 100%; padding: 10px; margin-top: 6px; box-sizing: border-box; }
        button { margin-top: 18px; padding: 12px 18px; cursor: pointer; width: 100%; }
        .status { background: #f3f4f6; padding: 12px; border-radius: 8px; margin-bottom: 18px; }
      </style>
    </head>
    <body>
      <h2>Christmas Exchange Gift</h2>
      <div class="status" id="status">Loading status...</div>
      <form id="form">
        <label>Your Email (to receive who you're gifting)</label>
        <input type="email" id="email" required placeholder="you@example.com" />

        <label>Your Codename</label>
        <input type="text" id="codename" required placeholder="e.g., Polar Bear" />

        <label>Your Wishlist</label>
        <textarea id="wishlist" rows="4" required placeholder="Gift ideas, preferences, or notes..."></textarea>

        <button type="submit">Submit</button>
      </form>
      <p id="result"></p>

      <script>
        async function refreshStatus() {
          const res = await fetch('/api/status');
          const data = await res.json();
          document.getElementById('status').textContent = data.draw_completed
            ? `All ${data.total_participants} submissions are in — emails have been sent!`
            : `Submissions: ${data.submitted_count} / ${data.total_participants}`;
        }

        document.getElementById('form').addEventListener('submit', async (e) => {
          e.preventDefault();
          const payload = {
            email: document.getElementById('email').value,
            codename: document.getElementById('codename').value,
            wishlist: document.getElementById('wishlist').value
          };
          const res = await fetch('/api/submit', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          });
          const data = await res.json();
          document.getElementById('result').textContent = data.message || data.detail;
          if (res.ok) {
            e.target.reset();
            refreshStatus();
          }
        });

        refreshStatus();
      </script>
    </body>
    </html>
    """