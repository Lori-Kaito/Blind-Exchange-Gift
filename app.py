import os
import html
import random
import secrets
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
                email_sent BOOLEAN NOT NULL DEFAULT FALSE,
                edit_token TEXT
            )
        """)
        conn.execute("""
            ALTER TABLE participants
            ADD COLUMN IF NOT EXISTS edit_token TEXT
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


class LookupRequest(BaseModel):
    email: EmailStr
    codename: str


class UpdateRequest(BaseModel):
    edit_token: str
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

    edit_token = secrets.token_urlsafe(16)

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
                "INSERT INTO participants (email, codename, wishlist, edit_token) VALUES (%s, %s, %s, %s)",
                (email, codename, wishlist, edit_token),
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
                "edit_token": edit_token,
                "codename": codename,
                "wishlist": wishlist,
            }

        conn.commit()

    remaining = TOTAL_PARTICIPANTS - (count + 1)
    return {
        "message": f"Saved! Waiting for {remaining} more family member(s) before emails are sent.",
        "draw_completed": False,
        "edit_token": edit_token,
        "codename": codename,
        "wishlist": wishlist,
    }


@app.post("/api/lookup")
def lookup_entry(data: LookupRequest):
    email = data.email.strip().lower()
    codename = data.codename.strip()

    if not codename:
        raise HTTPException(status_code=400, detail="Codename is required.")

    with get_conn() as conn:
        draw_done = (
            conn.execute("SELECT value FROM meta WHERE key = 'draw_completed'").fetchone()["value"]
            == "true"
        )
        if draw_done:
            raise HTTPException(
                status_code=409,
                detail="All submissions are already complete and emails have been sent, so wishlists can no longer be edited.",
            )

        row = conn.execute(
            "SELECT id, codename, wishlist, edit_token FROM participants WHERE email = %s AND LOWER(codename) = LOWER(%s)",
            (email, codename),
        ).fetchone()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="No matching submission found. Please check your email and exact codename.",
            )

        token = row["edit_token"]
        if not token:
            token = secrets.token_urlsafe(16)
            conn.execute("UPDATE participants SET edit_token = %s WHERE id = %s", (token, row["id"]))
            conn.commit()

        return {
            "codename": row["codename"],
            "wishlist": row["wishlist"],
            "edit_token": token,
        }


