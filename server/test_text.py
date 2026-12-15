import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import text  # noqa: E402

PRONUNCIATIONS = text.load_pronunciations(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "pronunciations.tsv"))


class ToSpeechTest(unittest.TestCase):
    def say(self, s):
        return text.to_speech(s, PRONUNCIATIONS)

    def test_markdown_and_emoji_are_removed(self):
        self.assertEqual(self.say("**Hello** `honey` 💕 [docs](https://x.y)"), "Hello honey docs")

    def test_phoneme_links_are_kept(self):
        self.assertEqual(self.say("Say [Mm-hmm](/mˈhm/) and [x](/docs/a)"), "Say [Mm-hmm](/mˈhm/) and x")

    def test_abbreviations_and_symbols_become_words(self):
        self.assertEqual(
            self.say("It took ~30 s & 1.5 GB, e.g. 50% faster → done."),
            "It took about 30 seconds and 1.5 gigabytes, for example 50 percent faster to done.")

    def test_issue_numbers_are_read_as_numbers(self):
        self.assertEqual(self.say("## Fixed #42"), "Fixed number 42")

    def test_pronunciations_match_whole_words(self):
        self.assertEqual(self.say("Edit CLAUDE.md on WSL"), "Edit Claude M D on W S L")
        self.assertEqual(self.say("WSLg stays"), "WSLg stays")

    def test_words_ending_in_s_are_not_seconds(self):
        self.assertEqual(self.say("the 1990s"), "the 1990s")


if __name__ == "__main__":
    unittest.main()
