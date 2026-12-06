import os
import urllib.request
import urllib.parse
import json


def send_telegram_message(message):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": message
    }).encode("utf-8")

    request = urllib.request.Request(url, data=data)

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError("Telegram message sending failed.")

    print("Telegram message sent successfully.")


if __name__ == "__main__":
    send_telegram_message(
        "السلام عليكم! 👋\n"
        "تم تشغيل Concours Mowajihi Bot بنجاح.\n"
        "هذا أول اختبار للاتصال مع Telegram."
    )
