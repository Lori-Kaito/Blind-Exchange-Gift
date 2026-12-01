# 🎄 Blind Exchange Gift

A web application for organizing a blind family Secret Santa / Christmas exchange gift draw. Participants register with a secret codename and wishlist, edit their wishlist while waiting for everyone to join, and automatically receive a festive email with their assigned giftee once all submissions are complete.

## ✨ Features

- **Secret Codenames:** Keeps identities hidden until the gift reveal.
- **Wishlist Budget Rule:** Prompts participants to list gift ideas worth **₱200 and above**.
- **Live Submission Tracker:** Displays how many participants have submitted out of the total expected headcount.
- **Wishlist Editing (Before Draw Completes):**
  - One-tap editing from the same browser/device.
  - Cross-device editing verified using both Email and Secret Codename.
  - Automatically locks once all submissions are in and emails are sent.
- **Duplicate Guard & Shared-Device Support:** Uses browser `localStorage` to prevent accidental double-entries while allowing multiple family members to submit from one shared phone.
- **Automatic Derangement & Email Delivery:** Ensures no participant draws themselves and sends a Christmas-themed HTML email via Brevo once the final person submits.

## 🛠️ Tech Stack

- **Backend:** Python, FastAPI, Uvicorn
- **Database:** PostgreSQL (Neon) via `psycopg`
- **Email Service:** Brevo Transactional Email API (`httpx`)
- **Frontend:** HTML5, CSS3, Vanilla JavaScript
- **Hosting:** Render

## 📁 Project Structure

```text
Blind-Exchange-Gift/
├── app.py              # FastAPI backend, database logic, email sender, and UI
├── requirements.txt    # Python dependencies
├── .env.example        # Sample environment variables template
└── .gitignore          # Excludes .env and local virtual environment files
```

## ⚙️ Environment Variables

Create a `.env` file locally (based on `.env.example`) and configure these variables in Render:

| Variable | Description |
| :--- | :--- |
| `DATABASE_URL` | PostgreSQL connection string from Neon |
| `BREVO_API_KEY` | Transactional API key from Brevo |
| `SENDER_EMAIL` | Verified sender email address in Brevo |
| `TOTAL_PARTICIPANTS` | Exact number of participants required to trigger the draw |

## 🚀 Local Setup

1. **Clone the repository**
   ```bash
   git clone [https://github.com/Lori-Kaito/Blind-Exchange-Gift.git](https://github.com/Lori-Kaito/Blind-Exchange-Gift.git)
   cd Blind-Exchange-Gift
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # macOS/Linux:
   source .venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   Copy `.env.example` to `.env` and fill in your credentials, then start the server:
   ```bash
   uvicorn app:app --reload
   ```
   Open `http://127.0.0.1:8000` in your browser.

## 🌐 Deployment (Render)

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`