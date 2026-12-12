import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import voices  # noqa: E402


class TiersTest(unittest.TestCase):
    def test_main_voice_then_language_then_english_by_gender(self):
        tiers = voices.tiers_for("zf_xiaoxiao")
        self.assertEqual(tiers[0], ["zf_xiaoxiao"])
        self.assertEqual(tiers[1], ["zf_xiaobei", "zf_xiaoni", "zf_xiaoyi"])
        self.assertEqual(tiers[2], ["zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang"])
        self.assertTrue(tiers[3] and all(v[:2] in ("af", "bf") for v in tiers[3]))
        self.assertTrue(tiers[4] and all(v[:2] in ("am", "bm") for v in tiers[4]))

    def test_an_english_main_voice_lists_each_voice_once(self):
        tiers = voices.tiers_for("bm_george")
        flat = [v for tier in tiers for v in tier]
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(tiers[1], ["bm_daniel", "bm_fable", "bm_lewis"])
        self.assertIn("am_adam", tiers[3])

    def test_a_blend_is_the_main_voice_and_leads_its_first_voice_language(self):
        tiers = voices.tiers_for("af_heart,af_bella")
        self.assertEqual(tiers[0], ["af_heart,af_bella"])
        self.assertIn("af_bella", tiers[1])

    def test_an_explicit_pool_is_its_first_voice_then_the_rest(self):
        config = dict(common.DEFAULTS, CLAUDE_SPEAK_VOICES="ff_siwis jf_alpha if_sara")
        self.assertEqual(common.voice_tiers(config), [["ff_siwis"], ["jf_alpha", "if_sara"]])


class PickTest(unittest.TestCase):
    def test_the_main_voice_comes_first(self):
        self.assertEqual(voices.pick(voices.tiers_for("zf_xiaoxiao"), set()), "zf_xiaoxiao")

    def test_a_random_free_voice_of_the_first_tier_that_has_one(self):
        tiers = [["main"], ["a", "b", "c"], ["d"]]
        picked = {voices.pick(tiers, {"main", "b"}, random.Random(seed)) for seed in range(50)}
        self.assertEqual(picked, {"a", "c"})
        self.assertEqual(voices.pick(tiers, {"main", "a", "b", "c"}), "d")

    def test_none_when_every_voice_is_taken(self):
        tiers = [["main"], ["a"], []]
        self.assertIsNone(voices.pick(tiers, {"main", "a"}))

class NamesTest(unittest.TestCase):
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


class SpeedTest(unittest.TestCase):
    def test_speed_is_kept_within_its_range(self):
        def speed(value):
            return common.speed(dict(common.DEFAULTS, CLAUDE_SPEAK_SPEED=value))
        self.assertEqual(speed("1.0"), 1.0)
        self.assertEqual(speed("1.35"), 1.35)
        self.assertEqual(speed("9"), common.SPEED_RANGE[1])
        self.assertEqual(speed("0.1"), common.SPEED_RANGE[0])
        self.assertEqual(speed("fast"), 1.0)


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
