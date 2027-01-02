"""Fetch complete 4D result cards; never replace newer draws with older data."""

import concurrent.futures
import html
import json
import re
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

MYT = timezone(timedelta(hours=8))
COMPANIES = [
    dict(id="magnum", region="??", companyName="Magnum 4D ??", headerColor="#D89B00", title=r"magnum\s+4d(?:\s+classic)?"),
    dict(id="toto", region="??", companyName="Sports Toto ??", headerColor="#C62828", title=r"sports\s*toto\s+4d"),
    dict(id="dmc", region="??", companyName="Da Ma Cai ??? 1+3D", headerColor="#1565C0", title=r"da\s*ma\s*cai\s+1\s*\+\s*3d"),
    dict(id="sabah", region="??", companyName="Sabah 88 ????", headerColor="#AD1457", title=r"sabah\s+88(?:\s+4d)?"),
    dict(id="stc", region="??", companyName="Sandakan STC ???", headerColor="#2E7D32", title=r"sandakan\s+4d"),
    dict(id="cashsweep", region="??", companyName="Sarawak CashSweep ?????", headerColor="#00838F", title=r"(?:special|sarawak)\s+cash\s*sweep(?:\s+4d)?"),
    dict(id="sgpools", region="???", companyName="Singapore Pools ??? 4D", headerColor="#0D47A1", title=r"singapore(?:\s+pools)?\s+4d"),
]
URLS = [
    "https://www.check4d.org/",
    "https://www.check4d.org/sabah-sarawak-4d-results/",
    "https://www.check4d.org/singapore-4d-results/",
    "https://live4d.org/",
    "https://4d2ulive.com/sabah-sarawak-4d-results/",
]
DATE_RE = re.compile(r"(?<!\d)(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})(?!\d)")
DRAW_RE = re.compile(r"\bdraw\s*(?:no\.?|number)\s*[::]?\s*(\d{1,5}(?:/\d{2,4})?)\b", re.I)
SPECIAL_RE = re.compile(r"^(?:special|starter|lucky)\s*(?:prizes?)?(?:\s|$|[???])", re.I)
CONSOLATION_RE = re.compile(r"^consolation\s*(?:prizes?)?(?:\s|$|?)", re.I)
END_RE = re.compile(r"^(?:[\s\d]*[dD]\s+)?(?:jackpot|next draw|estimated|bonus|more |3d\b|5d\b|6d\b|lotto\b|advertisements|date\s*:|draw\s+date)", re.I)


