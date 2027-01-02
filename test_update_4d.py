import unittest
from datetime import date

from update_4d import COMPANIES, parse_cards, merge


def card(title="Magnum 4D ??", day="02-01-2027", draw="471/27", first="0012", partial=False):
    special = [f"{n:04d}" for n in range(1000, 1010)]
    if partial:
        special.pop()
    consolation = [f"{n:04d}" for n in range(2000, 2010)]
    rows = [title, "Date: " + day, "Draw No: " + draw,
            "1st Prize ??", first, "2nd Prize ??", "0345", "3rd Prize ??", "6789",
            "Special ???", "----", *special, "Consolation ???", *consolation,
            "4D Jackpot 1 Prize", "RM 10,000,000.00"]
    return "".join(f"<div>{s}</div>" for s in rows)


class FeedTests(unittest.TestCase):
    today = date(2027, 1, 3)

    def test_all_providers_and_leading_zeros(self):
        titles = ["Magnum 4D ??", "SportsToto 4D ??", "Da Ma Cai 1+3D ???", "Sabah 88 4D ????", "Sandakan 4D", "Special CashSweep", "Singapore 4D"]
        cards = parse_cards("".join(card(title) for title in titles), self.today)
        self.assertEqual([a["id"] for a in cards], [cfg["id"] for cfg in COMPANIES])
        self.assertTrue(all(a["first"] == "0012" and len(a["special"]) == 10 and len(a["consolation"]) == 10 for a in cards))

    def test_partial_rejected_and_no_borrowing(self):
        cards = parse_cards(card(partial=True) + card("SportsToto 4D ??"), self.today)
        self.assertEqual([a["id"] for a in cards], ["toto"])

    def test_lotto_not_4d(self):
        self.assertFalse(parse_cards(card("SportsToto 5D, 6D, Lotto"), self.today))

    def test_invalid_and_future_dates(self):
        for bad in ("03-14-2027", "04-01-2027"):
            self.assertFalse(parse_cards(card(day=bad), self.today))

    def test_old_draw_cannot_overwrite_new(self):
        old = parse_cards(card(), self.today)[0]
        earlier = parse_cards(card(day="30-12-2026", first="1012"), self.today)[0]
        result, changed = merge([old], [(earlier, "https://example.com/")], self.today)
        self.assertEqual(result, [old])
        self.assertEqual(changed, [])

    def test_same_draw_conflicts(self):
        old = parse_cards(card(), self.today)[0]
        new = parse_cards(card(day="03-01-2027", draw="472/27"), self.today)[0]
        conflicting = parse_cards(card(day="03-01-2027", draw="472/27", first="1012"), self.today)[0]
        result, changed = merge([old], [(new, "https://a.test/"), (conflicting, "https://b.test/")], self.today)
        self.assertEqual(result, [old]); self.assertEqual(changed, [])

    def test_new_complete_draw_updates_independently(self):
        old = parse_cards(card(), self.today)[0]
        new = parse_cards(card(day="2027-1-3", draw="472/27", first="1012"), self.today)[0]
        other = parse_cards(card("Singapore 4D"), self.today)[0]
        result, changed = merge([old, other], [(new, "https://a.test/"), (new, "https://b.test/")], self.today)
        self.assertEqual(changed, ["magnum"])
        self.assertEqual(result[0]["drawDate"], "03-01-2027")
        self.assertEqual(result[0]["source_count"], 2)
        self.assertEqual(result[1], other)

    def test_unchanged_keeps_old_metadata(self):
        previous = parse_cards(card(), self.today)[0]
        result, changed = merge([previous], [(previous, "https://a.test/")], self.today)
        self.assertEqual(result, [previous]); self.assertEqual(changed, [])

    def test_same_day_single_source_correction_rejected(self):
        previous = parse_cards(card(), self.today)[0]
        corrected = parse_cards(card(first="1012"), self.today)[0]
        result, changed = merge([previous], [(corrected, "https://a.test/")], self.today)
        self.assertEqual(result, [previous]); self.assertEqual(changed, [])


if __name__ == "__main__":
    unittest.main()

