import os
import re
import json
import time
import requests

from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from google import genai
from google.genai import types


# =========================================================
# CONFIGURATION
# =========================================================

MODEL = "gemini-3.5-flash-lite"

DRY_RUN = True

MAX_ARTICLES_PER_SOURCE = 4
MAX_ARTICLE_TEXT = 1500
MAX_OUTPUT_TOKENS = 2500
TELEGRAM_MAX_LENGTH = 3900

REQUEST_TIMEOUT = 25

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

SOURCES_FILE = "sources.json"
STATE_FILE = "state.json"


# =========================================================
# KEYWORDS
# =========================================================

KEYWORDS = [
    "concours",
    "inscription",
    "inscriptions",
    "candidature",
    "candidatures",
    "admission",
    "admissions",
    "resultat",
    "résultat",
    "resultats",
    "résultats",
    "bourse",
    "bourses",
    "scholarship",
    "orientation",
    "bac libre",
    "baclibre",
    "recrutement",
    "préinscription",
    "preinscription",
    "inscription en ligne",
    "école",
    "université",
    "institut",
    "formation",
    "examen",
    "examens",
    "liste principale",
    "liste d'attente",
    "liste d’attente",
    "candidats",
    "candidat",
    "مباراة",
    "مباريات",
    "التسجيل",
    "الترشيح",
    "النتائج",
    "المنحة",
    "المنح",
    "التوجيه",
    "المدارس",
    "الجامعات",
    "المعاهد",
    "ولوج",
    "مؤسسات",
    "باك حر",
    "الانتقاء",
    "اللوائح",
    "القبول",
    "التكوين"
]


# =========================================================
# GEMINI SYSTEM PROMPT
# =========================================================

SYSTEM_PROMPT = """
أنت مساعد متخصص في متابعة أخبار التعليم والتوجيه الدراسي في المغرب.

مهمتك تحليل المقالات المستخرجة من مواقع التوجيه المغربية
وتحديد الأخبار المهمة التي تهم التلاميذ والطلبة.

اهتم خصوصاً بالمواضيع التالية:

- مباريات ولوج المدارس والمعاهد.
- التسجيلات والترشيحات.
- نتائج المباريات والانتقاء.
- المنح الجامعية.
- الجامعات والمدارس العمومية.
- المؤسسات شبه العمومية والخاصة.
- OFPPT.
- ENSA و ENSAM و ENS و ENSAM.
- ARM و ISPITS.
- Facultés و Universités.
- UM6P.
- مباريات التوظيف المرتبطة بالتكوين والتعليم.
- البكالوريا الحرة.
- مواعيد الامتحانات والنتائج.
- التوجيه وإعادة التوجيه.

قواعد مهمة جداً:

1. لا تخترع أي معلومة غير موجودة في المقال.
2. لا تعتبر المقال جديداً لمجرد أن الموقع أعاد نشره.
3. انتبه إلى تاريخ نشر المقال إن كان متوفراً.
4. لا تعرض الأخبار القديمة باعتبارها أخباراً جديدة.
5. احذف المقالات غير المرتبطة بالتعليم والتوجيه في المغرب.
6. احذف المقالات المكررة التي تتحدث عن نفس الخبر.
7. إذا كان تاريخ الخبر غير واضح فلا تخترع تاريخاً.
8. لا تستنتج أن التسجيل مفتوح أو مغلق دون دليل.
9. اكتب باللغة العربية الواضحة والمختصرة.
10. احتفظ بأسماء المؤسسات بالفرنسية عند الحاجة.

أخرج النتيجة بصيغة JSON فقط، دون Markdown ودون أي كلام خارج JSON.

الصيغة المطلوبة:

{
  "articles": [
    {
      "title": "عنوان الخبر",
      "source": "اسم الموقع",
      "date": "تاريخ النشر أو غير محدد",
      "category": "تصنيف الخبر",
      "summary": "ملخص واضح ومفيد",
      "importance": "عالية أو متوسطة أو منخفضة",
      "status": "مفتوح أو مغلق أو غير محدد",
      "url": "رابط المقال"
    }
  ]
}

إذا لم تجد أخباراً مهمة، أرجع:

{
  "articles": []
}
"""


# =========================================================
# LOAD CONFIGURATION
# =========================================================

