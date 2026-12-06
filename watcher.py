import os, re, sys, requests
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

TOPIC = os.environ["NTFY_TOPIC"]
DEBUG = os.environ.get("DEBUG") == "1"
WINDOW = int(os.environ.get("WINDOW") or 150)
PRESALE_WINDOW = int(os.environ.get("PRESALE_WINDOW") or 100)

def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()

def aliases(name, default=""):
    raw = os.environ.get(name) or default
    return [norm(x) for x in raw.split(",") if norm(x)]

def urls(name):
    return [u for u in re.split(r"[,\s]+", os.environ.get(name) or "") if u.startswith("http")]

SOURCES = urls("SOURCES")
EVENT_PAGES = urls("EVENT_PAGES")
TEAM_A = aliases("TEAM_A", "india,ind,bharat")
TEAM_B = aliases("TEAM_B", "sri lanka,srilanka,sl")
MATCH_NO = aliases("MATCH_NO", "2nd odi,second odi,odi 2,2nd one day,odi no 2")
BUY = aliases("BUY_WORDS", "starts from,onwards,book tickets,buy tickets,book now,buy now")
EVENT_BUY = aliases("EVENT_BUY_WORDS", "book tickets,buy tickets,starts from")
BLOCK = aliases("BLOCK_WORDS", "screening,watch party,telecast,viewing,fan park")
PRESALE = aliases("PRESALE_WORDS", "notify me,sale starts soon,coming soon")

def find_all(text, words):
    if not words:
        return []
    pat = r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b"
    return list(re.finditer(pat, text))

def get_text(ctx, url):
    page = ctx.new_page()
    page.goto(url, wait_until="networkidle", timeout=45000)
    for _ in range(4):
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(800)
    text = page.inner_text("body")
    page.close()
    return norm(text)

def is_blocked(text):
    return (
        "access denied" in text
        or "edgesuite" in text
        or "you don t have permission" in text
        or len(text) < 300
    )

def listing_released(text):
    for a in find_all(text, TEAM_A):
        win = text[max(0, a.start() - WINDOW): a.end() + WINDOW]
        if not find_all(win, TEAM_B):
            continue
        if MATCH_NO and not find_all(win, MATCH_NO):
            continue
        if not find_all(win, BUY):
            continue
        near = text[max(0, a.start() - 60): a.end() + 40]
        if find_all(near, BLOCK):
            continue
        ahead = text[a.end(): a.end() + PRESALE_WINDOW]
        if find_all(ahead, PRESALE):
            continue
        return win
    return None

def event_page_released(text):
    if not find_all(text, TEAM_A) or not find_all(text, TEAM_B):
        return None
    if MATCH_NO and not find_all(text, MATCH_NO):
        return None
    m = find_all(text, EVENT_BUY)
    if not m:
        return None
    return text[max(0, m[0].start() - 150): m[0].end() + 100]

def notify(url, snippet):
    site = urlparse(url).netloc
    requests.post(
        f"https://ntfy.sh/{TOPIC}",
        data=f"{site}: booking looks open. Matched: ...{snippet[:200]}...".encode("utf-8"),
        headers={
            "Title": f"IND vs SL tickets LIVE on {site}",
            "Priority": "urgent",
            "Tags": "cricket,tickets",
            "Click": url,
        },
        timeout=15,
    )

def main():
    print("listings:", SOURCES)
    print("event pages:", EVENT_PAGES)
    found = False
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(**p.devices["Pixel 7"], locale="en-IN")
        ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        for url in SOURCES + EVENT_PAGES:
            try:
                text = get_text(ctx, url)
            except Exception as e:
                print("fetch failed:", url, e)
                continue
            print(url, "-> text length:", len(text))
            if is_blocked(text):
                print("BLOCKED, missing or empty page, skipping:", url)
                if DEBUG:
                    print(text[:300])
                continue
            if DEBUG:
                print(text[:3000])
            hit = event_page_released(text) if url in EVENT_PAGES else listing_released(text)
            if hit:
                notify(url, hit)
                print("RELEASED on", url, ":", hit)
                found = True
        browser.close()
    if found:
        open("released.flag", "w").write("1")

if __name__ == "__main__":
    main()
