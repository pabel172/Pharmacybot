# 💊 Telegram Pharmacy Ordering Bot

A GitHub-ready Python Telegram bot for a pharmacy catalog and ordering workflow.

## Features

### Users
- Search medicine by name, generic, strength, dosage or company
- View price per unit
- Increase/decrease quantity
- Add multiple medicines to a cart
- Automatic quantity × unit-price calculation
- Checkout with name, phone and delivery address
- Order is sent directly to configured admins
- View recent orders
- Receive order-status notifications

### Admins
- Admin-only panel
- Upload a CSV medicine catalog directly through Telegram
- CSV validation before replacing the catalog
- View recent orders
- Confirm / process / deliver / cancel orders
- Statistics
- Broadcast messages

## 1. Create the bot

Open Telegram and talk to **@BotFather**.

Create a bot and copy its token.

## 2. Get your Telegram user ID

Use a Telegram ID bot or another trusted method to find your numeric user ID.

Put that ID into `ADMIN_IDS`.

Multiple admins are supported:

```env
ADMIN_IDS=123456789,987654321
```

## 3. Install

Python 3.10+ is recommended.

```bash
git clone https://github.com/YOUR_USERNAME/pharmacy-telegram-bot.git
cd pharmacy-telegram-bot

python -m venv .venv
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows:

```powershell
.venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## 4. Configure

Copy `.env.example` to `.env`.

Example:

```env
BOT_TOKEN=123456789:YOUR_TOKEN
ADMIN_IDS=123456789
CURRENCY=৳
DB_PATH=data/pharmacy.db
```

The current code reads environment variables directly. For local development, load them using your hosting platform's environment-variable settings, or export them in your shell.

Linux/macOS:

```bash
export BOT_TOKEN="YOUR_TOKEN"
export ADMIN_IDS="123456789"
export CURRENCY="৳"
python bot.py
```

For Windows PowerShell:

```powershell
$env:BOT_TOKEN="YOUR_TOKEN"
$env:ADMIN_IDS="123456789"
$env:CURRENCY="৳"
python bot.py
```

Do **not** commit your real bot token to GitHub.

## 5. CSV format

The required columns are:

```csv
name,generic,strength,dosage,company,price,unit
```

Example:

```csv
name,generic,strength,dosage,company,price,unit
Napa,Paracetamol,500 mg,Tablet,Beximco,1.50,tablet
Seclo,Omeprazole,20 mg,Capsule,SQUARE,5.00,capsule
```

### Updating medicines

Admin sends:

```text
/uploadcsv
```

Then sends the CSV document.

The bot validates:
- Required columns
- Medicine name
- Numeric/non-negative price
- UTF-8 encoding
- Maximum row count

The existing catalog is replaced only after successful validation.

## 6. User workflow

```text
/start
   ↓
/search Napa
   ↓
Select medicine
   ↓
Choose quantity
   ↓
Add to cart
   ↓
Checkout
   ↓
Name → Phone → Address
   ↓
Order created
   ↓
Admin receives order
```

## 7. Admin commands

```text
/admin
/uploadcsv
/orders
/stats
/broadcast
```

Order status buttons:
- Confirmed
- Processing
- Delivered
- Cancelled

The customer is notified when an admin changes the status.

## 8. Temporary GitHub Actions run

The repository includes a manually triggered workflow at **Actions → Run Telegram bot (temporary) → Run workflow**. Before starting it, add these repository secrets under **Settings → Secrets and variables → Actions → New repository secret**:

- `BOT_TOKEN`: the token from BotFather
- `ADMIN_IDS`: one or more numeric Telegram user IDs, comma-separated

You can optionally add a repository variable named `CURRENCY`; it defaults to `৳`.

The workflow runs the bot using Telegram long polling for up to six hours. Starting another run cancels the previous one, and you can stop it from the Actions page. This is intended for temporary testing, not reliable production hosting: the runner shuts down after the run, and the SQLite database and any catalog changes made during the run are discarded. GitHub Actions usage limits and billing apply.

For continuous production use, deploy from this GitHub repository to a host that supports persistent, long-running Python processes and durable storage. GitHub Pages cannot run the bot.

## 9. Security

- Keep `BOT_TOKEN` secret.
- Keep `.env` out of Git.
- Only numeric IDs listed in `ADMIN_IDS` can access admin functions.
- Validate every uploaded CSV.
- Do not expose the SQLite database publicly.
- Back up `data/pharmacy.db`.
- Restrict server filesystem permissions where appropriate.

## 10. Pharmacy/legal note

This project is an ordering/catalog interface. It does not diagnose conditions, prescribe medicines, or replace pharmacist review.

Before operating commercially, verify applicable pharmacy, medicine-sale, prescription, delivery, payment, privacy and consumer-protection requirements in your jurisdiction.

## License

MIT — see `LICENSE`.