def load_sources():

    if not os.path.exists(SOURCES_FILE):
        raise FileNotFoundError(
            f"ملف {SOURCES_FILE} غير موجود"
        )

    with open(SOURCES_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

    return [
        source for source in data.get("sources", [])
        if source.get("enabled", True)
    ]


def load_state():

    if not os.path.exists(STATE_FILE):
        return {"processed_urls": []}

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if "processed_urls" not in data:
            data["processed_urls"] = []

        return data

    except Exception:
        return {"processed_urls": []}


def save_state(state):

    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(
            state,
            file,
            ensure_ascii=False,
            indent=2
        )


# =========================================================
# TEXT HELPERS
# =========================================================

def clean_text(text):

    if not text:
        return ""

    text = re.sub(r"\s+", " ", text)

    return text.strip()


def contains_keyword(text):

    text = text.lower()

    return any(
        keyword.lower() in text
        for keyword in KEYWORDS
    )


def normalize_url(url):

    parsed = urlparse(url)

    return parsed._replace(
        fragment="",
        query=""
    ).geturl().rstrip("/")


# =========================================================
# HTTP REQUEST
# =========================================================

def get_page(url):

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        # معالجة ترميز النصوص العربية
        response.encoding = response.apparent_encoding or "utf-8"

        return response.text

    except requests.RequestException as error:

        print(f"خطأ أثناء تحميل الصفحة: {error}")

        return None


# =========================================================
# DISCOVER ARTICLES
# =========================================================

def discover_articles(source):

    discovered = []

    for page_url in source.get("urls", []):

        print(f"كنفتش في الصفحة: {page_url}")

        html = get_page(page_url)

        if not html:
            continue

        soup = BeautifulSoup(html, "html.parser")

        links = soup.find_all("a", href=True)

        for link in links:

            title = clean_text(
                link.get_text(" ", strip=True)
            )

            href = link.get("href")

            if not title or not href:
                continue

            article_url = urljoin(page_url, href)

            if urlparse(article_url).scheme not in ("http", "https"):
                continue

            if urlparse(article_url).netloc != urlparse(page_url).netloc:
                continue

            if len(title) < 12:
                continue

            if not contains_keyword(title):
                continue

            article_url = normalize_url(article_url)

            discovered.append({
                "title": title,
                "url": article_url,
                "source": source.get("name", "غير معروف")
            })

    # إزالة الروابط المكررة
    unique = {}

    for article in discovered:
        unique[article["url"]] = article

    results = list(unique.values())

    print(f"المقالات المحتملة: {len(results)}")

    return results


# =========================================================
# EXTRACT ARTICLE CONTENT
# =========================================================

def extract_article(article):

    html = get_page(article["url"])

    if not html:
        return None

    soup = BeautifulSoup(html, "html.parser")

    # العنوان
    title_tag = soup.find("h1")

    if title_tag:
        title = clean_text(
            title_tag.get_text(" ", strip=True)
        )
    else:
        title = article["title"]

    # الوصف
    description = ""

    meta_description = soup.find(
        "meta",
        attrs={"name": "description"}
    )

    if meta_description:
        description = clean_text(
            meta_description.get("content", "")
        )

    # تاريخ النشر
    publication_date = ""

    date_selectors = [
        {"property": "article:published_time"},
        {"name": "date"},
        {"name": "pubdate"},
        {"itemprop": "datePublished"}
    ]

    for selector in date_selectors:

        tag = soup.find("meta", attrs=selector)

        if tag:
            publication_date = clean_text(
                tag.get("content", "")
            )

            if publication_date:
                break

    if not publication_date:

        time_tag = soup.find("time")

        if time_tag:
            publication_date = clean_text(
                time_tag.get("datetime")
                or time_tag.get_text(" ", strip=True)
            )

    # استخراج النص
    for tag in soup([
        "script",
        "style",
        "nav",
        "footer",
        "header",
        "aside",
        "form"
    ]):
        tag.decompose()

    content = None

    for selector in [
        "article",
        ".entry-content",
        ".post-content",
        ".article-content",
        ".content",
        "main"
    ]:

        content = soup.select_one(selector)

        if content:
            break

    if not content:
        content = soup.body or soup

    paragraphs = content.find_all([
        "p",
        "h2",
        "h3",
        "li"
    ])

    text_parts = []

    for paragraph in paragraphs:

        value = clean_text(
            paragraph.get_text(" ", strip=True)
        )

        if len(value) > 30:
            text_parts.append(value)

    article_text = "\n".join(text_parts)

    article_text = article_text[:MAX_ARTICLE_TEXT]

    if not article_text:
        article_text = description

    if not article_text:
        print("لم يتم استخراج محتوى المقال.")
        return None

    return {
        "title": title,
        "source": article["source"],
        "date": publication_date or "غير محدد",
        "description": description,
        "content": article_text,
        "url": article["url"]
    }


# =========================================================
# GEMINI ANALYSIS
# =========================================================

def analyze_with_gemini(articles):

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        print("GEMINI_API_KEY غير موجود!")
        return None

    client = genai.Client(api_key=api_key)

    articles_json = json.dumps(
        articles,
        ensure_ascii=False,
        indent=2
    )

    prompt = f"""
حلل المقالات التالية وفق التعليمات.

المقالات:

{articles_json}

أعد JSON فقط.
"""

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        max_output_tokens=MAX_OUTPUT_TOKENS
    )

    retry_delays = [10, 20, 40]

    for attempt in range(4):

        try:

            print(
                f"\nمحاولة Gemini رقم {attempt + 1}/4"
            )

            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=config
            )

            result_text = response.text

            if not result_text:
                raise ValueError("Gemini أعاد نتيجة فارغة")

            result = json.loads(result_text)

            if not isinstance(result, dict):
                raise ValueError("صيغة JSON غير صحيحة")

            if "articles" not in result:
                raise ValueError("حقل articles غير موجود")

            print("نجح تحليل Gemini!")

            return result["articles"]

        except Exception as error:

            error_text = str(error)

            print(f"خطأ Gemini: {error_text}")

            temporary_errors = [
                "503",
                "429",
                "500",
                "502",
                "504",
                "UNAVAILABLE",
                "RESOURCE_EXHAUSTED",
                "INTERNAL",
                "DEADLINE_EXCEEDED"
            ]

            is_temporary = any(
                code in error_text.upper()
                for code in temporary_errors
            )

            if not is_temporary:
                print("الخطأ ليس مؤقتاً. لن نكرر المحاولة.")
                return None

            if attempt < 3:

                delay = retry_delays[attempt]

                print(
                    f"غادي نعاود المحاولة بعد {delay} ثانية..."
                )

                time.sleep(delay)

    print("فشلت جميع محاولات Gemini.")

    return None


