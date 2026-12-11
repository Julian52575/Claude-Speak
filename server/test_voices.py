import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import voices  # noqa: E402


class PoolTest(unittest.TestCase):
    def test_main_voice_first_then_same_language_and_gender(self):
        pool = voices.pool_for("zf_xiaoxiao")
        self.assertEqual(pool[:4], ["zf_xiaoxiao", "zf_xiaobei", "zf_xiaoni", "zf_xiaoyi"])
        self.assertTrue(all(v.startswith("zm_") for v in pool[4:]))

    def test_a_male_main_voice_puts_male_voices_first(self):
        self.assertEqual(voices.pool_for("bm_george")[:4], ["bm_george", "bm_daniel", "bm_fable", "bm_lewis"])

    def test_a_blend_leads_its_first_voice_language(self):
        pool = voices.pool_for("af_heart,af_bella")
        self.assertEqual(pool[0], "af_heart,af_bella")
        self.assertTrue(all(v[0] == "a" for v in pool))

    def test_an_explicit_pool_wins(self):
        config = dict(common.DEFAULTS, CLAUDE_SPEAK_VOICES="ff_siwis jf_alpha")
        self.assertEqual(common.voice_pool(config), ["ff_siwis", "jf_alpha"])

    def test_unknown_names_are_reported(self):
        self.assertEqual(voices.unknown_parts("af_bella"), [])
        self.assertEqual(voices.unknown_parts("af_bela,af_heart"), ["af_bela"])
        self.assertEqual(voices.unknown_parts(""), ["(empty)"])


class LanguageTest(unittest.TestCase):
    def test_codes_aliases_and_letters_are_accepted(self):
        self.assertEqual(voices.language_letter("fr"), "f")
        self.assertEqual(voices.language_letter("PT-BR"), "p")
        self.assertEqual(voices.language_letter("en_gb"), "b")
        self.assertEqual(voices.language_letter("japanese"), "j")
        self.assertEqual(voices.language_letter("z"), "z")
        self.assertIsNone(voices.language_letter("klingon"))
        self.assertIsNone(voices.language_letter("auto"))

    def test_the_reply_language_wins_over_the_voice(self):
        self.assertEqual(voices.lang_for("zf_xiaoxiao", "fr"), "f")
        self.assertEqual(voices.lang_for("bf_emma", "en-us"), "a")

    def test_auto_reads_english_british_for_a_british_voice(self):
        self.assertEqual(voices.lang_for("zf_xiaoxiao", "auto"), "a")
        self.assertEqual(voices.lang_for("bm_george,bm_lewis", "auto"), "b")
        self.assertEqual(voices.lang_for("af_bella", ""), "a")


class VolumeTest(unittest.TestCase):
    def test_volume_is_a_clamped_gain(self):
        self.assertEqual(common.volume(dict(common.DEFAULTS)), 1.0)
        self.assertEqual(common.volume(dict(common.DEFAULTS, CLAUDE_SPEAK_VOLUME="40")), 0.4)
        self.assertEqual(common.volume(dict(common.DEFAULTS, CLAUDE_SPEAK_VOLUME="500")), 1.0)
        self.assertEqual(common.volume(dict(common.DEFAULTS, CLAUDE_SPEAK_VOLUME="0")), 0.01)
        self.assertEqual(common.volume(dict(common.DEFAULTS, CLAUDE_SPEAK_VOLUME="loud")), 1.0)


class SetEnvValuesTest(unittest.TestCase):
    def test_updates_keeps_comments_and_turns_off_the_explicit_pool(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, ".env")
            with open(path, "w") as f:
                f.write("# a comment\nCLAUDE_SPEAK_VOICES=zf_xiaoxiao zf_xiaobei\n"
                        "CLAUDE_SPEAK_SPEED=1.2\nCLAUDE_SPEAK_VOICE=zf_xiaoxiao\n")
            common.set_env_values(path, {"CLAUDE_SPEAK_VOICE": "af_bella"},
                                  disable=("CLAUDE_SPEAK_VOICES",))
            with open(path) as f:
                lines = f.read().splitlines()
        self.assertEqual(lines[0], "# a comment")
        self.assertTrue(lines[1].startswith("# CLAUDE_SPEAK_VOICES=zf_xiaoxiao zf_xiaobei"))
        self.assertEqual(lines[2:], ["CLAUDE_SPEAK_SPEED=1.2", "CLAUDE_SPEAK_VOICE=af_bella"])

    def test_adds_a_missing_setting(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", ".env")
            common.set_env_values(path, {"CLAUDE_SPEAK_VOICE": "bf_emma"})
            with open(path) as f:
                self.assertEqual(f.read(), "CLAUDE_SPEAK_VOICE=bf_emma\n")


if __name__ == "__main__":
    unittest.main()
