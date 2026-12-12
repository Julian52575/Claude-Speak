import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import voices  # noqa: E402

CATALOG = voices.Catalog.load()


class TiersTest(unittest.TestCase):
    def test_main_voice_then_language_then_english_by_gender(self):
        tiers = voices.tiers_for("zf_xiaoxiao", CATALOG)
        self.assertEqual(tiers[0], ["zf_xiaoxiao"])
        self.assertEqual(tiers[1], ["zf_xiaobei", "zf_xiaoni", "zf_xiaoyi"])
        self.assertEqual(tiers[2], ["zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang"])
        self.assertTrue(tiers[3] and all(v[:2] in ("af", "bf") for v in tiers[3]))
        self.assertTrue(tiers[4] and all(v[:2] in ("am", "bm") for v in tiers[4]))

    def test_an_english_main_voice_lists_each_voice_once(self):
        tiers = voices.tiers_for("bm_george", CATALOG)
        flat = [v for tier in tiers for v in tier]
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(tiers[1], ["bm_daniel", "bm_fable", "bm_lewis"])
        self.assertIn("am_adam", tiers[3])

    def test_a_blend_is_the_main_voice_and_leads_its_first_voice_language(self):
        tiers = voices.tiers_for("af_heart,af_bella", CATALOG)
        self.assertEqual(tiers[0], ["af_heart,af_bella"])
        self.assertIn("af_bella", tiers[1])

    def test_tiers_stay_in_the_main_voice_source(self):
        tiers = voices.tiers_for("zf_001", CATALOG)
        flat = [v for tier in tiers for v in tier]
        self.assertNotIn("zf_xiaoxiao", flat)
        self.assertIn("zm_010", tiers[2])
        self.assertEqual(tiers[3], ["af_maple", "af_sol", "bf_vale"])
        self.assertEqual(tiers[4], [])

    def test_the_main_voice_tier_is_written_canonically(self):
        self.assertEqual(voices.tiers_for("af_heart:2,af_bella:2", CATALOG)[0], ["af_heart,af_bella"])

    def test_an_explicit_pool_is_its_first_voice_then_the_rest(self):
        config = dict(common.DEFAULTS, CLAUDE_SPEAK_VOICES="ff_siwis jf_alpha if_sara")
        self.assertEqual(common.voice_tiers(config), [["ff_siwis"], ["jf_alpha", "if_sara"]])


class PickTest(unittest.TestCase):
    def test_the_main_voice_comes_first(self):
        self.assertEqual(voices.pick(voices.tiers_for("zf_xiaoxiao", CATALOG), set()), "zf_xiaoxiao")

    def test_a_random_free_voice_of_the_first_tier_that_has_one(self):
        tiers = [["main"], ["a", "b", "c"], ["d"]]
        picked = {voices.pick(tiers, {"main", "b"}, random.Random(seed)) for seed in range(50)}
        self.assertEqual(picked, {"a", "c"})
        self.assertEqual(voices.pick(tiers, {"main", "a", "b", "c"}), "d")

    def test_none_when_every_voice_is_taken(self):
        tiers = [["main"], ["a"], []]
        self.assertIsNone(voices.pick(tiers, {"main", "a"}))

class SpecTest(unittest.TestCase):
    def test_a_bare_name_belongs_to_the_first_source_that_has_it(self):
        self.assertEqual(CATALOG.parse("af_bella"), [voices.Part("v1.0", "af_bella", 1.0)])
        self.assertEqual(CATALOG.parse("zf_001"), [voices.Part("v1.1-zh", "zf_001", 1.0)])
        self.assertEqual(CATALOG.parse("v1.1-zh/af_maple")[0].source, "v1.1-zh")

    def test_weights_are_scaled_to_add_up_to_one(self):
        self.assertEqual(CATALOG.normalize("af_heart:7,af_bella:3"), "af_heart:0.7,af_bella:0.3")
        self.assertEqual(CATALOG.normalize("af_heart:0.7,af_bella"), "af_heart:0.412,af_bella:0.588")
        self.assertEqual(CATALOG.normalize(" af_heart , af_bella "), "af_heart,af_bella")
        self.assertEqual(CATALOG.normalize("af_heart:3"), "af_heart")
        parts = CATALOG.parse("af_heart:1,af_bella:3")
        self.assertEqual(voices.normalized(parts), [0.25, 0.75])

    def test_a_canonical_spec_reads_back_the_same(self):
        spec = CATALOG.normalize("zf_001:1,zf_002:2,zf_003:4")
        self.assertEqual(CATALOG.normalize(spec), spec)

    def test_invalid_specs_say_what_is_wrong(self):
        cases = {
            "af_bela": "unknown voice 'af_bela'",
            "af_heart,": "a voice name is missing",
            "": "a voice name is missing",
            "af_heart:x": "must be a number",
            "af_heart:0": "above 0",
            "af_heart:-1,af_bella": "above 0",
            "af_heart:inf": "above 0",
            "nope/af_heart": "unknown source 'nope'",
            "v1.1-zh/af_heart": "unknown voice 'af_heart' in source v1.1-zh",
            "af_heart,zf_001": "one source only",
            "af_heart,af_heart:2": "each voice once",
        }
        for spec, message in cases.items():
            with self.subTest(spec=spec), self.assertRaises(ValueError) as caught:
                CATALOG.parse(spec)
            self.assertIn(message, str(caught.exception))


