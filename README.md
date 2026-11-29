# fb-job-comment-cv-bot
Automated Facebook job post comment monitor with Telegram approval buttons and Gmail SMTP CV delivery
# Facebook Job Post Monitor & CV Dispatcher Bot

A lightweight single-file Python automation tool that monitors comments under job-seeking posts in Facebook groups, forwards new leads to **Telegram**, and sends your **PDF resume via Gmail SMTP** in one click.

## How It Works

1. **Monitors Facebook Posts:** Connects to your active Google Chrome session via Chrome DevTools Protocol (CDP) and periodically checks target posts for new comments.
2. **Filters & Routes Comments:**
   * **Comments with an email address:** Extracts the recruiter's email and sends a notification card to your Telegram with **`✅ Send`** and **`❌ Reject`** inline buttons.
   * **Comments without an email address:** Filters out UI noise and forwards the comment text along with a direct link to the comment so you never miss advice or follow-up questions.
3. **One-Click CV Dispatch:** Clicking **`✅ Send`** in Telegram automatically emails your PDF resume via Gmail SMTP and marks the address as processed in `bot_state.json` to prevent duplicates.

## Key Features

* **Anti-Bot Bypass via CDP (`port 9222`):** Attaches to a real Chrome window with your logged-in Facebook profile instead of launching a detectable headless browser.
* **Human-Like Behavior:** Shuffles post order, uses randomized delays between page loads (`4.5–8s`), posts (`6–14s`), and check cycles (`5–10 min`), scrolls pages, and expands hidden comment threads (English & Hebrew).
* **Safe `/test` Command:** Send `/test` to the bot in Telegram to generate a mock recruiter card and test PDF delivery to your own inbox without polluting your `bot_state.json` history.
* **Zero External Config Files:** Everything is configured directly at the top of `fb_tg_cv_bot.py`.

---

## Quick Start & Usage Guide

### 1. Prerequisites
* **Python 3.10+**
* **Google Chrome** installed on your machine
* A **Telegram Bot Token** (from `@BotFather`) and your **Telegram Chat ID** (from `@userinfobot`)
* A **Gmail App Password** (16-character password generated in *Google Account → Security → 2-Step Verification → App passwords*)

### 2. Install Dependencies
```bash
pip install requests playwright
playwright install chromium
```

### 3. Configure the Script
Open `fb_tg_cv_bot.py` and replace all `*PUTYOUR...HERE*` placeholders in the settings block at the top of the file:

* `TG_BOT_TOKEN` — your Telegram bot token
* `TG_CHAT_ID` — your numeric Telegram user ID
* `MY_EMAIL` — your Gmail address
* `APP_PASSWORD` — your 16-character Google App Password
* `CV_FILENAME` — filename (e.g., `My_CV.pdf` in the same folder) or full path to your PDF resume
* `EMAIL_SUBJECT` & `EMAIL_BODY` — subject line and cover letter text
* `POSTS` — dictionary of readable post names and their Facebook URLs

### 4. Launch Chrome with Remote Debugging
Close all running Chrome instances (or use a separate `--user-data-dir` profile folder) and start Chrome with debugging port `9222` enabled:

**Windows (CMD / Win+R):**
```cmd
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\chrome_debug_profile"
```

**macOS:**
```bash
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222 --user-data-dir="$HOME/chrome_debug_profile"
```

In the opened Chrome window, log in to your **Facebook** account once (the session will stay saved in that profile folder).

### 5. Run the Bot
```bash
python fb_tg_cv_bot.py
```

* Once started, you will receive a confirmation message in Telegram.
* Send `/test` in Telegram and click **`✅ Send`** to verify that your PDF resume attaches and arrives at `MY_EMAIL` properly.
* Leave the terminal and Chrome window running in the background.
