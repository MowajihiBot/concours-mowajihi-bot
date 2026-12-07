import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup


SOURCES_FILE = "sources.json"
STATE_FILE = "state.json"

# الاختبار الأول: عرض التقرير في Logs فقط.
# من بعد الاختبار نبدلوها إلى False باش يرسل لتلغرام.
DRY_RUN = True

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MowajihiBot/1.0)"
}

KEYWORDS = [
    "concours", "inscription", "admission", "candidature",
    "préinscription", "preinscription", "bourse", "bourses",
    "bac libre", "libre", "résultat", "resultat",
    "éducation", "enseignement", "scolaire",
    "مباراة", "التسجيل", "منحة", "المنح", "باك حر",
    "السادس", "التاسعة", "نتائج", "ولوج", "التعليم",
    "المدرسة", "المدارس", "الجامعة", "الجامعات"
]

GENERIC_TITLES = {
    "inscription", "actualités", "annonces", "concours",
    "calendrier des concours", "bourses", "annonces bourses",
    "lire l'article", "en savoir plus", "voir plus",
    "المزيد", "اقرأ المزيد"
}

MAX_ARTICLES_PER_SOURCE = 25
TELEGRAM_MAX_LENGTH = 3900


def clean_text(text):
    return re.sub(r"\s+", " ", text or "").strip()


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def normalize_url(url, base_url):
    url = urljoin(base_url, url.strip())
    url, _ = urldefrag(url)
    return url.rstrip("/")


def looks_like_article(title, url, page_url):
    title_lower = title.lower()
    url_lower = url.lower()

    if len(title) < 18:
        return False

    if title_lower in GENERIC_TITLES:
        return False

    if url.rstrip("/") == page_url.rstrip("/"):
        return False

    if any(part in url_lower for part in [
        "#", "javascript:", "mailto:", "facebook.com",
        "instagram.com", "youtube.com", "utm_source"
    ]):
        return False

    return any(keyword in title_lower for keyword in KEYWORDS)


def find_date(container):
    if not container:
        return ""

    time_tag = container.find("time")
    if time_tag:
        date_value = time_tag.get("datetime") or time_tag.get_text(" ", strip=True)
        if date_value:
            return clean_text(date_value)

    for tag in container.find_all(["span", "div", "p"], limit=8):
        text = clean_text(tag.get_text(" ", strip=True))
        if re.search(r"\b(20\d{2}|19\d{2})\b", text):
            if len(text) <= 60:
                return text

    return ""


def find_description(container, title):
    if not container:
        return ""

    for tag in container.find_all(["p", "div"], limit=10):
        text = clean_text(tag.get_text(" ", strip=True))
        if len(text) >= 50 and text != title:
            return text[:450]

    return ""


def scan_page(page_url, source_name):
    print(f"\n--- كنفتش: {source_name} ---")
    print(f"الموقع: {page_url}")

    try:
        response = requests.get(
            page_url,
            timeout=30,
            headers=HEADERS
        )
        response.raise_for_status()
    except requests.RequestException as error:
        print(f"تعذر فتح الموقع: {error}")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    found = {}

    for link in soup.find_all("a", href=True):
        title = clean_text(link.get_text(" ", strip=True))
        url = normalize_url(link["href"], page_url)

        if not looks_like_article(title, url, page_url):
            continue

        # نحاول نلقى بطاقة المقال المحيطة بالرابط
        container = link.find_parent(["article", "li"])
        if not container:
            container = link.parent

        date_text = find_date(container)
        description = find_description(container, title)

        if url not in found:
            found[url] = {
                "source": source_name,
                "title": title,
                "url": url,
                "date": date_text,
                "description": description
            }

    articles = list(found.values())[:MAX_ARTICLES_PER_SOURCE]
    print(f"عدد المقالات المحتملة: {len(articles)}")

    for article in articles:
        print(f"- {article['title']}")
        print(f"  التاريخ: {article['date'] or 'غير متوفر'}")
        print(f"  الرابط: {article['url']}")

    return articles


def classify_article(article):
    text = (article["title"] + " " + article["description"]).lower()

    if any(word in text for word in ["bourse", "bourses", "منحة", "المنح"]):
        return "🎓 المنح"

    if any(word in text for word in [
        "bac libre", "باك حر", "sixième", "السادس", "التاسعة"
    ]):
        return "📚 التعليم المدرسي"

    if any(word in text for word in [
        "résultat", "resultat", "نتائج", "liste d'attente", "لائحة الانتظار"
    ]):
        return "📢 النتائج واللوائح"

    if any(word in text for word in [
        "inscription", "candidature", "préinscription", "التسجيل",
        "فتح باب", "candidatures ouvertes", "ouvre"
    ]):
        return "🟢 التسجيلات والمباريات"

    return "📰 أخبار تعليمية أخرى"


