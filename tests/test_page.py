"""The "How it works" record: plain-English checks and the page made from it."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "bodha", "scripts"))
import bodha  # noqa: E402
import record_page  # noqa: E402
from test_facts import Repo, write  # noqa: E402

BEFORE = {"shop/catalog.py": 'PRICES = {"apple": 3}\n\n\ndef price(item):\n    return PRICES[item]\n',
          "shop/cart.py": "from shop.catalog import price\n\n\ndef total(items):\n    return sum(map(price, items))\n"}
AFTER = 'PRICES = {"apple": 3}\n\n\ndef price(item):\n    return PRICES[item] - 1\n'
PATH = ".bodha/records/2026-12-31-deal.md"
RECORD = """# Everything is now a dollar off

You asked for a sale. Every price in the shop is now $1 lower.

## How it works, buying one apple

1. **The cart asks what an apple costs**
   - What it does: It adds up the price of everything picked.
   - Why it's there: The cart asks for prices, so it didn't change.
   - [shop/cart.py:5](/shop/cart.py#L5)
2. (new) **The shop takes a dollar off** `$2`
   - What it does: It takes $1 off the normal price.
   - Why it's there: Every price comes from here, so the sale shows up everywhere.
   - [shop/catalog.py:5](/shop/catalog.py#L5)

## What could break

An item that costs less than $1 goes below zero.

## Can you explain it back?

**How do you end the sale?**

Take out the "- 1" on that line.
"""


class PageTest(unittest.TestCase):
    def setUp(self):
        self.ctx = Repo()
        self.r = self.ctx.__enter__()
        self.r.commit(BEFORE)
        write(self.r.path, "shop/catalog.py", AFTER)

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def save(self, text=RECORD):
        write(self.r.path, PATH, text)
        path = os.path.join(self.r.path, PATH)
        bodha.stamp(self.r.path, path)
        return path

    def problems(self, text):
        return " | ".join(bodha.check(self.r.path, self.save(text), coverage=True))

    def test_a_plain_record_passes(self):
        self.assertEqual(self.problems(RECORD), "")

    def test_stiff_english_is_refused(self):
        text = RECORD.replace("It takes $1 off the normal price.", "It leverages an abstraction to ensure consistency.")
        found = self.problems(text)
        self.assertIn('step 2, "What it does": avoid \'leverage\'', found)
        self.assertIn("say 'abstraction' in simpler words", found)
        self.assertIn("say 'ensure' in simpler words", found)

    def test_long_sentences_and_padding_are_refused(self):
        self.assertIn("sentence has 21 words", self.problems(RECORD.replace("You asked for a sale.", "word " * 20 + "end.")))
        self.assertIn('"What could break": 4 sentences (max 3)',
                      self.problems(RECORD.replace("goes below zero.", "goes below zero. One. Two. Three.")))

    def test_new_marks_must_match_the_change(self):
        self.assertIn("step 2: mark it (new)", self.problems(RECORD.replace("(new) ", "")))
        self.assertIn("step 1: remove (new)", self.problems(RECORD.replace("1. **", "1. (new) **")))

    def test_missing_parts_are_named(self):
        self.assertIn('no "What could break" section', self.problems(RECORD.replace("## What could break", "## Risks")))
        self.assertIn('step 1: missing "Why it\'s there:"', self.problems(RECORD.replace("Why it's there: The cart", "The cart")))

    def test_page_shows_the_steps_code_and_who_uses_it(self):
        page = record_page.build(self.r.path, self.save())
        self.assertIn("Every note on this page still matches the code.", page)
        self.assertIn("return PRICES[item] - 1", page)
        self.assertIn("Used by <code>cart.py</code>", page)
        self.assertNotIn("{{", page)

    def test_page_names_the_step_that_is_out_of_date(self):
        path = self.save()
        write(self.r.path, "shop/catalog.py", AFTER.replace("- 1", "- 2"))
        page = record_page.build(self.r.path, path)
        self.assertIn("1 of 2 notes may be out of date", page)
        self.assertIn("2. Out of date", page)

    def test_page_escapes_html_and_loads_nothing(self):
        path = self.save(RECORD.replace("a dollar off\n", 'a dollar off <img src=x onerror="alert(1)">\n', 1))
        page = record_page.build(self.r.path, path)
        self.assertNotIn("<img", page)
        self.assertIn("default-src 'none'", page)
        self.assertEqual(re.findall(r'(?:src|href)="?http', page), [])

    def test_older_records_have_no_page_but_say_why(self):
        with self.assertRaises(SystemExit) as err:
            record_page.build(self.r.path, self.save("# Old\n\n## Why each part exists\n- [a](/shop/cart.py#L1) x.\n"))
        self.assertIn("no page to show", str(err.exception))


if __name__ == "__main__":
    unittest.main()
