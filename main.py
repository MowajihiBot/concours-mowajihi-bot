import os
import json
import hashlib
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


SOURCES_FILE = "sources.json"
STATE_FILE = "state.json"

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


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def send_telegram_message(message):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    response = requests.post(
        url,
        data={"chat_id": chat_id, "text": message},
        timeout=30,
    )
    response.raise_for_status()

    result = response.json()
    if not result.get("ok"):
        raise RuntimeError("Telegram message sending failed.")


def make_id(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def main():
    sources_data = read_json(SOURCES_FILE, {"sources": []})
    state = read_json(STATE_FILE, {})
    known_links = set(state.get("known_links", []))

    new_links = []

    for source in sources_data.get("sources", []):
        if not source.get("enabled", True):
            continue

        source_name = source.get("name", source.get("id", "Source"))

        for page_url in source.get("urls", []):
            try:
                response = requests.get(
                    page_url,
                    timeout=30,
                    headers={"User-Agent": "ConcoursMowajihiBot/1.0"},
                )
                response.raise_for_status()

                soup = BeautifulSoup(response.text, "html.parser")

                for link in soup.find_all("a", href=True):
                    title = link.get_text(" ", strip=True)
                    target_url = urljoin(page_url, link["href"])
                    searchable_text = f"{title} {target_url}".lower()

                    if not any(word in searchable_text for word in KEYWORDS):
                        continue

                    link_id = make_id(target_url)

                    if link_id in known_links:
                        continue

                    known_links.add(link_id)
                    new_links.append(
                        f"📢 إعلان محتمل — {source_name}\n"
                        f"{title or 'رابط إعلان'}\n"
                        f"{target_url}"
                    )

                print(f"Checked: {page_url}")

            except requests.RequestException as error:
                print(f"Could not check {page_url}: {error}")

    if new_links:
        for message in new_links:
            send_telegram_message(message)
        print(f"Sent {len(new_links)} new links.")
    else:
        print("No new matching links found.")

    state["known_links"] = sorted(known_links)
    write_json(STATE_FILE, state)


if __name__ == "__main__":
    main()
