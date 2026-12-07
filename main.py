import json
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


SOURCES_FILE = "sources.json"

KEYWORDS = [
    "concours",
    "inscription",
    "admission",
    "candidature",
    "recrutement",
    "préinscription",
    "preinscription",
    "ولوج",
    "مباراة",
    "التسجيل",
]


def read_sources():
    with open(SOURCES_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def scan_page(page_url, source_name):
    print(f"\n--- كنفتش: {source_name} ---")
    print(f"الموقع: {page_url}")

    try:
        response = requests.get(
            page_url,
            timeout=25,
            headers={"User-Agent": "Mozilla/5.0 ConcoursMowajihiBot/1.0"},
        )
        response.raise_for_status()

    except requests.RequestException as error:
        print(f"تعذر فتح الموقع: {error}")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    found_links = []

    for link in soup.find_all("a", href=True):
        title = link.get_text(" ", strip=True)
        target_url = urljoin(page_url, link["href"])

        searchable_text = f"{title} {target_url}".lower()

        if any(keyword in searchable_text for keyword in KEYWORDS):
            found_links.append((title or "رابط بلا عنوان", target_url))

    # حذف الروابط المكررة داخل نفس الصفحة
    unique_links = list(dict.fromkeys(found_links))

    print(f"عدد الروابط المحتملة: {len(unique_links)}")

    for title, url in unique_links[:15]:
        print(f"- {title}\n  {url}")

    if len(unique_links) > 15:
        print(f"... كاينين {len(unique_links) - 15} روابط أخرى ما تعرضوش هنا.")

    return unique_links


def main():
    data = read_sources()
    total = 0

    for source in data.get("sources", []):
        if not source.get("enabled", True):
            continue

        source_name = source.get("name", source.get("id", "موقع"))

        for page_url in source.get("urls", []):
            links = scan_page(page_url, source_name)
            total += len(links)

    print("\nانتهى الاختبار.")
    print(f"مجموع الروابط المحتملة: {total}")
    print("هاد النسخة اختبار فقط: ما صيفطات حتى رسالة وما بدلات حتى ملف.")


if __name__ == "__main__":
    main()