# =========================================================
# BUILD TELEGRAM REPORT
# =========================================================

def build_report(articles):

    today = datetime.now(
        timezone.utc
    ).strftime("%Y-%m-%d")

    if not articles:

        return (
            f"📡 تقرير MOWAJIHI اليومي\n"
            f"📅 {today}\n\n"
            f"لم يتم العثور على أخبار مهمة جديدة."
        )

    lines = [
        "📡 تقرير MOWAJIHI للأخبار التعليمية",
        f"📅 التاريخ: {today}",
        f"📰 عدد الأخبار: {len(articles)}",
        "",
        "━━━━━━━━━━━━━━━━━━"
    ]

    for index, article in enumerate(articles, 1):

        title = article.get("title", "بدون عنوان")
        source = article.get("source", "غير معروف")
        date = article.get("date", "غير محدد")
        category = article.get("category", "غير محدد")
        summary = article.get("summary", "")
        importance = article.get("importance", "غير محددة")
        status = article.get("status", "غير محدد")
        url = article.get("url", "")

        lines.extend([
            "",
            f"🔹 الخبر رقم {index}",
            f"📌 {title}",
            f"🏫 المصدر: {source}",
            f"📅 التاريخ: {date}",
            f"📂 التصنيف: {category}",
            f"⭐ الأهمية: {importance}",
            f"📍 الحالة: {status}",
            "",
            f"📝 الملخص:",
            summary,
            "",
            f"🔗 رابط الخبر:",
            url,
            "",
            "━━━━━━━━━━━━━━━━━━"
        ])

    return "\n".join(lines)


# =========================================================
# TELEGRAM
# =========================================================

def send_telegram(message):

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not token or not chat_id:

        print("بيانات Telegram غير موجودة!")

        return False

    url = (
        f"https://api.telegram.org/bot{token}/sendMessage"
    )

    # تقسيم التقرير لتجنب تجاوز حد Telegram
    chunks = []

    while len(message) > TELEGRAM_MAX_LENGTH:

        split_at = message.rfind(
            "\n",
            0,
            TELEGRAM_MAX_LENGTH
        )

        if split_at == -1:
            split_at = TELEGRAM_MAX_LENGTH

        chunks.append(message[:split_at])

        message = message[split_at:].strip()

    if message:
        chunks.append(message)

    try:

        for chunk in chunks:

            response = requests.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": chunk,
                    "disable_web_page_preview": True
                },
                timeout=REQUEST_TIMEOUT
            )

            response.raise_for_status()

            result = response.json()

            if not result.get("ok"):
                print("Telegram لم يؤكد إرسال الرسالة.")
                return False

        print("تم إرسال التقرير بنجاح إلى Telegram!")

        return True

    except Exception as error:

        print(f"خطأ Telegram: {error}")

        return False


