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
    <html lang="en">
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1" />
      <title>Blind Christmas Exchange Gift</title>
      <style>
        :root {
          --pine-dark: #0f291e;
          --pine-mid: #194230;
          --card-bg: rgba(255, 250, 240, 0.96);
          --text-main: #1d2923;
          --text-muted: #4e6158;
          --crimson: #b91c1c;
          --crimson-hover: #991b1b;
          --gold: #d97706;
          --gold-light: #fef3c7;
          --border: #d6dfd8;
        }

        * {
          box-sizing: border-box;
        }

        body {
          margin: 0;
          min-height: 100vh;
          font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
          color: var(--text-main);
          background:
            radial-gradient(circle at 15% 15%, rgba(217, 119, 6, 0.22), transparent 35%),
            radial-gradient(circle at 85% 10%, rgba(185, 28, 28, 0.25), transparent 40%),
            linear-gradient(160deg, var(--pine-dark), var(--pine-mid));
          padding: 32px 16px 48px;
          position: relative;
          overflow-x: hidden;
        }

        /* Subtle festive snow dots */
        body::before {
          content: "";
          position: fixed;
          inset: 0;
          pointer-events: none;
          background-image:
            radial-gradient(2px 2px at 12% 20%, rgba(255, 255, 255, 0.55), transparent),
            radial-gradient(3px 3px at 28% 65%, rgba(255, 255, 255, 0.4), transparent),
            radial-gradient(2px 2px at 45% 30%, rgba(255, 255, 255, 0.5), transparent),
            radial-gradient(2.5px 2.5px at 67% 50%, rgba(255, 255, 255, 0.45), transparent),
            radial-gradient(2px 2px at 82% 25%, rgba(255, 255, 255, 0.55), transparent),
            radial-gradient(3px 3px at 90% 75%, rgba(255, 255, 255, 0.35), transparent);
          z-index: 0;
        }

        .container {
          position: relative;
          z-index: 1;
          max-width: 540px;
          margin: 0 auto;
          background: var(--card-bg);
          border: 2px solid rgba(217, 119, 6, 0.45);
          border-radius: 18px;
          padding: 28px 24px;
          box-shadow: 0 20px 50px rgba(0, 0, 0, 0.35);
        }

        .top-ribbon {
          display: inline-block;
          background: var(--gold-light);
          color: #92400e;
          border: 1px solid #f59e0b;
          font-size: 0.78rem;
          font-weight: 700;
          letter-spacing: 0.04em;
          text-transform: uppercase;
          padding: 4px 10px;
          border-radius: 999px;
          margin-bottom: 10px;
        }

        h2 {
          margin: 0 0 6px;
          font-size: 1.65rem;
          color: var(--pine-dark);
          line-height: 1.2;
        }

        .subtitle {
          margin: 0 0 18px;
          color: var(--text-muted);
          font-size: 0.95rem;
          line-height: 1.45;
        }

        .status {
          background: #ecfdf5;
          border: 1px solid #a7f3d0;
          color: #065f46;
          padding: 12px 14px;
          border-radius: 12px;
          margin-bottom: 20px;
          font-weight: 600;
          font-size: 0.94rem;
        }

        .status.done {
          background: #fef3c7;
          border-color: #fcd34d;
          color: #92400e;
        }

        label {
          display: block;
          margin-top: 14px;
          font-weight: 600;
          font-size: 0.92rem;
          color: var(--text-main);
        }

        .hint {
          display: block;
          font-size: 0.8rem;
          color: var(--text-muted);
          margin-top: 2px;
        }

        input,
        textarea {
          width: 100%;
          padding: 11px 12px;
          margin-top: 6px;
          border: 1.5px solid var(--border);
          border-radius: 10px;
          background: #ffffff;
          color: var(--text-main);
          font-family: inherit;
          font-size: 0.96rem;
          transition: border-color 0.15s ease, box-shadow 0.15s ease;
        }

        input:focus,
        textarea:focus {
          outline: none;
          border-color: var(--crimson);
          box-shadow: 0 0 0 3px rgba(185, 28, 28, 0.14);
        }

        button {
          margin-top: 20px;
          padding: 13px 18px;
          width: 100%;
          border: none;
          border-radius: 12px;
          background: linear-gradient(135deg, var(--crimson), #dc2626);
          color: #ffffff;
          font-family: inherit;
          font-size: 1rem;
          font-weight: 700;
          cursor: pointer;
          box-shadow: 0 8px 18px rgba(185, 28, 28, 0.28);
          transition: transform 0.12s ease, background 0.15s ease;
        }

        button:hover {
          background: linear-gradient(135deg, var(--crimson-hover), var(--crimson));
          transform: translateY(-1px);
        }

        button:active {
          transform: translateY(0);
        }

        .result {
          margin-top: 16px;
          padding: 12px 14px;
          border-radius: 10px;
          font-size: 0.92rem;
          font-weight: 500;
          display: none;
        }

        .result.show {
          display: block;
        }

        .result.ok {
          background: #ecfdf5;
          border: 1px solid #6ee7b7;
          color: #065f46;
        }

        .result.err {
          background: #fef2f2;
          border: 1px solid #fca5a5;
          color: #991b1b;
        }

        .footer-note {
          margin-top: 22px;
          padding-top: 14px;
          border-top: 1px dashed #cbd5e1;
          font-size: 0.82rem;
          color: var(--text-muted);
          text-align: center;
          line-height: 1.4;
        }
      </style>
    </head>
    <body>
      <main class="container">
        <div class="top-ribbon">Holiday Secret Draw</div>
        <h2>Christmas Exchange Gift</h2>
        <p class="subtitle">
          Pick a secret codename and share your wishlist. Nobody sees who anyone is—emails go out automatically once everyone submits!
        </p>

        <div class="status" id="status">Loading submission count...</div>

        <form id="form">
          <label for="email">Your Email</label>
          <span class="hint">Where you'll receive the codename and wishlist of who you're gifting.</span>
          <input type="email" id="email" required placeholder="you@example.com" />

          <label for="codename">Your Codename</label>
          <span class="hint">Choose something fun and unique—no real names needed.</span>
          <input type="text" id="codename" required placeholder="e.g., Crimson Reindeer" />

          <label for="wishlist">Your Wishlist</label>
          <span class="hint">Add gift ideas, colors, snacks, or helpful preferences.</span>
          <textarea id="wishlist" rows="4" required placeholder="e.g., Cozy socks, coffee beans, board games..."></textarea>

          <button type="submit">Submit Codename &amp; Wishlist</button>
        </form>

        <div class="result" id="result"></div>

        <div class="footer-note">
          Blind codename draw • Emails only send after every family member joins.
        </div>
      </main>

      <script>
        async function refreshStatus() {
          const res = await fetch('/api/status');
          const data = await res.json();
          const el = document.getElementById('status');
          if (data.draw_completed) {
            el.className = 'status done';
            el.textContent = `All ${data.total_participants} submissions are in — assignment emails have been sent!`;
          } else {
            el.className = 'status';
            el.textContent = `Submissions received: ${data.submitted_count} / ${data.total_participants}`;
          }
        }

        document.getElementById('form').addEventListener('submit', async (e) => {
          e.preventDefault();
          const resultEl = document.getElementById('result');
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

          resultEl.textContent = data.message || data.detail;
          resultEl.className = res.ok ? 'result show ok' : 'result show err';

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