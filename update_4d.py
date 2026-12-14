import json
import re
import urllib.request
from datetime import datetime, timezone, timedelta

COMPANIES = [
    {"id": "magnum", "region": "西馬", "companyName": "Magnum 4D 萬能", "headerColor": "#D89B00", "keywords": ["magnum 4d", "magnum", "万能"]},
    {"id": "toto", "region": "西馬", "companyName": "Sports Toto 多多", "headerColor": "#C62828", "keywords": ["sports toto", "sportstoto", "toto 4d", "多多"]},
    {"id": "dmc", "region": "西馬", "companyName": "Da Ma Cai 大馬彩 1+3D", "headerColor": "#1565C0", "keywords": ["da ma cai", "damacai", "1+3d", "大马彩", "大馬彩"]},
    {"id": "sabah", "region": "東馬", "companyName": "Sabah 88 沙巴萬字", "headerColor": "#AD1457", "keywords": ["sabah 88", "sabah 4d", "diriwan", "沙巴"]},
    {"id": "stc", "region": "東馬", "companyName": "Sandakan STC 山打根", "headerColor": "#2E7D32", "keywords": ["sandakan 4d", "sandakan", "stc 4d", "山打根"]},
    {"id": "cashsweep", "region": "東馬", "companyName": "Sarawak CashSweep 砂拉越大萬", "headerColor": "#00838F", "keywords": ["special cashsweep", "sarawak cashsweep", "cashsweep", "cash sweep", "砂劳越大万", "砂拉越大萬"]},
    {"id": "sgpools", "region": "新加坡", "companyName": "Singapore Pools 新加坡 4D", "headerColor": "#0D47A1", "keywords": ["singapore 4d", "singapore pools", "sgpools", "新加坡"]},
]

ALL_STOP_KEYWORDS = [
    "magnum", "sports toto", "sportstoto", "da ma cai", "damacai",
    "sabah 88", "sabah 4d", "sandakan", "cashsweep", "cash sweep",
    "singapore 4d", "singapore pools", "grand dragon", "perdana", "lucky hari"
]

URLS = [
    "https://www.check4d.org/",
    "https://www.check4d.org/sabah-sarawak-4d-results/",
    "https://www.check4d.org/singapore-4d-results/",
    "https://live4d.org/",
    "https://4d2ulive.com/sabah-sarawak-4d-results/",
]

def fetch_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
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

def extract_company_block(lines: list, start_idx: int, cfg: dict) -> dict | None:
    window = []
    for offset in range(0, min(65, len(lines) - start_idx)):
        line = lines[start_idx + offset]
        lower_line = line.lower()
        # 遇到下一家公司的標題列就立刻停止，防止跨區誤抓別家號碼
        if offset > 2 and len(line) < 55:
            is_other_company = any(
                skw in lower_line and skw not in cfg["keywords"]
                for skw in ALL_STOP_KEYWORDS
            )
            if is_other_company:
                break
        window.append(line)

    window_text = " ".join(window)
    four_digit_re = re.compile(r"\b\d{4}\b")
    date_re = re.compile(r"\d{2}[-/]\d{2}[-/]\d{4}|\d{4}[-/]\d{2}[-/]\d{2}")
    draw_re = re.compile(r"\b\d{3,4}/\d{2}\b")

    first_num = ""
    second_num = ""
    third_num = ""
    numbers = []

    for i, line in enumerate(window):
        lower_line = line.lower()
        cleaned = draw_re.sub("", date_re.sub("", line))
        found = four_digit_re.findall(cleaned)

        if ("1st" in lower_line or "首獎" in line or "首奖" in line) and i + 1 < len(window):
            next_nums = four_digit_re.findall(window[i + 1])
            if next_nums and not first_num:
                first_num = next_nums[0]
        elif ("2nd" in lower_line or "二獎" in line or "二奖" in line) and i + 1 < len(window):
            next_nums = four_digit_re.findall(window[i + 1])
            if next_nums and not second_num:
                second_num = next_nums[0]
        elif ("3rd" in lower_line or "三獎" in line or "三奖" in line) and i + 1 < len(window):
            next_nums = four_digit_re.findall(window[i + 1])
            if next_nums and not third_num:
                third_num = next_nums[0]

        for m in found:
            if len(numbers) < 23:
                numbers.append(m)

    if len(numbers) < 23:
        return None

    p1 = first_num if first_num else numbers[0]
    p2 = second_num if second_num else numbers[1]
    p3 = third_num if third_num else numbers[2]

    if cfg["id"] == "dmc" and not second_num and not third_num:
        p2, p3 = numbers[2], numbers[1]

    date_match = date_re.search(window_text)
    draw_match = draw_re.search(window_text)

    return {
        "id": cfg["id"],
        "region": cfg["region"],
        "companyName": cfg["companyName"],
        "headerColor": cfg["headerColor"],
        "drawDate": date_match.group(0) if date_match else "最新開彩",
        "drawNo": draw_match.group(0) if draw_match else "-",
        "first": p1,
        "second": p2,
        "third": p3,
        "special": numbers[3:13],
        "consolation": numbers[13:23],
    }

def parse_companies(text: str, existing_map: dict):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    used_signatures = {
        (v["first"], v["second"], v["third"]) for v in existing_map.values()
    }

    for cfg in COMPANIES:
        cid = cfg["id"]
        if cid in existing_map:
            continue
        for i, line in enumerate(lines):
            if len(line) < 60 and any(kw in line.lower() for kw in cfg["keywords"]):
                parsed = extract_company_block(lines, i, cfg)
                if parsed:
                    sig = (parsed["first"], parsed["second"], parsed["third"])
                    # 嚴格防呆：絕不允許兩家公司出現完全相同的首二三獎組合
                    if sig not in used_signatures:
                        existing_map[cid] = parsed
                        used_signatures.add(sig)
                        break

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
            print(f"Checked {url} -> total matched: {len(fetched_map)}/{len(COMPANIES)}")
        except Exception as e:
            print(f"Fetch warning for {url}: {e}")

    merged_results = []
    for cfg in COMPANIES:
        cid = cfg["id"]
        if cid in fetched_map:
            item = fetched_map[cid]
            item["companyName"] = cfg["companyName"]
            merged_results.append(item)
        elif cid in previous_by_id:
            old_item = previous_by_id[cid]
            # 若舊資料曾誤存到別家重複的首二三獎，直接剔除不顯示錯誤資料
            is_duplicate = any(
                old_item["first"] == m["first"] and old_item["second"] == m["second"]
                for m in merged_results
            )
            if not is_duplicate:
                old_item["companyName"] = cfg["companyName"]
                merged_results.append(old_item)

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