# =========================================================
# MAIN
# =========================================================

def main():

    print("\n================================")
    print("MOWAJIHI BOT STARTED")
    print("================================\n")

    print(f"النموذج المستعمل: {MODEL}")

    sources = load_sources()

    state = load_state()

    processed_urls = set(
        state.get("processed_urls", [])
    )

    all_articles = []

    # -----------------------------------------------------
    # 1. DISCOVER ARTICLES
    # -----------------------------------------------------

    for source in sources:

        print(f"\nكنفتش في {source['name']}...")

        discovered = discover_articles(source)

        discovered = [
            article
            for article in discovered
            if article["url"] not in processed_urls
        ]

        discovered = discovered[:MAX_ARTICLES_PER_SOURCE]

        for article in discovered:
            all_articles.append(article)

    # إزالة التكرار بين المواقع
    unique_articles = {}

    for article in all_articles:
        unique_articles[article["url"]] = article

    all_articles = list(unique_articles.values())

    print(
        f"\nالمقالات الجديدة: {len(all_articles)}"
    )

    if not all_articles:

        print("لا توجد مقالات جديدة.")

        return

    # -----------------------------------------------------
    # 2. EXTRACT ARTICLE CONTENT
    # -----------------------------------------------------

    extracted_articles = []

    for article in all_articles:

        print(
            f"\nكنستخرج المقال: {article['title']}"
        )

        extracted = extract_article(article)

        if extracted:
            extracted_articles.append(extracted)

    print(
        f"\nالمقالات المستخرجة بنجاح: "
        f"{len(extracted_articles)}"
    )

    if not extracted_articles:

        print("لم نتمكن من استخراج أي مقال.")

        return

    # -----------------------------------------------------
    # 3. GEMINI ANALYSIS
    # -----------------------------------------------------

    print("\nكنرسل المقالات إلى Gemini...")

    print(f"النموذج: {MODEL}")

    print(
        f"عدد المقالات: {len(extracted_articles)}"
    )

    analyzed_articles = analyze_with_gemini(
        extracted_articles
    )

    if analyzed_articles is None:

        print(
            "فشل تحليل Gemini. لم يتم إرسال التقرير."
        )

        return

    # -----------------------------------------------------
    # 4. BUILD REPORT
    # -----------------------------------------------------

    report = build_report(analyzed_articles)

    print("\n================================")
    print("FINAL REPORT")
    print("================================\n")

    print(report)

    # -----------------------------------------------------
    # 5. DRY RUN OR SEND
    # -----------------------------------------------------

    if DRY_RUN:

        print("\nDRY_RUN مفعّل.")

        print(
            "لم يتم إرسال التقرير إلى Telegram."
        )

        print(
            "لم يتم تحديث قائمة المقالات المعالجة."
        )

        return

    # -----------------------------------------------------
    # 6. SEND TELEGRAM
    # -----------------------------------------------------

    success = send_telegram(report)

    if not success:

        print(
            "فشل الإرسال. لم يتم تحديث state.json."
        )

        return

    # -----------------------------------------------------
    # 7. SAVE PROCESSED ARTICLES
    # -----------------------------------------------------

    for article in all_articles:

        processed_urls.add(article["url"])

    state["processed_urls"] = list(
        processed_urls
    )

    save_state(state)

    print("\nتم تحديث state.json بنجاح.")

    print("\nMOWAJIHI BOT FINISHED SUCCESSFULLY")


# =========================================================
# ENTRY POINT
# =========================================================

if __name__ == "__main__":

    main()

دابا شنو تدير؟

1. دخل إلى "main.py" في GitHub.
2. اضغط على Edit.
3. حيد الكود القديم كاملاً.
4. لصق الكود الجديد كاملاً.
5. اضغط Commit changes.

ما تبدل حتى ملف آخر دابا. من بعد شغّل GitHub Actions وصيفط ليا النتيجة.

النموذج "gemini-3.5-flash-lite" موجود ضمن النماذج المستقرة حسب توثيق Google، وموجّه كذلك لمهام التصنيف واستخراج المعلومات.