def build_report(articles):
    today = datetime.now().strftime("%d-%m-%Y")
    sections = {}

    for article in articles:
        category = classify_article(article)
        sections.setdefault(category, []).append(article)

    lines = [
        f"📚 موجز أخبار التعليم – MOWAJIHI",
        f"📅 {today}",
        f"عدد الأخبار الجديدة: {len(articles)}",
        ""
    ]

    order = [
        "🟢 التسجيلات والمباريات",
        "⏰ آخر أجل قريب",
        "🎓 المنح",
        "📚 التعليم المدرسي",
        "📢 النتائج واللوائح",
        "📰 أخبار تعليمية أخرى"
    ]

    for category in order:
        if category not in sections:
            continue

        lines.extend(["━━━━━━━━━━━━━━", category, ""])

        for article in sections[category]:
            lines.append(f"• {article['title']}")

            if article["date"]:
                lines.append(f"  📅 {article['date']}")

            if article["description"]:
                lines.append(f"  {article['description']}")

            lines.append(f"  🔗 {article['url']}")
            lines.append(f"  المصدر: {article['source']}")
            lines.append("")

    lines.extend([
        "━━━━━━━━━━━━━━",
        "ملاحظة: التقرير مبني على المقالات التي أمكن استخراجها من المصادر،",
        "وقد لا يتضمن كل أخبار التعليم المنشورة على الإنترنت."
    ])

    return "\n".join(lines)


def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        print("ناقص TELEGRAM_BOT_TOKEN أو TELEGRAM_CHAT_ID في GitHub Secrets.")
        return False

    api_url = f"https://api.telegram.org/bot{token}/sendMessage"

    chunks = [
        text[i:i + TELEGRAM_MAX_LENGTH]
        for i in range(0, len(text), TELEGRAM_MAX_LENGTH)
    ]

    for chunk in chunks:
        try:
            response = requests.post(
                api_url,
                json={
                    "chat_id": chat_id,
                    "text": chunk,
                    "disable_web_page_preview": True
                },
                timeout=30
            )
            response.raise_for_status()

            result = response.json()
            if not result.get("ok"):
                print(f"Telegram رجع خطأ: {result}")
                return False

        except requests.RequestException as error:
            print(f"فشل الإرسال لتلغرام: {error}")
            return False

    return True


def main():
    data = read_json(SOURCES_FILE, {"sources": []})
    state = read_json(STATE_FILE, {"sent_urls": []})
    sent_urls = set(state.get("sent_urls", []))

    all_articles = []

    for source in data.get("sources", []):
        if not source.get("enabled", True):
            continue

        source_name = source.get("name", source.get("id", "موقع"))

        for page_url in source.get("urls", []):
            all_articles.extend(scan_page(page_url, source_name))

    # إزالة التكرار بين المواقع
    unique_articles = {}
    for article in all_articles:
        unique_articles[article["url"]] = article

    # الاقتصار على المقالات التي لم تُرسل سابقاً
    new_articles = [
        article for url, article in unique_articles.items()
        if url not in sent_urls
    ]

    print("\n===== التقرير =====")
    print(f"مجموع المقالات: {len(unique_articles)}")
    print(f"المقالات غير المرسلة سابقاً: {len(new_articles)}")

    if not new_articles:
        print("ما كاين حتى مقال جديد حسب الروابط المسجلة.")
        return

    report = build_report(new_articles)
    print("\n" + report)

    if DRY_RUN:
        print("\nاختبار فقط: DRY_RUN=True، ما تصيفطات حتى رسالة لتلغرام.")
        return

    success = send_telegram(report)

    if success:
        sent_urls.update(article["url"] for article in new_articles)
        state["sent_urls"] = sorted(sent_urls)
        state["last_successful_run"] = datetime.now(timezone.utc).isoformat()
        save_json(STATE_FILE, state)
        print("تم إرسال التقرير وحفظ الروابط المرسلة.")
    else:
        print("ما تحفظوش الروابط حيث الإرسال ما نجحش.")


if __name__ == "__main__":
    main()
