# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.3 translation scaffold checks: the English and Spanish string
# files have the same keys, types and placeholders; the page has no hard-coded visible text (every
# text node and placeholder is keyed, and matches en.json); every key the code uses exists; and the
# Python side reads the same files. Runtime check with a pseudo-locale: i18n_browser_test.py.
import html.parser
import json
import pathlib
import re
import sys
import unittest

APP = pathlib.Path(__file__).resolve().parents[1]
WEB = APP / "web"
sys.path.insert(0, str(APP))
from s2r import invite  # noqa: E402

EN = json.loads((WEB / "i18n/en.json").read_text(encoding="utf-8"))
ES = json.loads((WEB / "i18n/es.json").read_text(encoding="utf-8"))
PLACEHOLDER = re.compile(r"\{(\w+)\}")


class KeyParityTests(unittest.TestCase):
    def test_same_keys(self):
        self.assertEqual(set(EN) - set(ES), set(), "missing in es")
        self.assertEqual(set(ES) - set(EN), set(), "extra in es")
        self.assertEqual(set(EN["_meta"]), set(ES["_meta"]))

    def test_same_types_lengths_and_placeholders(self):
        for k, v in EN.items():
            if k == "_meta":
                continue
            with self.subTest(key=k):
                self.assertIs(type(ES[k]), type(v))
                if isinstance(v, list):
                    self.assertEqual(len(ES[k]), len(v))
                    self.assertTrue(all(isinstance(x, str) and x for x in ES[k]))
                else:
                    self.assertTrue(ES[k].strip() and v.strip(), "empty string")
                    self.assertEqual(set(PLACEHOLDER.findall(ES[k])), set(PLACEHOLDER.findall(v)))

    def test_spanish_marked_for_native_review(self):
        self.assertEqual(ES["_meta"]["language"], "es")
        self.assertIn("machine-assisted, needs native review [VERIFY]", ES["_meta"]["status"])
        self.assertEqual(EN["_meta"]["language"], "en")

    def test_spanish_is_actually_translated(self):
        same = [k for k, v in EN.items() if k != "_meta" and v == ES[k]]
        # Allowed to match: brand name, list separator, number pattern pieces.
        # Strings made only of placeholders and punctuation ("{action}: {title}") may be the same.
        same = [k for k in same if re.search(r"[^\W\d_]", re.sub(r"\{\w+\}", "", EN[k]))]
        self.assertLessEqual(set(same), {"app.name", "list.sep", "link.minutes_value"}, same)  # "min" in both

    def test_time_settings_valid(self):
        for S in (EN, ES):
            self.assertIn(S["time.clock"], ("12h", "24h"))
            self.assertEqual(len(S["time.days"]), 7)
            self.assertEqual(len(S["time.months"]), 12)
            self.assertEqual(set(PLACEHOLDER.findall(S["time.pattern"])), {"wd", "mon", "d", "time"})


class Page(html.parser.HTMLParser):
    """Collects visible text nodes with the data-i18n key of their element (or None)."""
    VOID = {"meta", "link", "input", "br", "img", "hr"}

    def __init__(self):
        super().__init__()
        self.stack, self.texts, self.attrs = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.attrs.append((tag, a))
        if tag not in self.VOID:
            self.stack.append((tag, a))

    def handle_endtag(self, tag):
        while self.stack:
            if self.stack.pop()[0] == tag:
                break

    def handle_data(self, data):
        if data.strip() and self.stack:
            tag, a = self.stack[-1]
            if tag not in ("script", "style"):
                self.texts.append((tag, a, " ".join(data.split())))


class NoHardCodedTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = Page()
        cls.page.feed((WEB / "index.html").read_text(encoding="utf-8"))

    def test_every_visible_text_node_is_keyed_and_matches_english(self):
        unkeyed = []
        for tag, a, text in self.page.texts:
            if tag == "option" and not a.get("data-i18n"):  # language names are written in their own language on purpose
                self.assertIn(text, ("English", "Español"))
                continue
            key = a.get("data-i18n")
            if not key:
                unkeyed.append(text)
                continue
            self.assertEqual(text, " ".join(EN[key].split()), key)
        self.assertEqual(unkeyed, [])

    def test_placeholders_and_aria_labels_are_keyed(self):
        for tag, a in self.page.attrs:
            for attr in ("placeholder", "aria-label", "title", "alt"):
                if attr in a and re.search(r"[A-Za-z]", a[attr]):
                    key = a.get(f"data-i18n-{attr}")
                    self.assertTrue(key, f"{tag} {attr}={a[attr]!r} is not keyed")
                    self.assertEqual(a[attr], EN[key])

    def test_app_js_assigns_no_literal_text(self):
        src = (WEB / "app.js").read_text(encoding="utf-8")
        code = re.sub(r"//.*", "", src)
        # A non-empty string literal assigned as visible text (clearing with "" is fine).
        lit = r"\s*(\"[^\"]|'[^']|`[^`])"
        for pattern in (r"textContent\s*=" + lit, r"confirm\(" + lit, r"alert\(", r"innerHTML",
                        r"placeholder\s*=" + lit, r"\.title\s*=" + lit, r"setAttribute\(\s*[\"']aria-label[\"']\s*," + lit):
            self.assertIsNone(re.search(pattern, code), pattern)

    def test_every_key_the_code_uses_exists(self):
        used = set()
        for f in ("app.js", "core.mjs", "index.html"):
            used |= set(re.findall(r"[\"'`]((?:app|lang|node|offline|lock|plan|err|plans|status|step|btn|invite|sms|reflect|data|protect|sample|list|time|date|hands|timer|share|link|loom|keepsake|color|backup|storage)\.[a-z0-9_]+)[\"'`]",
                                   (WEB / f).read_text(encoding="utf-8")))
        dynamic = ([f"status.{s}" for s in ("planned", "happened", "not_this_time")] + [f"step.{k}" for k in ("in_person", "phone_call")]
                   + [f"err.{k}" for k in ("title_empty", "title_long", "when_missing", "when_incomplete", "minutes", "place", "other")]
                   + [f"err.people_{k}" for k in ("many", "email", "number", "long", "dup", "other")]
                   + [f"status.now_{s}" for s in ("planned", "happened", "not_this_time")]
                   + [f"color.{c}" for c in ("amber", "teal", "slate", "rose", "moss", "sky", "plum", "sand")]
                   + [f"keepsake.desc_{k}" for k in ("in_person", "phone_call")]
                   + [f"sms.{c}" for c in ("none", "too_many", "bad_number")] + [f"protect.{c}" for c in ("too_short", "mismatch")])
        used -= {"app.js"}  # the script file name, not a key
        missing = sorted(k for k in used | set(dynamic) if k not in EN)
        self.assertGreater(len(used), 60)
        self.assertEqual(missing, [])


class PythonSideTests(unittest.TestCase):
    PLAN = {"title": "Cena", "offline_step": "phone_call", "options": ["2026-12-18T18:30"], "duration_minutes": 45}

    def test_spanish_times_and_invite(self):
        self.assertEqual(invite.human_time("2026-12-18T18:30", "es"), "vie 18 dic, 18:30")
        self.assertEqual(invite.human_time("2026-12-18T18:30"), "Fri Dec 18, 6:30 PM")
        self.assertEqual(invite.human_time("2026-12-18T18:30", "es", True), "vie 18 dic 2026, 18:30")
        # Beta 0.4: a phone call opens with "¿Hablamos?", one time gets a one-time closing line, and the
        # year and time zone are in the text (tester findings M5 and H1).
        self.assertEqual(invite.invite_text(self.PLAN, "es", tz="Europe/Madrid"),
                         "¿Hablamos? Cena, por teléfono.\nCuándo: vie 18 dic 2026, 18:30 (45 min)\nZona horaria: Madrid (UTC+1)\nAvísame si te viene bien.")

    def test_english_invite_beta_04(self):
        self.assertEqual(invite.invite_text(self.PLAN, tz="America/Chicago"),
                         "Want to talk? Cena, by phone.\nWhen: Fri Dec 18, 2026, 6:30 PM (45 min)\nTime zone: Chicago (UTC-6)\nLet me know if that works for you.")

    def test_fmt_single_pass_and_unknown_language(self):
        self.assertEqual(invite.fmt("{a}-{b}", a="{b}", b="x"), "{b}-x")
        with self.assertRaises(ValueError):
            invite.strings("fr")


if __name__ == "__main__":
    unittest.main()
