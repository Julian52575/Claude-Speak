import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import client  # noqa: E402
import common  # noqa: E402
import voices  # noqa: E402

CATALOG = voices.Catalog.load()
CONFIG = dict(common.DEFAULTS, CLAUDE_SPEAK_VOICE="bf_emma", CLAUDE_SPEAK_VOLUME="40",
              CLAUDE_SPEAK_SPEED="1.1")


def parse(text):
    return client.parse_try(text.split(), CATALOG, CONFIG)


class ParseTryTest(unittest.TestCase):
    def test_nothing_given_uses_the_sample_and_current_settings(self):
        self.assertEqual(parse(""), (client.TRY_MESSAGE, "bf_emma", 0.4, 1.1))

    def test_message_alone_keeps_its_case(self):
        self.assertEqual(parse("Hello World"), ("Hello World", "bf_emma", 0.4, 1.1))

    def test_message_then_every_setting(self):
        self.assertEqual(parse("Hello there af_bella 0.6 1.2"), ("Hello there", "af_bella", 0.6, 1.2))

    def test_voice_and_volume_keep_the_current_speed(self):
        self.assertEqual(parse("Hi AF_Bella 0.5"), ("Hi", "af_bella", 0.5, 1.1))

    def test_a_voice_alone_says_the_sample(self):
        self.assertEqual(parse("af_heart:0.7,af_bella:0.3"),
                         (client.TRY_MESSAGE, "af_heart:0.7,af_bella:0.3", 0.4, 1.1))

    def test_numbers_without_a_voice_are_part_of_the_message(self):
        self.assertEqual(parse("I have 3 cats 2"), ("I have 3 cats 2", "bf_emma", 0.4, 1.1))

    def test_a_misspelled_voice_is_refused_not_spoken(self):
        with self.assertRaisesRegex(ValueError, "Invalid voice"):
            parse("Hello af_belle 0.5")

    def test_quotes_around_the_message_are_not_spoken(self):
        self.assertEqual(parse('"Nice to meet you !" zf_xiaoxiao 0.5'),
                         ("Nice to meet you !", "zf_xiaoxiao", 0.5, 1.1))

    def test_errors_end_with_the_usage(self):
        with self.assertRaisesRegex(ValueError, "\nUsage:\n    /speak try "):
            parse("Hi af_bella 60")

    def test_out_of_range_values_are_refused(self):
        for text in ("Hi af_bella 60", "Hi af_bella 0", "Hi af_bella 1 3", "Hi af_bella nan"):
            with self.assertRaises(ValueError):
                parse(text)


if __name__ == "__main__":
    unittest.main()


class CodeVersionTest(unittest.TestCase):
    def test_reads_this_copy_as_a_comparable_tuple(self):
        version = client.code_version(os.path.dirname(os.path.abspath(client.__file__)))
        self.assertTrue(version and all(isinstance(n, int) for n in version))
        self.assertLess((0, 9, 0), (0, 11, 0))  # numeric, not text, order

    def test_unknown_copy_is_older_than_any(self):
        self.assertEqual(client.code_version("/nonexistent/server"), ())
        self.assertLess((), (0, 1, 0))


class ModeTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.saved = common.MODE_FILE, common.MUTE_FILE
        common.MODE_FILE = os.path.join(self.dir, "mode")
        common.MUTE_FILE = os.path.join(self.dir, "mute")

    def tearDown(self):
        common.MODE_FILE, common.MUTE_FILE = self.saved

    def write(self, path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_no_files_means_brief(self):
        self.assertEqual(common.mode(), "brief")
        self.assertFalse(common.is_muted())

    def test_retired_mute_file_means_quiet(self):
        self.write(common.MUTE_FILE, "on\n")
        self.assertTrue(common.is_muted())

    def test_mode_file_wins_over_mute_file(self):
        self.write(common.MUTE_FILE, "on\n")
        self.write(common.MODE_FILE, "present\n")
        self.assertEqual(common.mode(), "present")
        self.assertFalse(common.is_muted())
