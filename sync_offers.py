"""Collect headline offers from jewellers' public websites into offers.json.

Run by GitHub Actions (offers.yml). Obeys robots.txt. A site that blocks or
fails is skipped; its last results are kept for up to KEEP_DAYS days.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib import robotparser
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

BRANDS = {
    "Malabar Gold & Diamonds": "https://www.malabargoldanddiamonds.com/",
    "Tanishq": "https://www.tanishq.co.in/",
    "Joyalukkas": "https://www.joyalukkas.in/",
    "Kalyan Jewellers": "https://www.kalyanjewellers.net/",
    "Bhima Jewellery": "https://www.bhimagold.com/",
    "BlueStone": "https://www.bluestone.com/",
    "CaratLane": "https://www.caratlane.com/",
    "TBZ - The Original": "https://www.tbztheoriginal.com/",
    "Senco Gold & Diamonds": "https://www.sencogoldanddiamonds.com/",
    "PC Jeweller": "https://www.pcjeweller.com/",
    "P N Gadgil Jewellers": "https://www.pngjewellers.com/",
    "Reliance Jewels": "https://www.reliancejewels.com/",
    "GRT Jewellers": "https://www.grtjewels.com/",
    "P.C. Chandra Jewellers": "https://pcchandraindia.com/",
}
AGENT = "AlankarSetuOfferBot"
OUT = "offers.json"
KEEP_DAYS = 3
PER_BRAND = 3
OFFER = re.compile(
    r"(\d{1,2}\s?%\s*(off|discount)"
    r"|(off|discount)\b.{0,40}\bmaking"
    r"|making\s+charges?\b.{0,40}\b(off|free|waived|discount\w*)\b"
    r"|\bflat\b.{0,30}\boff\b"
    r"|free\s+(gold|silver)\s+coin)",
    re.I,
)


def pick_offers(lines):
    found, seen = [], set()
    for line in lines:
        text = " ".join(line.split())
        key = text.lower()
        if 10 <= len(text) <= 110 and key not in seen and OFFER.search(text):
            seen.add(key)
            found.append(text)
    return found[:PER_BRAND]


def allowed(url):
    parts = urlparse(url)
    rules = robotparser.RobotFileParser(f"{parts.scheme}://{parts.netloc}/robots.txt")
    try:
        rules.read()
    except Exception:
        return False
    return rules.can_fetch(AGENT, url)


def read_page(page, url):
    """Return (text lines including banner alt text, links) or None."""
    if not allowed(url):
        print("  robots.txt does not allow", url)
        return None
    response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
    if not response or response.status >= 400:
        print("  refused", url, response.status if response else "")
        return None
    page.wait_for_timeout(5000)
    lines = page.inner_text("body").splitlines()
    lines += page.eval_on_selector_all("img[alt]", "els => els.map(e => e.alt)")
    links = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
    return lines, links


def scrape(page, home):
    first = read_page(page, home)
    if not first:
        return []
    lines, links = first
    host = urlparse(home).netloc
    offer_pages = [
        u for u in dict.fromkeys(urljoin(home, x.split("#")[0]) for x in links)
        if urlparse(u).netloc == host and "offer" in urlparse(u).path.lower()
    ]
    for url in offer_pages[:2]:
        more = read_page(page, url)
        if more:
            found = pick_offers(more[0])
            if found:
                return [(text, url) for text in found]
    return [(text, home) for text in pick_offers(lines)]


def main():
    now = datetime.now(timezone.utc)
    try:
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f).get("offers", [])
    except (OSError, ValueError):
        old = []
    cutoff = (now - timedelta(days=KEEP_DAYS)).isoformat()
    offers = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        for name, home in BRANDS.items():
            print(name)
            page = context.new_page()
            try:
                found = scrape(page, home)
            except Exception as error:
                print("  failed:", str(error).splitlines()[0])
                found = []
            page.close()
            print("  offers found:", len(found))
            if found:
                offers += [
                    {"shopName": name, "headline": text, "sourceUrl": url,
                     "checkedAt": now.isoformat()}
                    for text, url in found
                ]
            else:
                offers += [o for o in old
                           if o.get("shopName") == name and o.get("checkedAt", "") > cutoff]
        browser.close()
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": now.isoformat(), "offers": offers}, f, ensure_ascii=False, indent=1)
    os.replace(OUT + ".tmp", OUT)
    print("total offers:", len(offers))


if __name__ == "__main__":
    main()
