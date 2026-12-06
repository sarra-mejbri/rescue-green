import re
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import theme  # noqa: E402


def luminance(hex_color):
    channels = [int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class ThemeTests(unittest.TestCase):
    def test_text_pairs_meet_wcag_aa_in_both_modes(self):
        for name, palette in (("clair", theme.LIGHT), ("sombre", theme.DARK)):
            for fg, bg in theme.TEXT_PAIRS:
                with self.subTest(mode=name, pair=(fg, bg)):
                    self.assertGreaterEqual(contrast(palette[fg], palette[bg]), 4.5)

    def test_interface_elements_meet_3_to_1(self):
        for name, palette in (("clair", theme.LIGHT), ("sombre", theme.DARK)):
            for fg, bg in theme.UI_PAIRS:
                with self.subTest(mode=name, pair=(fg, bg)):
                    self.assertGreaterEqual(contrast(palette[fg], palette[bg]), 3.0)

    def test_streamlit_config_matches_tokens(self):
        config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]
        palette = theme.LIGHT
        self.assertEqual(config["base"], "light")
        self.assertEqual(config["primaryColor"], palette["primary"])
        self.assertEqual(config["backgroundColor"], palette["bg"])
        self.assertEqual(config["secondaryBackgroundColor"], palette["surface-muted"])
        self.assertEqual(config["textColor"], palette["text"])
        self.assertEqual(config["borderColor"], palette["border"])
        self.assertEqual(config["sidebar"]["backgroundColor"], palette["sidebar-bg"])
        self.assertEqual(config["sidebar"]["textColor"], palette["sidebar-text"])
        self.assertEqual(config["font"], f"{theme.FONT_FAMILY}:{theme.FONT_URL}")

    def test_light_mode_is_the_default(self):
        self.assertEqual(theme.mode(), "light")
        self.assertIs(theme.colors(), theme.LIGHT)
        self.assertIs(theme.map_colors(), theme.MAP_LIGHT)

    def test_stylesheet_only_uses_defined_variables(self):
        css = (ROOT / "app" / "styles.css").read_text(encoding="utf-8")
        defined = set(re.findall(r"--rg-[\w-]+", theme.css_variables(theme.LIGHT, theme.MAP_LIGHT)))
        defined |= set(re.findall(r"(--rg-[\w-]+)\s*:", css))
        used = set(re.findall(r"var\((--rg-[\w-]+)", css))
        self.assertEqual(used - defined, set())

    def test_stylesheet_has_no_hard_coded_colors(self):
        css = (ROOT / "app" / "styles.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [])

    def test_dark_mode_defines_every_token(self):
        self.assertEqual(set(theme.LIGHT), set(theme.DARK))
        self.assertEqual(set(theme.MAP_LIGHT), set(theme.MAP_DARK))


if __name__ == "__main__":
    unittest.main()