@app.post("/api/update")
def update_entry(data: UpdateRequest):
    token = data.edit_token.strip()
    wishlist = data.wishlist.strip()

    if not token:
        raise HTTPException(status_code=400, detail="Missing edit token.")
    if not wishlist:
        raise HTTPException(status_code=400, detail="Wishlist cannot be empty.")

    with get_conn() as conn:
        draw_done = (
            conn.execute("SELECT value FROM meta WHERE key = 'draw_completed'").fetchone()["value"]
            == "true"
        )
        if draw_done:
            raise HTTPException(
                status_code=409,
                detail="All submissions are already complete and emails have been sent, so wishlists can no longer be edited.",
            )

        row = conn.execute(
            "SELECT id, codename FROM participants WHERE edit_token = %s",
            (token,),
        ).fetchone()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="Could not find your submission. Try loading it with your email and codename.",
            )

        conn.execute(
            "UPDATE participants SET wishlist = %s WHERE id = %s",
            (wishlist, row["id"]),
        )
        conn.commit()

        return {
            "message": f"✅ Updated! Your wishlist for {row['codename']} has been saved.",
            "codename": row["codename"],
            "wishlist": wishlist,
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
          --pine-deep: #081c14;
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
            radial-gradient(circle at 14% 12%, rgba(250, 204, 21, 0.24), transparent 36%),
            radial-gradient(circle at 86% 14%, rgba(220, 38, 38, 0.26), transparent 40%),
            radial-gradient(circle at 50% 94%, rgba(22, 101, 52, 0.42), transparent 55%),
            linear-gradient(165deg, var(--pine-deep), var(--pine-rich));
          padding: 28px 16px 52px;
          position: relative;
          overflow-x: hidden;
        }

        .bg-festive {
          position: fixed;
          inset: 0;
          pointer-events: none;
          z-index: 0;
          overflow: hidden;
        }

        .bokeh-orb {
          position: absolute;
          border-radius: 50%;
          filter: blur(28px);
          opacity: 0.28;
          animation: drift-orb ease-in-out infinite alternate;
        }

        @keyframes drift-orb {
          0%   { transform: translate(0, 0) scale(0.95); }
          100% { transform: translate(24px, -28px) scale(1.12); }
        }

        .bg-star {
          position: absolute;
          color: #fde68a;
          text-shadow: 0 0 8px rgba(253, 224, 71, 0.75);
          animation: pulse-star ease-in-out infinite alternate;
          user-select: none;
        }

        @keyframes pulse-star {
          0%   { opacity: 0.18; transform: scale(0.8); }
          100% { opacity: 0.9; transform: scale(1.2); }
        }

        .santa-sleigh {
          position: absolute;
          top: 7%;
          left: -220px;
          width: 190px;
          opacity: 0.26;
          animation: fly-sleigh 26s linear infinite;
        }

        @keyframes fly-sleigh {
          0%   { transform: translateX(0) translateY(8px) rotate(-2deg); }
          50%  { transform: translateX(calc(50vw + 110px)) translateY(-10px) rotate(1deg); }
          100% { transform: translateX(calc(100vw + 260px)) translateY(4px) rotate(-2deg); }
        }

        .flake {
          position: absolute;
          top: -28px;
          color: rgba(255, 255, 255, 0.85);
          text-shadow: 0 0 6px rgba(255, 255, 255, 0.4);
          animation: fall-sway linear infinite;
          user-select: none;
        }

        @keyframes fall-sway {
          0% {
            transform: translateY(-20px) translateX(0px) rotate(0deg);
            opacity: 0;
          }
          12% {
            opacity: var(--max-op, 0.85);
          }
          50% {
            transform: translateY(52vh) translateX(var(--sway, 22px)) rotate(180deg);
          }
          88% {
            opacity: var(--max-op, 0.85);
          }
          100% {
            transform: translateY(108vh) translateX(calc(var(--sway, 22px) * -0.6)) rotate(360deg);
            opacity: 0;
          }
        }

        .container {
          position: relative;
          z-index: 1;
          max-width: 560px;
          margin: 0 auto;
          background:
            radial-gradient(circle at top right, rgba(254, 243, 199, 0.55), transparent 45%),
            var(--card-bg);
          border: 2px solid rgba(217, 119, 6, 0.65);
          border-radius: 22px;
          padding: 0 0 24px;
          box-shadow:
            0 24px 60px rgba(0, 0, 0, 0.48),
            0 0 32px rgba(250, 204, 21, 0.16);
          overflow: hidden;
        }

        .candy-bar {
          height: 11px;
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
          padding: 12px 18px 8px;
          background: linear-gradient(180deg, #0c2319, #133526);
          border-bottom: 2px solid #24523e;
          position: relative;
        }

        .lights::before {
          content: "";
          position: absolute;
          top: 6px;
          left: 12px;
          right: 12px;
          height: 2px;
          background: rgba(255, 255, 255, 0.18);
          border-radius: 999px;
        }

        .bulb {
          position: relative;
          width: 10px;
          height: 14px;
          border-radius: 50% 50% 45% 45%;
          display: inline-block;
          animation: twinkle 1.8s ease-in-out infinite alternate;
        }

        .bulb::before {
          content: "";
          position: absolute;
          top: -4px;
          left: 2px;
          width: 6px;
          height: 4px;
          background: #1f2937;
          border-radius: 2px 2px 0 0;
        }

        .bulb:nth-child(4n+1) { background: #ef4444; box-shadow: 0 0 10px #ef4444; animation-delay: 0s; }
        .bulb:nth-child(4n+2) { background: #facc15; box-shadow: 0 0 10px #facc15; animation-delay: 0.45s; }
        .bulb:nth-child(4n+3) { background: #38bdf8; box-shadow: 0 0 10px #38bdf8; animation-delay: 0.9s; }
        .bulb:nth-child(4n+4) { background: #4ade80; box-shadow: 0 0 10px #4ade80; animation-delay: 1.35s; }

        @keyframes twinkle {
          from { opacity: 0.45; transform: scale(0.92); }
          to { opacity: 1; transform: scale(1.1); }
        }

        .content {
          position: relative;
          padding: 20px 24px 0;
        }

        .holly-corner {
          position: absolute;
          top: 8px;
          width: 44px;
          height: 44px;
          pointer-events: none;
          opacity: 0.92;
        }

        .holly-left {
          left: 8px;
        }

        .holly-right {
          right: 8px;
          transform: scaleX(-1);
        }

        .hero-header {
          text-align: center;
          margin-bottom: 14px;
        }

        .tree-emblem {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          width: 68px;
          height: 68px;
          margin: 0 auto 10px;
          background: radial-gradient(circle, #fef3c7 0%, #fde68a 100%);
          border: 2px solid #f59e0b;
          border-radius: 50%;
          box-shadow: 0 6px 16px rgba(217, 119, 6, 0.22);
        }

        .badge-row {
          display: flex;
          align-items: center;
          justify-content: center;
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
          padding: 4px 11px;
          border-radius: 999px;
        }

        .secret-pill {
          font-size: 0.78rem;
          font-weight: 700;
          color: #991b1b;
          background: #fee2e2;
          border: 1px solid #fca5a5;
          padding: 4px 11px;
          border-radius: 999px;
        }

        h2 {
          margin: 0 0 8px;
          font-size: 1.72rem;
          color: var(--pine-deep);
          line-height: 1.2;
        }

        .subtitle {
          margin: 0 auto 18px;
          max-width: 470px;
          color: var(--text-muted);
          font-size: 0.94rem;
          line-height: 1.5;
        }

        .status {
          position: relative;
          background: linear-gradient(135deg, #ecfdf5, #d1fae5);
          border: 1.5px dashed #16a34a;
          color: #14532d;
          padding: 12px 16px 12px 34px;
          border-radius: 12px;
          margin-bottom: 16px;
          font-weight: 700;
          font-size: 0.94rem;
          box-shadow: 0 3px 10px rgba(22, 101, 52, 0.08);
        }

        .status::before {
          content: "";
          position: absolute;
          left: 12px;
          top: 50%;
          transform: translateY(-50%);
          width: 11px;
          height: 11px;
          border-radius: 50%;
          background: var(--card-bg);
          border: 2px solid #16a34a;
        }

        .status.done {
          background: linear-gradient(135deg, #fef3c7, #fde68a);
          border-color: #d97706;
          color: #78350f;
        }

        .status.done::before {
          border-color: #d97706;
        }

        .festive-divider {
          display: flex;
          align-items: center;
          gap: 10px;
          margin: 6px 0 8px;
          color: #b45309;
          font-size: 0.85rem;
          user-select: none;
        }

        .festive-divider::before,
        .festive-divider::after {
          content: "";
          flex: 1;
          height: 1px;
          background: linear-gradient(90deg, transparent, #cbd5e1, transparent);
        }

        label {
          display: block;
          margin-top: 14px;
          font-weight: 700;
          font-size: 0.93rem;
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
          padding: 14px 18px;
          width: 100%;
          border: 1px solid #fca5a5;
          border-radius: 12px;
          background: linear-gradient(135deg, var(--crimson), var(--crimson-bright));
          color: #ffffff;
          font-family: inherit;
          font-size: 1.02rem;
          font-weight: 700;
          letter-spacing: 0.2px;
          cursor: pointer;
          box-shadow: 0 8px 20px rgba(185, 28, 28, 0.34);
          transition: transform 0.12s ease, background 0.15s ease, box-shadow 0.15s ease;
        }

        button:hover {
          background: linear-gradient(135deg, var(--crimson-dark), var(--crimson));
          transform: translateY(-1px);
          box-shadow: 0 10px 24px rgba(185, 28, 28, 0.42);
        }

        button:active {
          transform: translateY(0);
        }

        button:disabled {
          opacity: 0.65;
          cursor: not-allowed;
          transform: none;
        }

        .btn-secondary {
          background: linear-gradient(135deg, #15803d, #16a34a);
          border-color: #86efac;
          box-shadow: 0 6px 16px rgba(21, 128, 61, 0.28);
        }

        .btn-secondary:hover {
          background: linear-gradient(135deg, #166534, #15803d);
          box-shadow: 0 8px 20px rgba(21, 128, 61, 0.36);
        }

        .btn-ghost {
          margin-top: 10px;
          padding: 10px 14px;
          background: #f8fafc;
          border: 1.5px solid #cbd5e1;
          color: #334155;
          font-size: 0.9rem;
          box-shadow: none;
        }

        .btn-ghost:hover {
          background: #f1f5f9;
          box-shadow: none;
        }

        .btn-inline {
          display: inline-block;
          width: auto;
          margin-top: 10px;
          padding: 8px 14px;
          font-size: 0.88rem;
          border-radius: 9px;
        }

        .edit-box {
          display: none;
          margin-top: 14px;
          padding: 16px;
          background: #fffbeb;
          border: 1.5px solid #f59e0b;
          border-radius: 14px;
        }

        .edit-box.show {
          display: block;
        }

        .edit-box h3 {
          margin: 0 0 4px;
          font-size: 1.05rem;
          color: #92400e;
        }

        .lookup-link-wrap {
          margin-top: 14px;
          text-align: center;
          font-size: 0.85rem;
          color: var(--text-muted);
        }

        .lookup-link-wrap a {
          color: #15803d;
          font-weight: 700;
          text-decoration: underline;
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

        .footer-scene {
          margin-top: 20px;
          text-align: center;
          line-height: 0;
        }

        .footer-note {
          margin-top: 8px;
          padding-top: 12px;
          border-top: 1px dashed #cbd5e1;
          font-size: 0.82rem;
          color: var(--text-muted);
          text-align: center;
          line-height: 1.5;
        }
      </style>
    </head>
    <body>
      <div class="bg-festive" id="bg-festive" aria-hidden="true">
        <svg class="santa-sleigh" viewBox="0 0 260 64" fill="#fde68a">
          <!-- Reindeer -->
          <ellipse cx="215" cy="36" rx="12" ry="6" />
          <circle cx="228" cy="27" r="4.5" />
          <path d="M227 23 L224 14 M227 18 L221 16 M230 23 L234 14 M230 18 L236 16" stroke="#fde68a" stroke-width="1.8" fill="none" />
          <path d="M207 41 L203 52 M212 41 L211 52 M221 41 L224 52 M225 41 L230 51" stroke="#fde68a" stroke-width="2" />
          <circle cx="233" cy="27" r="2.2" fill="#ef4444" />
          <!-- Second Reindeer -->
          <ellipse cx="168" cy="39" rx="11" ry="5.5" />
          <circle cx="180" cy="30" r="4" />
          <path d="M179 26 L176 18 M182 26 L185 18" stroke="#fde68a" stroke-width="1.6" fill="none" />
          <path d="M161 44 L158 54 M166 44 L165 54 M174 44 L177 54 M178 44 L182 53" stroke="#fde68a" stroke-width="1.8" />
          <!-- Reins -->
          <path d="M112 38 Q145 43 168 37 Q192 41 215 35" stroke="#fde68a" stroke-width="1.2" fill="none" opacity="0.7" />
          <!-- Sleigh & Santa -->
          <path d="M42 46 Q55 56 108 54 Q120 53 124 45" stroke="#fde68a" stroke-width="2.5" fill="none" />
          <path d="M52 32 L106 32 L114 44 L48 44 Z" />
          <circle cx="78" cy="22" r="6" />
          <path d="M72 19 L78 10 L85 19 Z" fill="#ef4444" />
          <circle cx="86" cy="18" r="2.2" fill="#ffffff" />
          <rect x="56" y="23" width="11" height="9" rx="2" fill="#dc2626" />
          <rect x="64" y="21" width="9" height="11" rx="2" fill="#16a34a" />
        </svg>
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
          <span class="bulb"></span>
          <span class="bulb"></span>
        </div>

        <div class="content">
          <!-- Holly Corner Sprigs -->
          <svg class="holly-corner holly-left" viewBox="0 0 64 64" aria-hidden="true">
            <path d="M12 22 C18 10, 32 10, 34 22 C26 24, 18 28, 12 22 Z" fill="#15803d" />
            <path d="M22 34 C10 32, 10 18, 22 16 C24 24, 28 32, 22 34 Z" fill="#166534" />
            <circle cx="22" cy="22" r="4.2" fill="#dc2626" />
            <circle cx="28" cy="26" r="3.6" fill="#b91c1c" />
            <circle cx="20" cy="29" r="3.6" fill="#ef4444" />
          </svg>
          <svg class="holly-corner holly-right" viewBox="0 0 64 64" aria-hidden="true">
            <path d="M12 22 C18 10, 32 10, 34 22 C26 24, 18 28, 12 22 Z" fill="#15803d" />
            <path d="M22 34 C10 32, 10 18, 22 16 C24 24, 28 32, 22 34 Z" fill="#166534" />
            <circle cx="22" cy="22" r="4.2" fill="#dc2626" />
            <circle cx="28" cy="26" r="3.6" fill="#b91c1c" />
            <circle cx="20" cy="29" r="3.6" fill="#ef4444" />
          </svg>

          <div class="hero-header">
            <div class="tree-emblem" aria-hidden="true">
              <svg width="46" height="46" viewBox="0 0 64 64">
                <rect x="28" y="47" width="8" height="10" rx="2" fill="#7c2d12" />
                <polygon points="32,8 16,27 48,27" fill="#15803d" />
                <polygon points="32,18 13,38 51,38" fill="#166534" />
                <polygon points="32,28 10,48 54,48" fill="#14532d" />
                <circle cx="27" cy="24" r="2.6" fill="#ef4444" />
                <circle cx="38" cy="23" r="2.6" fill="#facc15" />
                <circle cx="22" cy="42" r="2.8" fill="#38bdf8" />
                <circle cx="33" cy="37" r="2.6" fill="#ef4444" />
                <circle cx="42" cy="43" r="2.8" fill="#facc15" />
                <polygon points="32,3 33.9,7.6 38.8,8 35,11.2 36.2,16 32,13.4 27.8,16 29,11.2 25.2,8 30.1,7.6" fill="#f59e0b" />
                <!-- Little Gift Boxes under tree -->
                <rect x="11" y="49" width="11" height="9" rx="1.5" fill="#dc2626" />
                <rect x="15.5" y="49" width="2" height="9" fill="#fde047" />
                <rect x="42" y="50" width="11" height="8" rx="1.5" fill="#2563eb" />
                <rect x="46.5" y="50" width="2" height="8" fill="#fde047" />
              </svg>
            </div>

            <div class="badge-row">
              <span class="ribbon">🎄 Family Christmas Draw</span>
              <span class="secret-pill">💰 ₱200 &amp; Above</span>
            </div>

            <h2>Exchange Gift Wishlist</h2>
            <p class="subtitle">
              Enter your email, pick a secret codename, and share your wishlist (worth <strong>₱200 and above</strong>). Once every family member submits, everyone gets an email with who they're gifting!
            </p>
          </div>

          <div class="status" id="status">Loading submission count...</div>

          <div class="festive-divider" aria-hidden="true">❄️ 🎁 ❄️</div>

          <!-- New Submission Form -->
          <form id="form">
            <label for="email">📧 Your Email</label>
            <span class="hint">Where you'll receive the codename and wishlist of who you're gifting.</span>
            <input type="email" id="email" required placeholder="you@example.com" />

            <label for="codename">🎅 Your Codename</label>
            <span class="hint">Pick a unique holiday codename—no real names needed.</span>
            <input type="text" id="codename" required placeholder="e.g., Jingle Fox" />

            <label for="wishlist">🎁 Your Wishlist</label>
            <textarea id="wishlist" rows="4" required placeholder="e.g., Coffee, chocolates, cozy socks, tumbler, board games..."></textarea>

            <button type="submit">🎄 Submit Codename &amp; Wishlist</button>

            <div class="lookup-link-wrap" id="lookup-link-wrap">
              Already submitted on another device?
              <a href="#" id="open-lookup-link">Edit your wishlist</a>
            </div>
          </form>

          <!-- Cross-Device Verification Box -->
          <div class="edit-box" id="lookup-panel">
            <h3>🔍 Find Your Submission</h3>
            <span class="hint">Enter both your email and secret codename to load and edit your wishlist.</span>

            <label for="lookup-email">📧 Your Email</label>
            <input type="email" id="lookup-email" placeholder="you@example.com" />

            <label for="lookup-codename">🎅 Your Secret Codename</label>
            <input type="text" id="lookup-codename" placeholder="e.g., Jingle Fox" />

            <button type="button" class="btn-secondary" id="lookup-btn">Load My Wishlist</button>
            <button type="button" class="btn-ghost" id="lookup-cancel-btn">Cancel</button>
          </div>

          <!-- Edit Wishlist Box -->
          <div class="edit-box" id="edit-panel">
            <h3>✏️ Edit Wishlist for <span id="edit-codename-label"></span></h3>
            <span class="hint">Add or update your gift ideas (₱200 &amp; above) before all family members finish submitting.</span>

            <textarea id="edit-wishlist" rows="4" placeholder="Update your wishlist items..."></textarea>

            <button type="button" class="btn-secondary" id="edit-save-btn">💾 Save Updated Wishlist</button>
            <button type="button" class="btn-ghost" id="edit-cancel-btn">Cancel</button>
          </div>

          <div class="result" id="result"></div>

          <div class="footer-scene" aria-hidden="true">
            <svg width="180" height="28" viewBox="0 0 180 28">
              <polygon points="24,4 14,22 34,22" fill="#166534" />
              <rect x="22" y="22" width="4" height="5" fill="#7c2d12" />
              <polygon points="56,7 48,22 64,22" fill="#15803d" />
              <rect x="54" y="22" width="4" height="5" fill="#7c2d12" />
              <rect x="82" y="15" width="12" height="11" rx="1.5" fill="#dc2626" />
              <rect x="87" y="15" width="2" height="11" fill="#facc15" />
              <rect x="97" y="17" width="10" height="9" rx="1.5" fill="#d97706" />
              <rect x="101" y="17" width="2" height="9" fill="#fffdf8" />
              <polygon points="128,7 120,22 136,22" fill="#15803d" />
              <rect x="126" y="22" width="4" height="5" fill="#7c2d12" />
              <polygon points="156,4 146,22 166,22" fill="#166534" />
              <rect x="154" y="22" width="4" height="5" fill="#7c2d12" />
            </svg>
          </div>

          <div class="footer-note">
            ✨ Emails are sent only after all submissions are complete • Nobody sees who anyone else is beforehand.<br />
            📬 <strong>Tip:</strong> Once all submissions are in, check your <strong>Promotions</strong> tab or <strong>Spam</strong> folder if you don't see the email in Primary!
          </div>
        </div>
      </main>

      <script>
        const STORAGE_KEY = 'blind_exchange_entry_v2';
        let isDrawCompleted = false;
        let activeEditToken = '';

        function getSavedEntry() {
          try {
            const raw = localStorage.getItem(STORAGE_KEY);
            return raw ? JSON.parse(raw) : null;
          } catch (_) {
            return null;
          }
        }

        function setSavedEntry(entry) {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(entry));
        }

        function showResult(text, ok) {
          const resultEl = document.getElementById('result');
          resultEl.textContent = text;
          resultEl.className = ok ? 'result show ok' : 'result show err';
        }

        function openEditPanel(entry) {
          activeEditToken = entry.edit_token;
          document.getElementById('edit-codename-label').textContent = entry.codename;
          document.getElementById('edit-wishlist').value = entry.wishlist || '';
          document.getElementById('lookup-panel').classList.remove('show');
          document.getElementById('edit-panel').classList.add('show');
          document.getElementById('edit-wishlist').focus();
        }

        function closePanels() {
          document.getElementById('lookup-panel').classList.remove('show');
          document.getElementById('edit-panel').classList.remove('show');
          const saved = getSavedEntry();
          document.getElementById('form').style.display = saved ? 'none' : 'block';
        }

        function applyDeviceLock() {
          const savedEntry = getSavedEntry();
          const form = document.getElementById('form');
          const lookupWrap = document.getElementById('lookup-link-wrap');
          let lockBanner = document.getElementById('device-lock-banner');

          if (lookupWrap) {
            lookupWrap.style.display = isDrawCompleted ? 'none' : 'block';
          }

          if (savedEntry && savedEntry.codename) {
            form.style.display = 'none';
            if (!lockBanner) {
              lockBanner = document.createElement('div');
              lockBanner.id = 'device-lock-banner';
              lockBanner.className = 'result show ok';
              lockBanner.style.marginTop = '0';
              form.parentNode.insertBefore(lockBanner, form);
            }

            lockBanner.innerHTML = '';
            const title = document.createElement('strong');
            title.textContent = "✅ You're already registered on this device as ";
            const nameEl = document.createElement('strong');
            nameEl.textContent = savedEntry.codename;
            lockBanner.appendChild(title);
            lockBanner.appendChild(nameEl);
            lockBanner.appendChild(document.createTextNode('.'));

            if (!isDrawCompleted && savedEntry.edit_token) {
              lockBanner.appendChild(document.createElement('br'));
              const editBtn = document.createElement('button');
              editBtn.type = 'button';
              editBtn.className = 'btn-secondary btn-inline';
              editBtn.textContent = '✏️ Edit My Wishlist';
              editBtn.addEventListener('click', () => openEditPanel(savedEntry));
              lockBanner.appendChild(editBtn);
            }

            lockBanner.appendChild(document.createElement('br'));
            const sub = document.createElement('span');
            sub.style.fontSize = '0.84rem';
            sub.style.display = 'inline-block';
            sub.style.marginTop = '8px';
            sub.textContent = 'Sharing this phone with another family member? ';

            const unlockLink = document.createElement('a');
            unlockLink.href = '#';
            unlockLink.style.color = '#065f46';
            unlockLink.style.fontWeight = '700';
            unlockLink.textContent = 'Submit another entry';
            unlockLink.addEventListener('click', (e) => {
              e.preventDefault();
              localStorage.removeItem(STORAGE_KEY);
              lockBanner.remove();
              document.getElementById('edit-panel').classList.remove('show');
              document.getElementById('lookup-panel').classList.remove('show');
              form.style.display = 'block';
            });

            sub.appendChild(unlockLink);
            lockBanner.appendChild(sub);
          } else {
            if (lockBanner) lockBanner.remove();
            if (!document.getElementById('lookup-panel').classList.contains('show') &&
                !document.getElementById('edit-panel').classList.contains('show')) {
              form.style.display = 'block';
            }
          }
        }

        async function refreshStatus() {
          const res = await fetch('/api/status');
          const data = await res.json();
          isDrawCompleted = Boolean(data.draw_completed);

          const el = document.getElementById('status');
          if (isDrawCompleted) {
            el.className = 'status done';
            el.textContent = `🎁 All ${data.total_participants} submissions are in — assignment emails have been sent! (Check Promotions or Spam if not in Primary)`;
            document.getElementById('edit-panel').classList.remove('show');
            document.getElementById('lookup-panel').classList.remove('show');
          } else {
            el.className = 'status';
            el.textContent = `🎄 Submissions received: ${data.submitted_count} / ${data.total_participants}`;
          }
          applyDeviceLock();
        }

        // Submit new entry
        document.getElementById('form').addEventListener('submit', async (e) => {
          e.preventDefault();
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

            showResult(data.message || data.detail || rawText || `Request failed (${res.status})`, res.ok);

            if (res.ok) {
              setSavedEntry({
                codename: data.codename || payload.codename.trim(),
                wishlist: data.wishlist || payload.wishlist.trim(),
                edit_token: data.edit_token || ''
              });
              e.target.reset();
              await refreshStatus();
            }
          } catch (err) {
            showResult('Network error: ' + err.message, false);
          } finally {
            submitBtn.disabled = false;
            submitBtn.textContent = '🎄 Submit Codename & Wishlist';
          }
        });

        // Cross-device lookup open/cancel
        document.getElementById('open-lookup-link').addEventListener('click', (e) => {
          e.preventDefault();
          document.getElementById('form').style.display = 'none';
          document.getElementById('edit-panel').classList.remove('show');
          document.getElementById('lookup-panel').classList.add('show');
          document.getElementById('lookup-email').focus();
        });

        document.getElementById('lookup-cancel-btn').addEventListener('click', closePanels);
        document.getElementById('edit-cancel-btn').addEventListener('click', closePanels);

        // Verify email + codename from another device
        document.getElementById('lookup-btn').addEventListener('click', async () => {
          const btn = document.getElementById('lookup-btn');
          const email = document.getElementById('lookup-email').value.trim();
          const codename = document.getElementById('lookup-codename').value.trim();

          if (!email || !codename) {
            showResult('Please enter both your email and your secret codename.', false);
            return;
          }

          btn.disabled = true;
          btn.textContent = 'Checking...';

          try {
            const res = await fetch('/api/lookup', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ email, codename })
            });

            const rawText = await res.text();
            let data = {};
            try { data = JSON.parse(rawText); } catch (_) {}

            if (!res.ok) {
              showResult(data.detail || rawText || 'Could not find your submission.', false);
              return;
            }

            const entry = {
              codename: data.codename,
              wishlist: data.wishlist,
              edit_token: data.edit_token
            };
            setSavedEntry(entry);
            applyDeviceLock();
            openEditPanel(entry);
            showResult(`Loaded wishlist for ${data.codename}! Make your changes below and save.`, true);
          } catch (err) {
            showResult('Network error: ' + err.message, false);
          } finally {
            btn.disabled = false;
            btn.textContent = 'Load My Wishlist';
          }
        });

        // Save updated wishlist
        document.getElementById('edit-save-btn').addEventListener('click', async () => {
          const btn = document.getElementById('edit-save-btn');
          const wishlist = document.getElementById('edit-wishlist').value.trim();

          if (!wishlist) {
            showResult('Wishlist cannot be empty.', false);
            return;
          }

          btn.disabled = true;
          btn.textContent = 'Saving...';

          try {
            const res = await fetch('/api/update', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ edit_token: activeEditToken, wishlist })
            });

            const rawText = await res.text();
            let data = {};
            try { data = JSON.parse(rawText); } catch (_) {}

            showResult(data.message || data.detail || rawText || 'Failed to update wishlist.', res.ok);

            if (res.ok) {
              const updated = {
                codename: data.codename,
                wishlist: data.wishlist,
                edit_token: activeEditToken
              };
              setSavedEntry(updated);
              document.getElementById('edit-panel').classList.remove('show');
              applyDeviceLock();
            }
          } catch (err) {
            showResult('Network error: ' + err.message, false);
          } finally {
            btn.disabled = false;
            btn.textContent = '💾 Save Updated Wishlist';
          }
        });

        function initFestiveBackground() {
          const container = document.getElementById('bg-festive');
          if (!container) return;

          // 1. Soft glowing Christmas bokeh orbs
          const orbs = [
            { top: '10%', left: '8%',  size: 180, color: '#facc15', dur: '9s' },
            { top: '65%', left: '6%',  size: 220, color: '#dc2626', dur: '11s' },
            { top: '22%', left: '78%', size: 200, color: '#22c55e', dur: '10s' },
            { top: '75%', left: '80%', size: 190, color: '#f59e0b', dur: '12s' }
          ];
          orbs.forEach((o) => {
            const orb = document.createElement('div');
            orb.className = 'bokeh-orb';
            orb.style.top = o.top;
            orb.style.left = o.left;
            orb.style.width = o.size + 'px';
            orb.style.height = o.size + 'px';
            orb.style.background = o.color;
            orb.style.animationDuration = o.dur;
            container.appendChild(orb);
          });

          // 2. Twinkling night stars
          for (let i = 0; i < 22; i++) {
            const star = document.createElement('span');
            star.className = 'bg-star';
            star.textContent = i % 3 === 0 ? '✦' : '•';
            star.style.left = (Math.random() * 98) + '%';
            star.style.top = (Math.random() * 92) + '%';
            star.style.fontSize = (0.55 + Math.random() * 0.65) + 'rem';
            star.style.animationDuration = (1.6 + Math.random() * 2.4) + 's';
            star.style.animationDelay = (-Math.random() * 3) + 's';
            container.appendChild(star);
          }

          // 3. Multi-depth falling snow & festive charms
          const symbols = [
            '❄', '❅', '❆', '❄', '❅', '✦', '•',
            '❄', '❅', '❆', '🎁', '⭐', '🔔', '🎄'
          ];
          for (let i = 0; i < 38; i++) {
            const item = document.createElement('span');
            item.className = 'flake';
            const sym = symbols[i % symbols.length];
            const isCharm = ['🎁', '⭐', '🔔', '🎄'].includes(sym);

            item.textContent = sym;
            item.style.left = (Math.random() * 98) + '%';
            item.style.fontSize = isCharm
              ? (0.95 + Math.random() * 0.35) + 'rem'
              : (0.65 + Math.random() * 0.75) + 'rem';
            item.style.setProperty('--max-op', isCharm ? '0.45' : (0.45 + Math.random() * 0.45).toFixed(2));
            item.style.setProperty('--sway', ((Math.random() * 44) - 22).toFixed(0) + 'px');
            item.style.animationDuration = (9 + Math.random() * 10).toFixed(1) + 's';
            item.style.animationDelay = (-Math.random() * 16).toFixed(1) + 's';
            container.appendChild(item);
          }
        }

        initFestiveBackground();
        applyDeviceLock();
        refreshStatus();
      </script>
    </body>
    </html>
    """