import hashlib
import json
import os
import random
import re
import smtplib
import time
import uuid
from email.message import EmailMessage

import requests
from playwright.sync_api import sync_playwright

# --- TELEGRAM SETTINGS ---
TG_BOT_TOKEN = "*PUTYOURBOTTOKENHERE*"
TG_CHAT_ID = "*PUTYOURBOTIDHERE*"  # Your numeric Telegram ID from @userinfobot

# --- EMAIL & RESUME SETTINGS ---
MY_EMAIL = "*PUTYOUREMAILHERE*"
APP_PASSWORD = "*PUTYOURAPPPASSWORDHERE*"  # 16-character Google App Password
CV_FILENAME = "*PUTYOURCVPATHHERE*"  # Filename or full path to your PDF resume

EMAIL_SUBJECT = "*PUTYOUREMAILSUBJECT*"
EMAIL_BODY = "*PUTYOUREMAILBODY*"

# --- POSTS TO MONITOR ---
# Format: "Readable Post Name": "Facebook Post URL"
POSTS = {
    "Group 1": "*PUTYOURFBPOSTURL1HERE*",
    "Group 2": "*PUTYOURFBPOSTURL2HERE*",
    "Group 3": "*PUTYOURFBPOSTURL3HERE*",
}

FB_CHECK_INTERVAL = 180  # Check Facebook every 3 minutes
STATE_FILE = "bot_state.json"
# ------------------------------------

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

NOISE_LINES = {
    "top fan", "author", "admin", "moderator", "like", "reply", "share",
    "אהבתי", "השב", "שתף", "עוקב מוביל", "מחבר/ת", "מנהל/ת"
}

IGNORED_AUTHORS = {
    "anonymous participant", "משתתף אנונימי", "משתתפת אנונימית", "משתתף/ת אנונימי/ת"
}


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            processed_emails = set(data.get("processed_emails", []))
            processed_comments = set(data.get("processed_comments", []))
            raw_pending = data.get("pending", {})
            if isinstance(raw_pending, list):
                pending = {
                    hashlib.md5(x["email"].encode()).hexdigest()[:10]: x
                    for x in raw_pending
                }
            else:
                pending = raw_pending
            return processed_emails, pending, processed_comments
    return set(), {}, set()


def save_state(processed_emails, pending, processed_comments):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {
                "processed_emails": list(processed_emails),
                "pending": pending,
                "processed_comments": list(processed_comments),
            },
            f,
            ensure_ascii=False,
            indent=2,
        )


def tg_send(text, item_id=None, disable_preview=True):
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TG_CHAT_ID,
        "text": text,
        "disable_web_page_preview": disable_preview,
    }
    if item_id:
        payload["reply_markup"] = {
            "inline_keyboard": [[
                {"text": "✅ Send", "callback_data": f"send:{item_id}"},
                {"text": "❌ Reject", "callback_data": f"reject:{item_id}"},
            ]]
        }
    resp = requests.post(url, json=payload, timeout=10)
    if resp.ok:
        return resp.json().get("result", {}).get("message_id")
    return None


def tg_edit_message(message_id, new_text):
    if not message_id:
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/editMessageText"
    requests.post(
        url,
        json={
            "chat_id": TG_CHAT_ID,
            "message_id": message_id,
            "text": new_text,
            "reply_markup": {"inline_keyboard": []},
        },
        timeout=10,
    )


def tg_answer_callback(callback_id, text=""):
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/answerCallbackQuery"
    requests.post(
        url,
        json={"callback_query_id": callback_id, "text": text},
        timeout=10,
    )


def tg_get_updates(offset):
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/getUpdates"
    try:
        resp = requests.get(url, params={"offset": offset, "timeout": 2}, timeout=10)
        if resp.ok:
            return resp.json().get("result", [])
    except Exception:
        pass
    return []


def send_cv_email(to_email):
    msg = EmailMessage()
    msg["Subject"] = EMAIL_SUBJECT
    msg["From"] = MY_EMAIL
    msg["To"] = to_email
    msg.set_content(EMAIL_BODY)

    with open(CV_FILENAME, "rb") as f:
        pdf_data = f.read()

    msg.add_attachment(
        pdf_data,
        maintype="application",
        subtype="pdf",
        filename=os.path.basename(CV_FILENAME),
    )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(MY_EMAIL, APP_PASSWORD)
        smtp.send_message(msg)