class SourcesTest(unittest.TestCase):
    def write(self, folder, content):
        path = os.path.join(folder, "sources.json")
        with open(path, "w") as f:
            f.write(content)
        return path

    def test_a_user_source_adds_voices_and_shared_names_need_its_id(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, '[{"id": "mine", "repo": "me/kokoro", "model": "m.pth",'
                                 ' "voices": ["af_bella", "af_custom"]}]')
            known = voices.Catalog.load(path)
        self.assertEqual(list(known.sources), ["v1.0", "v1.1-zh", "mine"])
        self.assertEqual(known.normalize("af_custom"), "af_custom")
        self.assertEqual(known.parse("af_bella")[0].source, "v1.0")
        self.assertEqual(known.normalize("mine/af_bella:1,af_custom:3"), "mine/af_bella:0.25,af_custom:0.75")

    def test_a_user_source_replaces_a_built_in_one_of_the_same_id(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, '[{"id": "v1.1-zh", "repo": "fork/zh", "model": "m.pth", "voices": ["zf_x"]}]')
            known = voices.Catalog.load(path)
        self.assertEqual(known.sources["v1.1-zh"].repo, "fork/zh")
        self.assertEqual(known.sources["v1.1-zh"].voices, ("zf_x",))

    def test_a_broken_user_file_is_ignored_with_a_warning(self):
        for content in ("not json", '{"id": "x"}', '[{"id": "x"}]', '[{"id": "a/b", "repo": "r",'
                        ' "model": "m", "voices": []}]'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as d:
                known = voices.Catalog.load(self.write(d, content))
                self.assertEqual(list(known.sources), ["v1.0", "v1.1-zh"])
                self.assertEqual(len(known.warnings), 1)

    def test_a_missing_user_file_is_fine(self):
        known = voices.Catalog.load("/nonexistent/sources.json")
        self.assertEqual(known.warnings, [])

    def test_v1_1_slows_long_sentences_and_v1_0_does_not(self):
        zh, v10 = CATALOG.sources["v1.1-zh"], CATALOG.sources["v1.0"]
        self.assertEqual([zh.speed_factor(n) for n in (10, 83, 133, 183, 400)], [1.0, 1.0, 0.9, 0.8, 0.8])
        self.assertEqual(v10.speed_factor(400), 1.0)


class MainVoiceTest(unittest.TestCase):
    def test_an_invalid_main_voice_falls_back_to_the_default_and_says_why(self):
        config = dict(common.DEFAULTS, CLAUDE_SPEAK_VOICE="af_heart,zf_001")
        main, problem = common.main_voice(config, CATALOG)
        self.assertEqual(main, common.DEFAULTS["CLAUDE_SPEAK_VOICE"])
        self.assertIn("one source only", problem)
        self.assertEqual(common.voice_tiers(config, CATALOG)[0], [main])


class DescribeTest(unittest.TestCase):
    def test_voices_are_listed_by_the_name_the_command_accepts(self):
        text = voices.describe("zf_xiaoxiao", voices.tiers_for("zf_xiaoxiao", CATALOG), CATALOG)
        self.assertIn("zf_xiaoxiao*", text)
        self.assertIn("zf_001", text)
        self.assertNotIn(" 001,", text)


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
        self.assertEqual(voices.lang_for("v1.1-zh/bf_vale:0.5,af_sol", "auto"), "b")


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
