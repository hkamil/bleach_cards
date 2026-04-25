import argparse
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover - only used when tqdm is not installed.
    tqdm = None


API_URL = "https://bleach.fandom.com/api.php"
PAGE_URL = "https://bleach.fandom.com/wiki/Episodes"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/png,image/jpeg,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_episode_html(session):
    """Use the MediaWiki API; the normal wiki page can be blocked by Cloudflare."""
    params = {
        "action": "parse",
        "page": "Episodes",
        "prop": "text",
        "format": "json",
    }
    response = session.get(API_URL, params=params, headers=HEADERS, timeout=30)
    response.raise_for_status()
    data = response.json()
    return data["parse"]["text"]["*"]


def normalize_header(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def image_url_with_original_format(url):
    """Ask Fandom for the uploaded PNG/JPEG instead of its default WebP conversion."""
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["format"] = "original"
    return urlunparse(parsed._replace(query=urlencode(query)))


def find_image_url(card_cell):
    link = card_cell.select_one("a.image[href], a.mw-file-description[href], a[href]")
    if link and link.get("href"):
        return urljoin(PAGE_URL, link["href"])

    image = card_cell.select_one("img")
    if image:
        for attr in ("data-src", "src"):
            value = image.get(attr)
            if value and not value.startswith("data:"):
                return urljoin(PAGE_URL, value)

    return None


def extract_episode_cards(html):
    soup = BeautifulSoup(html, "html.parser")
    cards = []

    for table in soup.select("table"):
        rows = table.find_all("tr")
        if not rows:
            continue

        headers = [
            normalize_header(cell.get_text(" ", strip=True))
            for cell in rows[0].find_all(["th", "td"], recursive=False)
        ]
        if "card" not in headers:
            continue

        episode_index = headers.index("#") if "#" in headers else 0
        card_index = headers.index("card")

        for row in rows[1:]:
            cells = row.find_all(["th", "td"], recursive=False)
            if len(cells) <= max(episode_index, card_index):
                continue

            episode = cells[episode_index].get_text(" ", strip=True)
            if not episode:
                continue

            image_url = find_image_url(cells[card_index])
            if image_url:
                cards.append((episode, image_url_with_original_format(image_url)))

    return cards


def filename_stem(episode):
    match = re.fullmatch(r"(\d+)(?:\.(\d+))?", episode)
    if not match:
        safe_episode = re.sub(r"[^0-9A-Za-z_-]+", "_", episode).strip("_")
        return f"ep_{safe_episode}"

    stem = f"ep_{int(match.group(1)):03d}"
    if match.group(2):
        stem += f"_{match.group(2)}"
    return stem


def extension_from_response(response, fallback_url):
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "image/png":
        return "png"
    if content_type == "image/jpeg":
        return "jpeg"

    path_suffix = Path(urlparse(fallback_url).path).suffix.lower().lstrip(".")
    if path_suffix in {"png", "jpg", "jpeg"}:
        return "jpeg" if path_suffix == "jpg" else path_suffix

    return "img"


def download_card(session, episode, url, output_dir, overwrite=False):
    response = session.get(url, headers=HEADERS, stream=True, timeout=60)
    response.raise_for_status()

    extension = extension_from_response(response, url)
    path = output_dir / f"{filename_stem(episode)}.{extension}"
    if path.exists() and not overwrite:
        return path, "skipped"

    temp_path = path.with_suffix(path.suffix + ".part")
    with temp_path.open("wb") as file:
        for chunk in response.iter_content(chunk_size=1024 * 64):
            if chunk:
                file.write(chunk)
    temp_path.replace(path)
    return path, "downloaded"


def progress(iterable, total):
    if tqdm is None:
        return iterable
    return tqdm(iterable, total=total)


def main():
    parser = argparse.ArgumentParser(description="Download Bleach episode title cards from Fandom.")
    parser.add_argument("-o", "--out", default="bleach_cards", help="Output directory.")
    parser.add_argument("--limit", type=int, help="Download only the first N cards.")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing files.")
    args = parser.parse_args()

    output_dir = Path(args.out)
    output_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    html = fetch_episode_html(session)
    cards = extract_episode_cards(html)
    if args.limit is not None:
        cards = cards[: args.limit]

    print(f"{len(cards)} card image(s) found.")
    if not cards:
        return

    downloaded = 0
    skipped = 0
    failed = []
    for episode, url in progress(cards, total=len(cards)):
        try:
            path, status = download_card(session, episode, url, output_dir, args.overwrite)
            if status == "downloaded":
                downloaded += 1
            else:
                skipped += 1
            print(f"{episode}: {status} -> {path}")
        except requests.RequestException as exc:
            failed.append((episode, url, str(exc)))
            print(f"{episode}: failed -> {exc}")

    print(f"Done: {downloaded} downloaded, {skipped} skipped, {len(failed)} failed.")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