def parse_comment_block(raw_text):
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    clean_lines = [l for l in lines if l.lower() not in NOISE_LINES]
    if not clean_lines:
        return "Unknown author", raw_text.strip()

    author = clean_lines[0]
    body_lines = clean_lines[1:]
    if body_lines and len(body_lines[-1]) <= 6:
        body_lines = body_lines[:-1]

    comment_text = "\n".join(body_lines) if body_lines else ""
    return author, comment_text


def extract_comment_url(article, fallback_url):
    try:
        link_el = article.locator("a[href*='comment_id=']").first
        if link_el.count() > 0:
            href = link_el.get_attribute("href")
            if href:
                if href.startswith("/"):
                    href = "https://www.facebook.com" + href
                return href.split("&__cft__")[0].split("?__cft__")[0]
    except Exception:
        pass
    return fallback_url


def is_valid_comment(article, author, comment_text):
    if not comment_text or len(comment_text.strip()) < 2:
        return False

    author_low = author.lower()
    if any(ign in author_low for ign in IGNORED_AUTHORS):
        return False

    try:
        aria_label = (article.get_attribute("aria-label") or "").lower()
        has_comment_link = article.locator("a[href*='comment_id=']").count() > 0
        is_comment_aria = any(
            word in aria_label for word in ("comment", "reply", "תגובה", "תשובה")
        )
        # Skip if the element does not look like a comment (e.g., the main post itself)
        if not is_comment_aria and not has_comment_link:
            return False
    except Exception:
        pass

    return True


def check_facebook_posts(page, processed_emails, pending, processed_comments):
    pending_emails = {item["email"] for item in pending.values()}

    post_items = list(POSTS.items())
    random.shuffle(post_items)

    for idx, (post_name, post_url) in enumerate(post_items):
        try:
            page.goto(post_url, wait_until="domcontentloaded")
            time.sleep(random.uniform(4.5, 8.0))

            try:
                page.mouse.wheel(0, random.randint(300, 700))
                time.sleep(random.uniform(1.0, 2.5))
            except Exception:
                pass

            for btn_text in ["View more comments", "הצג תגובות נוספות", "עוד תגובות"]:
                for btn in page.get_by_text(btn_text, exact=False).all()[:3]:
                    try:
                        btn.click(timeout=1000)
                        time.sleep(random.uniform(0.8, 1.8))
                    except Exception:
                        pass

            articles = page.locator("div[role='article']").all()
            for article in articles:
                try:
                    text = article.inner_text(timeout=1000)
                except Exception:
                    continue

                emails = set(m.lower() for m in EMAIL_REGEX.findall(text))

                # 1. Branch for comments WITH an email address (send card with inline buttons)
                if emails:
                    for email_addr in emails:
                        if (
                            email_addr == MY_EMAIL.lower()
                            or email_addr in processed_emails
                            or email_addr in pending_emails
                        ):
                            continue

                        author, comment_text = parse_comment_block(text)
                        if not comment_text:
                            comment_text = text.strip()

                        item_id = hashlib.md5(email_addr.encode()).hexdigest()[:10]
                        tg_text = (
                            f"{author} commented on post \"{post_name}\":\n"
                            f"\"{comment_text}\"\n\n"
                            f"Email: {email_addr}"
                        )
                        msg_id = tg_send(tg_text, item_id=item_id)
                        pending[item_id] = {
                            "email": email_addr,
                            "author": author,
                            "post_name": post_name,
                            "tg_msg_id": msg_id,
                            "is_test": False,
                        }
                        pending_emails.add(email_addr)
                        save_state(processed_emails, pending, processed_comments)
                        print(f"[TG] Notification with buttons sent: {email_addr}")
                    continue

                # 2. Branch for comments WITHOUT an email address (text + direct link)
                author, comment_text = parse_comment_block(text)
                if not is_valid_comment(article, author, comment_text):
                    continue

                comment_url = extract_comment_url(article, post_url)
                uid_source = (
                    comment_url
                    if "comment_id=" in comment_url
                    else f"{post_name}:{author}:{comment_text[:80]}"
                )
                comment_uid = hashlib.md5(uid_source.encode("utf-8")).hexdigest()

                if comment_uid in processed_comments:
                    continue

                tg_text = (
                    f"💬 Comment without email on post \"{post_name}\"\n"
                    f"Author: {author}\n"
                    f"Text:\n\"{comment_text}\"\n\n"
                    f"🔗 Link: {comment_url}"
                )
                if tg_send(tg_text):
                    processed_comments.add(comment_uid)
                    save_state(processed_emails, pending, processed_comments)
                    print(f"[TG] Comment without email from {author} sent to Telegram")

            if idx < len(post_items) - 1:
                time.sleep(random.uniform(6.0, 14.0))

        except Exception as e:
            print(f"[!] Error checking post '{post_name}': {e}")


