import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from config import Macro, MacroEvent, default_macros, expand_macro, load_macros, save_macros


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "macros.json"

    def test_missing_file_returns_independent_defaults_without_writing(self):
        first = load_macros(self.path)
        self.assertEqual(len(first), 8)
        first.pop()
        self.assertEqual(len(load_macros(self.path)), 8)
        self.assertFalse(self.path.exists())

    def test_round_trip_unicode_and_order(self):
        macros = default_macros()
        macros[2] = Macro("Café", "<TX>CQ <MYCALL>\n<RX>")
        save_macros(self.path, macros)
        self.assertEqual(load_macros(self.path), macros)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["macros"][2]["name"], "Café")

    def test_validation_does_not_replace_existing_file(self):
        save_macros(self.path, default_macros())
        original = self.path.read_bytes()
        for invalid in ([], default_macros()[:-1], [Macro("same", "")] * 8,
                        [Macro(" ", "")] + default_macros()[1:],
                        [Macro("test", "<BAD>")] + default_macros()[1:],
                        [Macro("test", 2)] + default_macros()[1:]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                save_macros(self.path, invalid)
            self.assertEqual(self.path.read_bytes(), original)

    def test_failed_replace_preserves_original_and_cleans_temporary(self):
        save_macros(self.path, default_macros())
        original = self.path.read_bytes()
        with patch("config.os.replace", side_effect=OSError("failed")):
            with self.assertRaises(OSError):
                save_macros(self.path, default_macros())
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_invalid_disk_data_is_not_silently_reset(self):
        for data in ('{', '[]', '{"macros": []}',
                     json.dumps({"macros": [{"name": "x", "text": "", "extra": 1}] * 8})):
            with self.subTest(data=data):
                self.path.write_text(data, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_macros(self.path)

    def test_expansion_preserves_actions_order_and_does_not_reparse_values(self):
        result = expand_macro("<CLRTX><TX><CALL> de <MYCALL> <NAME> <RST><RX><LOG>",
                              {"CALL": "K1ABC", "MYCALL": "W1AW", "NAME": "<TX>", "RST": "599"})
        self.assertEqual(result, (MacroEvent("CLRTX"), MacroEvent("TX"),
                                  MacroEvent("text", "K1ABC de W1AW <TX> 5NN"),
                                  MacroEvent("RX"), MacroEvent("LOG")))

    def test_rst_abbreviation_only_affects_substitution(self):
        values = {"RST": "599", "CALL": "K9ABC"}
        self.assertEqual(expand_macro("599 <RST> <CALL>", values),
                         (MacroEvent("text", "599 5NN K9ABC"),))
        self.assertEqual(values["RST"], "599")

    def test_empty_missing_whitespace_and_invalid_tags(self):
        self.assertEqual(expand_macro("", {}), ())
        self.assertEqual(expand_macro(" <CALL>\n<RX> ", {"CALL": "K1ABC"}),
                         (MacroEvent("text", " K1ABC\n"), MacroEvent("RX"), MacroEvent("text", " ")))
        for values in ({}, {"CALL": ""}, {"CALL": "  "}):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "CALL"):
                expand_macro("<CALL>", values)
        for text in ("<call>", "<MYNAME>", "<TX:foo>"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                expand_macro(text, {})
        with self.assertRaises(ValueError):
            expand_macro("<CALL>", {"CALL": None})


if __name__ == "__main__":
    unittest.main()