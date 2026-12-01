import os
import html
import random
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, EmailStr
import psycopg
from psycopg.rows import dict_row

load_dotenv(override=True)

TOTAL_PARTICIPANTS = int(os.getenv("TOTAL_PARTICIPANTS", "10"))
DATABASE_URL = os.getenv("DATABASE_URL", "")
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
SENDER_EMAIL = os.getenv("SENDER_EMAIL", "")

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
    if not BREVO_API_KEY or not SENDER_EMAIL:
        raise RuntimeError("BREVO_API_KEY or SENDER_EMAIL is not set.")

    body_text = (
        "🎄 Everyone has submitted their codenames and wishlists!\n\n"
        "Here is who you will be gifting for the Christmas exchange:\n"
        f"🎁 Codename: {target_codename}\n"
        f"📜 Wishlist:\n{target_wishlist}\n\n"
        "🤫 Remember: nobody knows who anyone else is until the reveal!"
    )

    safe_codename = html.escape(target_codename)
    safe_wishlist = html.escape(target_wishlist).replace("\n", "<br>")

    body_html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    </head>
    <body style="margin:0; padding:24px 12px; background-color:#0b2218; font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif; color:#1b2822;">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
        <tr>
          <td align="center">
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:540px; background-color:#fffdf8; border:2px solid #d97706; border-radius:16px; overflow:hidden;">
              <!-- Festive Top Strip -->
              <tr>
                <td style="background-color:#b91c1c; height:8px; font-size:0; line-height:0;">&nbsp;</td>
              </tr>
              <!-- Header Banner -->
              <tr>
                <td align="center" style="background-color:#143828; padding:24px 20px;">
                  <div style="font-size:28px; line-height:1.2; margin-bottom:6px;">❄️ 🎄 ❄️</div>
                  <h1 style="margin:0; font-size:22px; color:#ffffff; letter-spacing:0.3px;">
                    Christmas Exchange Gift
                  </h1>
                  <p style="margin:6px 0 0; font-size:13px; color:#fde68a; font-weight:600; text-transform:uppercase; letter-spacing:1px;">
                    Official Secret Draw Assignment
                  </p>
                </td>
              </tr>
              <!-- Main Content -->
              <tr>
                <td style="padding:26px 24px;">
                  <p style="margin:0 0 16px; font-size:15px; line-height:1.55; color:#1b2822;">
                    Ho, ho, ho! Everyone has submitted their codenames and wishlists. Here is the person you'll be gifting this Christmas:
                  </p>

                  <!-- Gift Recipient Card -->
                  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#fef3c7; border:1.5px solid #f59e0b; border-radius:12px; margin:18px 0;">
                    <tr>
                      <td style="padding:18px 20px;">
                        <div style="font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:0.8px; color:#92400e;">
                          🎁 Your Giftee's Codename
                        </div>
                        <div style="margin:4px 0 16px; font-size:22px; font-weight:800; color:#991b1b;">
                          {safe_codename}
                        </div>

                        <div style="border-top:1px dashed #d97706; padding-top:14px;">
                          <div style="font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:0.8px; color:#92400e; margin-bottom:6px;">
                            📜 Their Wishlist
                          </div>
                          <div style="font-size:15px; line-height:1.6; color:#1b2822;">
                            {safe_wishlist}
                          </div>
                        </div>
                      </td>
                    </tr>
                  </table>

                  <p style="margin:18px 0 0; padding:12px 14px; background-color:#ecfdf5; border:1px solid #86efac; border-radius:10px; font-size:13.5px; line-height:1.5; color:#14532d;">
                    🤫 <strong>Keep it a secret!</strong> Nobody knows who anyone else is until the big gift reveal.
                  </p>
                </td>
              </tr>
              <!-- Footer -->
              <tr>
                <td align="center" style="padding:14px 20px 20px; border-top:1px dashed #cbd5e1; font-size:12px; color:#4b6056;">
                  ✨ Sent by your Family Blind Exchange Gift App ✨
                </td>
              </tr>
            </table>
          </td>
        </tr>
      </table>
    </body>
    </html>
    """

    resp = httpx.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={
            "api-key": BREVO_API_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json={
            "sender": {"name": "Christmas Exchange Gift", "email": SENDER_EMAIL},
            "to": [{"email": to_email}],
            "subject": "🎄 Your Christmas Exchange Gift Assignment",
            "textContent": body_text,
            "htmlContent": body_html,
        },
        timeout=15.0,
    )
    if resp.is_error:
        raise RuntimeError(f"Brevo error ({resp.status_code}): {resp.text}")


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
        except psycopg.IntegrityError:
            conn.rollback()
            raise HTTPException(
                status_code=400,
                detail="That email or codename has already been submitted.",
            )

        rows = conn.execute(
            "SELECT id, email, codename, wishlist FROM participants ORDER BY id"
        ).fetchall()

        if len(rows) == TOTAL_PARTICIPANTS:
            ids = [r["id"] for r in rows]
            by_id = {r["id"]: r for r in rows}
            mapping = generate_derangement(ids)

            try:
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
            except Exception as exc:
                conn.rollback()
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to send assignment emails: {exc}",
                )

            return {
                "message": "Final submission received! Assignment emails have now been sent to everyone.",
                "draw_completed": True,
            }

        conn.commit()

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
      <link
        rel="icon"
        type="image/svg+xml"
        href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect x='27' y='48' width='10' height='11' rx='2' fill='%237c2d12'/%3E%3Cpolygon points='32,6 14,28 50,28' fill='%2315803d'/%3E%3Cpolygon points='32,18 11,40 53,40' fill='%23166534'/%3E%3Cpolygon points='32,29 9,50 55,50' fill='%2314532d'/%3E%3Ccircle cx='26' cy='25' r='3' fill='%23ef4444'/%3E%3Ccircle cx='39' cy='24' r='3' fill='%23facc15'/%3E%3Ccircle cx='22' cy='43' r='3.2' fill='%23facc15'/%3E%3Ccircle cx='34' cy='38' r='3' fill='%2338bdf8'/%3E%3Ccircle cx='43' cy='45' r='3.2' fill='%23ef4444'/%3E%3Cpolygon points='32,2 34.2,7.2 39.8,7.6 35.5,11.2 36.8,16.6 32,13.6 27.2,16.6 28.5,11.2 24.2,7.6 29.8,7.2' fill='%23fde047'/%3E%3C/svg%3E"
      />
      <style>
        :root {
          --pine-deep: #0b2218;
          --pine-rich: #143828;
          --card-bg: #fffdf8;
          --text-main: #1b2822;
          --text-muted: #4b6056;
          --crimson: #b91c1c;
          --crimson-bright: #dc2626;
          --crimson-dark: #991b1b;
          --gold: #d97706;
          --gold-soft: #fef3c7;
          --border: #d8e2db;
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
            radial-gradient(circle at 12% 14%, rgba(250, 204, 21, 0.2), transparent 34%),
            radial-gradient(circle at 88% 12%, rgba(220, 38, 38, 0.24), transparent 38%),
            radial-gradient(circle at 50% 95%, rgba(22, 101, 52, 0.35), transparent 50%),
            linear-gradient(165deg, var(--pine-deep), var(--pine-rich));
          padding: 28px 16px 52px;
          position: relative;
          overflow-x: hidden;
        }

        .snowflakes {
          position: fixed;
          inset: 0;
          pointer-events: none;
          z-index: 0;
          overflow: hidden;
        }

        .flake {
          position: absolute;
          top: -12px;
          color: rgba(255, 255, 255, 0.75);
          font-size: 1rem;
          animation: fall linear infinite;
          user-select: none;
        }

        .flake:nth-child(1) { left: 8%; font-size: 0.85rem; animation-duration: 11s; animation-delay: 0s; }
        .flake:nth-child(2) { left: 20%; font-size: 1.15rem; animation-duration: 14s; animation-delay: -3s; }
        .flake:nth-child(3) { left: 34%; font-size: 0.75rem; animation-duration: 10s; animation-delay: -6s; }
        .flake:nth-child(4) { left: 50%; font-size: 1.1rem; animation-duration: 13s; animation-delay: -2s; }
        .flake:nth-child(5) { left: 66%; font-size: 0.9rem; animation-duration: 12s; animation-delay: -8s; }
        .flake:nth-child(6) { left: 80%; font-size: 1.2rem; animation-duration: 15s; animation-delay: -4s; }
        .flake:nth-child(7) { left: 92%; font-size: 0.8rem; animation-duration: 10.5s; animation-delay: -7s; }

        @keyframes fall {
          0% {
            transform: translateY(-10px) translateX(0px);
            opacity: 0;
          }
          15% {
            opacity: 0.85;
          }
          85% {
            opacity: 0.85;
          }
          100% {
            transform: translateY(105vh) translateX(18px);
            opacity: 0;
          }
        }

        .container {
          position: relative;
          z-index: 1;
          max-width: 550px;
          margin: 0 auto;
          background: var(--card-bg);
          border: 2px solid rgba(217, 119, 6, 0.5);
          border-radius: 20px;
          padding: 0 0 28px;
          box-shadow: 0 24px 56px rgba(0, 0, 0, 0.42);
          overflow: hidden;
        }

        .candy-bar {
          height: 10px;
          background: repeating-linear-gradient(
            -45deg,
            #b91c1c,
            #b91c1c 10px,
            #fffdf8 10px,
            #fffdf8 20px,
            #15803d 20px,
            #15803d 30px,
            #fffdf8 30px,
            #fffdf8 40px
          );
        }

        .lights {
          display: flex;
          justify-content: space-around;
          padding: 10px 20px 2px;
          background: #102b1f;
          border-bottom: 1px solid #234d3a;
        }

        .bulb {
          width: 10px;
          height: 13px;
          border-radius: 50% 50% 45% 45%;
          display: inline-block;
          animation: twinkle 1.8s ease-in-out infinite alternate;
        }

        .bulb:nth-child(4n+1) { background: #ef4444; box-shadow: 0 0 8px #ef4444; animation-delay: 0s; }
        .bulb:nth-child(4n+2) { background: #facc15; box-shadow: 0 0 8px #facc15; animation-delay: 0.45s; }
        .bulb:nth-child(4n+3) { background: #38bdf8; box-shadow: 0 0 8px #38bdf8; animation-delay: 0.9s; }
        .bulb:nth-child(4n+4) { background: #4ade80; box-shadow: 0 0 8px #4ade80; animation-delay: 1.35s; }

        @keyframes twinkle {
          from { opacity: 0.45; transform: scale(0.92); }
          to { opacity: 1; transform: scale(1.08); }
        }

        .content {
          padding: 22px 24px 0;
        }

        .badge-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          flex-wrap: wrap;
          margin-bottom: 10px;
        }

        .ribbon {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          background: var(--gold-soft);
          color: #92400e;
          border: 1px solid #f59e0b;
          font-size: 0.76rem;
          font-weight: 700;
          letter-spacing: 0.04em;
          text-transform: uppercase;
          padding: 4px 10px;
          border-radius: 999px;
        }

        .secret-pill {
          font-size: 0.78rem;
          font-weight: 600;
          color: #991b1b;
          background: #fee2e2;
          border: 1px solid #fca5a5;
          padding: 4px 10px;
          border-radius: 999px;
        }

        h2 {
          margin: 0 0 6px;
          font-size: 1.65rem;
          color: var(--pine-deep);
          line-height: 1.2;
        }

        .subtitle {
          margin: 0 0 18px;
          color: var(--text-muted);
          font-size: 0.94rem;
          line-height: 1.48;
        }

        .status {
          background: #ecfdf5;
          border: 1px solid #86efac;
          color: #14532d;
          padding: 12px 14px;
          border-radius: 12px;
          margin-bottom: 20px;
          font-weight: 600;
          font-size: 0.94rem;
        }

        .status.done {
          background: #fef3c7;
          border-color: #f59e0b;
          color: #78350f;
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
          border-color: var(--crimson-bright);
          box-shadow: 0 0 0 3px rgba(220, 38, 38, 0.15);
        }

        button {
          margin-top: 20px;
          padding: 13px 18px;
          width: 100%;
          border: none;
          border-radius: 12px;
          background: linear-gradient(135deg, var(--crimson), var(--crimson-bright));
          color: #ffffff;
          font-family: inherit;
          font-size: 1rem;
          font-weight: 700;
          cursor: pointer;
          box-shadow: 0 8px 18px rgba(185, 28, 28, 0.3);
          transition: transform 0.12s ease, background 0.15s ease;
        }

        button:hover {
          background: linear-gradient(135deg, var(--crimson-dark), var(--crimson));
          transform: translateY(-1px);
        }

        button:active {
          transform: translateY(0);
        }

        button:disabled {
          opacity: 0.65;
          cursor: not-allowed;
          transform: none;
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
          line-height: 1.45;
        }
      </style>
    </head>
    <body>
      <div class="snowflakes" aria-hidden="true">
        <span class="flake">❄</span>
        <span class="flake">❅</span>
        <span class="flake">❄</span>
        <span class="flake">❆</span>
        <span class="flake">❄</span>
        <span class="flake">❅</span>
        <span class="flake">❄</span>
      </div>

      <main class="container">
        <div class="candy-bar" aria-hidden="true"></div>
        <div class="lights" aria-hidden="true">
          <span class="bulb"></span>
          <span class="bulb"></span>
          <span class="bulb"></span>
          <span class="bulb"></span>
          <span class="bulb"></span>
          <span class="bulb"></span>
          <span class="bulb"></span>
          <span class="bulb"></span>
        </div>

        <div class="content">
          <div class="badge-row">
            <span class="ribbon">🎄 Family Christmas Draw</span>
            <span class="secret-pill">💰 Worth ₱200 &amp; Above</span>
          </div>

          <h2>Exchange Gift Wishlist</h2>
          <p class="subtitle">
            Enter your email, pick a secret codename, and share your wishlist. Once every family member submits, randomly everyone gets an email with who they're gifting!
          </p>

          <div class="status" id="status">Loading submission count...</div>

          <form id="form">
            <label for="email">Your Email</label>
            <span class="hint">Where you'll receive the codename and wishlist of who you're gifting.</span>
            <input type="email" id="email" required placeholder="you@example.com" />

            <label for="codename">Your Codename</label>
            <span class="hint">Pick a unique holiday codename—no real names needed.</span>
            <input type="text" id="codename" required placeholder="e.g., Jingle Fox" />

            <label for="wishlist">Your Wishlist (₱200 &amp; Above)</label>
            <span class="hint">Share gift ideas, favorite snacks, colors, or helpful notes.</span>
            <textarea id="wishlist" rows="4" required placeholder="e.g., Warm hoodies, coffee, snacks, board games..."></textarea>

            <button type="submit">🎄 Submit Codename &amp; Wishlist</button>
          </form>

          <div class="result" id="result"></div>

          <div class="footer-note">
            ✨ Emails are sent only after all submissions are complete • Nobody sees who anyone else is beforehand.<br />
            📬 <strong>Tip:</strong> Once all submissions are in, check your <strong>Promotions</strong> tab or <strong>Spam</strong> folder if you don't see the email in Primary!
          </div>
        </div>
      </main>

      <script>
        const STORAGE_KEY = 'blind_exchange_submitted_codename';

        function applyDeviceLock() {
          const savedCodename = localStorage.getItem(STORAGE_KEY);
          const form = document.getElementById('form');
          let lockBanner = document.getElementById('device-lock-banner');

          if (savedCodename) {
            form.style.display = 'none';
            if (!lockBanner) {
              lockBanner = document.createElement('div');
              lockBanner.id = 'device-lock-banner';
              lockBanner.className = 'result show ok';
              lockBanner.style.marginTop = '0';
              form.parentNode.insertBefore(lockBanner, form);
            }
            lockBanner.innerHTML = `
              ✅ <strong>You're already registered on this device</strong> as <strong>${savedCodename}</strong>.<br />
              <span style="font-size:0.84rem; display:inline-block; margin-top:6px;">
                Sharing this phone with another family member?
                <a href="#" id="unlock-device" style="color:#065f46; font-weight:700;">Submit another entry</a>
              </span>
            `;
            document.getElementById('unlock-device').addEventListener('click', (e) => {
              e.preventDefault();
              localStorage.removeItem(STORAGE_KEY);
              lockBanner.remove();
              form.style.display = 'block';
            });
          }
        }

        async function refreshStatus() {
          const res = await fetch('/api/status');
          const data = await res.json();
          const el = document.getElementById('status');
          if (data.draw_completed) {
            el.className = 'status done';
            el.textContent = `🎁 All ${data.total_participants} submissions are in — assignment emails have been sent! (Check Promotions or Spam if not in Primary)`;
          } else {
            el.className = 'status';
            el.textContent = `🎄 Submissions received: ${data.submitted_count} / ${data.total_participants}`;
          }
        }

        document.getElementById('form').addEventListener('submit', async (e) => {
          e.preventDefault();
          const resultEl = document.getElementById('result');
          const submitBtn = e.target.querySelector('button[type="submit"]');
          submitBtn.disabled = true;
          submitBtn.textContent = 'Submitting...';

          try {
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

            const rawText = await res.text();
            let data = {};
            try { data = JSON.parse(rawText); } catch (_) {}

            resultEl.textContent = data.message || data.detail || rawText || `Request failed (${res.status})`;
            resultEl.className = res.ok ? 'result show ok' : 'result show err';

            if (res.ok) {
              localStorage.setItem(STORAGE_KEY, payload.codename.trim());
              e.target.reset();
              applyDeviceLock();
              refreshStatus();
            }
          } catch (err) {
            resultEl.textContent = 'Network error: ' + err.message;
            resultEl.className = 'result show err';
          } finally {
            submitBtn.disabled = false;
            submitBtn.textContent = '🎄 Submit Codename & Wishlist';
          }
        });

        applyDeviceLock();
        refreshStatus();
      </script>
    </body>
    </html>
    """