def main():
    processed_emails, pending, processed_comments = load_state()
    tg_offset = 0
    next_fb_check = 0

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()
        first_url = next(iter(POSTS.values()))
        page.goto(first_url)

        tg_send("🤖 Bot started: tracking both emails (with action buttons) and regular comments with direct links.")

        while True:
            updates = tg_get_updates(tg_offset)
            for upd in updates:
                tg_offset = upd["update_id"] + 1

                # Handle /test command
                msg = upd.get("message")
                if msg and str(msg.get("chat", {}).get("id")) == str(TG_CHAT_ID):
                    text_cmd = msg.get("text", "").strip().lower()
                    if text_cmd in {"/test", "test"}:
                        test_id = f"test_{uuid.uuid4().hex[:8]}"
                        tg_text = (
                            f"🧪 TEST MODE\n"
                            f"Test Recruiter commented on post \"Test Post\":\n"
                            f"\"Hi! Please send your CV to {MY_EMAIL}\"\n\n"
                            f"Email: {MY_EMAIL}"
                        )
                        msg_id = tg_send(tg_text, item_id=test_id)
                        pending[test_id] = {
                            "email": MY_EMAIL,
                            "author": "Test Recruiter",
                            "post_name": "Test Post",
                            "tg_msg_id": msg_id,
                            "is_test": True,
                        }
                        save_state(processed_emails, pending, processed_comments)
                        print("[TEST] Test card created in Telegram")
                    continue

                # Handle inline button callbacks
                cb = upd.get("callback_query")
                if not cb or str(cb.get("from", {}).get("id")) != str(TG_CHAT_ID):
                    continue

                cb_id = cb["id"]
                data = cb.get("data", "")
                if ":" not in data:
                    tg_answer_callback(cb_id)
                    continue

                action, item_id = data.split(":", 1)
                cb_msg = cb.get("message", {})
                msg_id = cb_msg.get("message_id")
                orig_text = cb_msg.get("text", "")

                item = pending.pop(item_id, None)
                if not item:
                    tg_answer_callback(cb_id, "Already processed")
                    continue

                email_addr = item["email"]
                is_test = item.get("is_test", False)

                if action == "send":
                    try:
                        send_cv_email(email_addr)
                        if not is_test:
                            processed_emails.add(email_addr)
                        tg_answer_callback(cb_id, "✅ CV sent!")
                        tg_edit_message(msg_id, f"{orig_text}\n\n✅ CV sent")
                    except Exception as e:
                        pending[item_id] = item
                        tg_answer_callback(cb_id, "⚠️ Failed to send")
                        tg_send(f"⚠️ Failed to send CV to {email_addr}: {e}")
                elif action == "reject":
                    if not is_test:
                        processed_emails.add(email_addr)
                    tg_answer_callback(cb_id, "❌ Rejected")
                    tg_edit_message(msg_id, f"{orig_text}\n\n❌ Rejected")

                save_state(processed_emails, pending, processed_comments)

            if time.time() >= next_fb_check:
                print("[FB] Checking for new comments...")
                check_facebook_posts(page, processed_emails, pending, processed_comments)
                delay = random.randint(300, 600)
                next_fb_check = time.time() + delay
                mins, secs = divmod(delay, 60)
                print(f"[FB] Done. Next check in {mins} min. {secs} sec.")

            time.sleep(2)


if __name__ == "__main__":
    main()