def fetch_html(url):
    # Respect publisher availability: one retry, bounded duration, no bypassing failures.
    req = urllib.request.Request(url, headers={
        "User-Agent": "4DResultsWin/1.1 (public results reader)",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read(4_000_000).decode("utf-8", errors="replace")
        except Exception:
            if attempt:
                raise
            time.sleep(2)


def lines_from_html(raw):
    raw = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1\s*>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<!--.*?-->", " ", raw, flags=re.S)
    # Preserve table cells and labels as separate tokens, rather than collecting every number.
    raw = html.unescape(re.sub(r"<[^>]+>", "\n", raw))
    return [re.sub(r"\s+", " ", line).strip() for line in raw.splitlines() if line.strip()]


def parse_date(value):
    if not isinstance(value, str):
        return None
    m = DATE_RE.search(value)
    if not m:
        return None
    parts = m.group().replace("/", "-").split("-")
    try:
        if len(parts[0]) == 4:
            y, mo, d = map(int, parts)
        else:
            d, mo, y = map(int, parts)
        return date(y, mo, d)
    except ValueError:
        return None


def title_matches(line, cfg):
    # Deliberately disallow other game variants, including 5D/6D/Lotto/Jackpot.
    return bool(re.fullmatch(cfg["title"] + r"(?:\s*[\u3400-\u9fff]+)?", line, re.I))


def award_numbers(lines):
    vals = []
    for line in lines:
        # Only number cells. Ignore amounts, dates, draw IDs, labels, and placeholders.
        if re.fullmatch(r"[\d\s*---]+", line):
            vals.extend(re.findall(r"(?<!\d)\d{4}(?!\d)", line))
    return vals


def extract(lines, start, cfg, today):
    window = lines[start + 1:start + 110]
    # The first date must follow this exact provider title closely.
    date_pos = next((i for i, line in enumerate(window[:10]) if DATE_RE.search(line)), None)
    if date_pos is None:
        return None
    d = parse_date(window[date_pos])
    if not d or d > today:
        return None
    after_date = window[date_pos + 1:]
    # Never borrow prize fields from the next company or draw.
    stop = next((i for i, line in enumerate(after_date) if DATE_RE.search(line) or any(title_matches(line, c) for c in COMPANIES)), len(after_date))
    body = after_date[:stop]
    first_special = next((i for i, line in enumerate(body) if SPECIAL_RE.match(line)), None)
    if first_special is None:
        return None
    first_consol = next((i for i in range(first_special + 1, len(body)) if CONSOLATION_RE.match(body[i])), None)
    if first_consol is None:
        return None
    top_lines = body[:first_special]
    positions = []
    for ordinal in ("1st", "2nd", "3rd"):
        indices = [i for i, line in enumerate(top_lines) if re.match(rf"^{ordinal}(?:\s|$|[???])", line, re.I)]
        if len(indices) != 1:
            return None
        positions.append(indices[0])
    if positions != sorted(positions):
        return None
    top = []
    for begin, end in zip(positions, positions[1:] + [len(top_lines)]):
        found = award_numbers(top_lines[begin + 1:end])
        if len(found) != 1:
            return None
        top.append(found[0])
    special = award_numbers(body[first_special + 1:first_consol])
    tail = body[first_consol + 1:]
    end = next((i for i, line in enumerate(tail) if END_RE.match(line)), len(tail))
    consolation = award_numbers(tail[:end])
    if len(special) != 10 or len(consolation) != 10:
        return None
    draw = DRAW_RE.search(" ".join(window[date_pos:date_pos + 8]))
    # Duplicate values across prize groups are possible in some operator formats;
    # only ensure the top three are individually distinct; don't change source order.
    if len(set(top)) != 3:
        return None
    return {**{k: cfg[k] for k in ("id", "region", "companyName", "headerColor")},
            "drawDate": d.strftime("%d-%m-%Y"), "drawNo": draw.group(1) if draw else "-",
            "first": top[0], "second": top[1], "third": top[2],
            "special": special, "consolation": consolation}


def parse_cards(raw, today):
    lines = lines_from_html(raw)
    found = []
    for cfg in COMPANIES:
        for i, line in enumerate(lines):
            if title_matches(line, cfg):
                award = extract(lines, i, cfg, today)
                if award:
                    found.append(award)
    return found


def signature(item):
    return (item["first"], item["second"], item["third"],
            tuple(sorted(item["special"])), tuple(sorted(item["consolation"])))


def source_host(url):
    return (urlparse(url).hostname or "").removeprefix("www.")


def merge(previous, candidates, today):
    """Accept only complete results with a valid, non-regressing date.

    Disagreement between equal-date source cards is not publishable. Same-date
    corrections to an already published result require two distinct hosts.
    """
    previous_by_id = {item["id"]: item for item in previous}
    result = []
    changed = []
    for cfg in COMPANIES:
        cid = cfg["id"]
        old = previous_by_id.get(cid)
        old_date = parse_date(old.get("drawDate", "")) if old else None
        valid = [(item, url) for item, url in candidates if item["id"] == cid and
                 (d := parse_date(item["drawDate"])) is not None and d <= today and (old_date is None or d >= old_date)]
        if not valid:
            print(f"{cid}: no complete non-regressing candidate; retaining previous draw")
            if old:
                result.append(old)
            continue
        newest = max(parse_date(item["drawDate"]) for item, _ in valid)
        latest = [(item, url) for item, url in valid if parse_date(item["drawDate"]) == newest]
        signatures = {signature(item) for item, _ in latest}
        if len(signatures) != 1:
            print(f"::warning::{cid}: sources disagree for {newest}; retaining previous draw")
            if old:
                result.append(old)
            continue
        item = dict(latest[0][0])
        hosts = {source_host(url) for _, url in latest}
        draw_numbers = {candidate["drawNo"] for candidate, _ in latest if candidate["drawNo"] != "-"}
        if len(draw_numbers) > 1:
            print(f"::warning::{cid}: draw numbers disagree for {newest}; retaining previous draw")
            if old:
                result.append(old)
            continue
        item["drawNo"] = next(iter(draw_numbers), "-")
        if old and newest == old_date:
            if signature(old) == signature(item):
                # Preserve the existing verified ordering and timestamp.
                if old.get("drawNo", "-") != "-" or item["drawNo"] == "-":
                    result.append(old)
                    print(f"{cid}: unchanged ({newest})")
                    continue
            elif len(hosts) < 2:
                print(f"::warning::{cid}: unconfirmed correction; retaining previous draw")
                result.append(old)
                continue
        item["source_urls"] = sorted({url for _, url in latest})
        item["source_count"] = len(hosts)
        item["verification_status"] = "cross_checked" if len(hosts) >= 2 else "single_source"
        result.append(item)
        changed.append(cid)
        print(f"{cid}: accepted {newest} from {len(hosts)} distinct source host(s)")
    # Preserve any existing additional categories not handled by this 4D updater.
    known = {cfg["id"] for cfg in COMPANIES}
    result.extend(item for item in previous if item["id"] not in known)
    return result, changed


def main():
    path = Path("results.json")
    current = json.loads(path.read_text(encoding="utf-8"))
    today = datetime.now(MYT).date()
    candidates = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(fetch_html, url): url for url in URLS}
        for future in concurrent.futures.as_completed(futures):
            url = futures[future]
            try:
                cards = parse_cards(future.result(), today)
                candidates.extend((card, url) for card in cards)
                print(f"Checked {url}: {len(cards)} complete 4D cards")
            except Exception as exc:
                print(f"::warning::Fetch failed for {url}: {exc}")
    if not candidates:
        raise RuntimeError("No complete 4D results from any source; previous results.json preserved")
    results, changed = merge(current.get("results", []), candidates, today)
    if not changed:
        print("No new verified draw data; original feed timestamp retained")
        return
    current["results"] = results
    current["updated_at"] = datetime.now(MYT).strftime("%Y-%m-%d %H:%M")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    print(f"Updated provider(s): {', '.join(changed)}")


if __name__ == "__main__":
    main()

