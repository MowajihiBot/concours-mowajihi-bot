import json
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


SOURCES_FILE = "sources.json"

KEYWORDS = [
    "concours", "inscription", "admission", "candidature",
    "préinscription", "preinscription", "bourse", "bourses",
    "bac libre", "libre", "résultat", "resultat",
    "مباراة", "التسجيل", "منحة", "المنح", "باك حر",
    "السادس", "التاسعة", "نتائج", "ولوج"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MowajihiBot/1.0)"
}


def read_sources():
    with open(SOURCES_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def clean_text(text):
    return re.sub(r"\s+", " ", text).strip()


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
        target_url = urljoin(page_url, link["href"])

        if not title or len(title) < 12:
            continue

        parsed = urlparse(target_url)

        if parsed.scheme not in ("http", "https"):
            continue

        if any(word in title.lower() for word in KEYWORDS):
            found[target_url] = title

    articles = [
        {"source": source_name, "title": title, "url": url}
        for url, title in found.items()
    ]

    print(f"عدد المقالات المحتملة: {len(articles)}")

    for article in articles:
        print(f"- {article['title']}\n  {article['url']}")

    return articles


def main():
    data = read_sources()
    all_articles = []

    for source in data.get("sources", []):
        if not source.get("enabled", True):
            continue

        name = source.get("name", source.get("id", "موقع"))

        for page_url in source.get("urls", []):
            all_articles.extend(scan_page(page_url, name))

    # إزالة المقالات المكررة حسب الرابط
    unique_articles = {}
    for article in all_articles:
        unique_articles[article["url"]] = article

    print("\n===== النتيجة النهائية =====")
    print(f"عدد المقالات الفريدة: {len(unique_articles)}")
    print("اختبار جمع العناوين فقط: لا إرسال لتلغرام ولا تعديل للملفات.")


if __name__ == "__main__":
    main()
