import json
import re
import urllib.request
from datetime import datetime, timezone, timedelta

COMPANIES = [
    {"id": "magnum", "region": "西馬", "companyName": "Magnum 4D 萬能", "headerColor": "#D89B00", "keywords": ["magnum 4d", "magnum", "万能"]},
    {"id": "toto", "region": "西馬", "companyName": "Sports Toto 多多", "headerColor": "#C62828", "keywords": ["sportstoto 4d", "sports toto", "toto", "多多"]},
    {"id": "dmc", "region": "西馬", "companyName": "Da Ma Cai 大馬彩 1+3D", "headerColor": "#1565C0", "keywords": ["da ma cai 1+3d", "damacai", "da ma cai", "大马彩", "大馬彩"]},
    {"id": "sabah", "region": "東馬", "companyName": "Sabah 88 沙巴萬字", "headerColor": "#AD1457", "keywords": ["sabah 88", "sabah 4d", "sabah", "沙巴"]},
    {"id": "stc", "region": "東馬", "companyName": "Sandakan STC 山打根", "headerColor": "#2E7D32", "keywords": ["sandakan 4d", "sandakan", "stc", "山打根"]},
    {"id": "cashsweep", "region": "東馬", "companyName": "Special CashSweep 大萬", "headerColor": "#00838F", "keywords": ["special cashsweep", "cashsweep", "大万", "砂勞越"]},
    {"id": "sgpools", "region": "新加坡", "companyName": "Singapore Pools 新加坡 4D", "headerColor": "#0D47A1", "keywords": ["singapore 4d", "singapore pools", "新加坡"]},
    {"id": "brunei", "region": "汶萊", "companyName": "Brunei 4D 汶萊開彩", "headerColor": "#455A64", "keywords": ["brunei", "汶莱", "汶萊"]},
]

URLS = [
    "https://www.check4d.org/",
    "https://live4d.org/",
    "https://www.check4d.org/sabah-sarawak-4d-results/",
    "https://www.check4d.org/singapore-4d-results/",
]

def fetch_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", errors="ignore")

def strip_tags(html: str) -> str:
    text = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", "\n", text)
    return text

def parse_companies(text: str, existing_map: dict):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    four_digit_re = re.compile(r"\b\d{4}\b")
    date_re = re.compile(r"\d{2}[-/]\d{2}[-/]\d{4}|\d{4}[-/]\d{2}[-/]\d{2}")
    draw_re = re.compile(r"\b\d{3,4}/\d{2}\b")

    for cfg in COMPANIES:
        cid = cfg["id"]
        if cid in existing_map:
            continue
        start_idx = next(
            (
                i
                for i, line in enumerate(lines)
                if len(line) < 60 and any(kw in line.lower() for kw in cfg["keywords"])
            ),
            -1,
        )
        if start_idx == -1:
            continue

        window = lines[start_idx : min(start_idx + 50, len(lines))]
        window_text = " ".join(window)
        numbers = []
        for line in window:
            cleaned = draw_re.sub("", date_re.sub("", line))
            for m in four_digit_re.findall(cleaned):
                if len(numbers) < 23:
                    numbers.append(m)
            if len(numbers) == 23:
                break

        if len(numbers) == 23:
            date_match = date_re.search(window_text)
            draw_match = draw_re.search(window_text)
            existing_map[cid] = {
                "id": cid,
                "region": cfg["region"],
                "companyName": cfg["companyName"],
                "headerColor": cfg["headerColor"],
                "drawDate": date_match.group(0) if date_match else "最新開彩",
                "drawNo": draw_match.group(0) if draw_match else "-",
                "first": numbers[0],
                "second": numbers[1],
                "third": numbers[2],
                "special": numbers[3:13],
                "consolation": numbers[13:23],
            }

def main():
    with open("results.json", "r", encoding="utf-8") as f:
        current_data = json.load(f)

    previous_by_id = {item["id"]: item for item in current_data.get("results", [])}
    fetched_map = {}

    for url in URLS:
        if len(fetched_map) == len(COMPANIES):
            break
        try:
            html = fetch_html(url)
            plain_text = strip_tags(html)
            parse_companies(plain_text, fetched_map)
            print(f"Fetched from {url}, total matched: {len(fetched_map)}")
        except Exception as e:
            print(f"Fetch warning for {url}: {e}")

    merged_results = []
    for cfg in COMPANIES:
        cid = cfg["id"]
        if cid in fetched_map:
            merged_results.append(fetched_map[cid])
        elif cid in previous_by_id:
            merged_results.append(previous_by_id[cid])

    myt = timezone(timedelta(hours=8))
    now_str = datetime.now(myt).strftime("%Y-%m-%d %H:%M")

    output = {
        "updated_at": now_str,
        "disclaimer": "開彩成績僅供參考，一切以各博彩機構官方公告為準。",
        "results": merged_results,
    }

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
