"""إشعارات الأدمن على تليجرام (اختياري): لو TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID موجودين في .env. أي فشل بيتجاهل."""
import json
import threading
import urllib.request

from .config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID


def _send(text):
    try:
        req = urllib.request.Request(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                                     json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": text[:3900]}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=8).read()
    except Exception as e:  # noqa: BLE001
        print("[telegram] فشل الإرسال:", type(e).__name__)


def notify_admins(text):
    """يبعت رسالة في الخلفية (الحجز ما يستناهاش)."""
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        threading.Thread(target=_send, args=(text,), daemon=True).start()
