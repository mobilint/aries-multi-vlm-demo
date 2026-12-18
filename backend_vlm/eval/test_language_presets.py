"""The touch-screen preset buttons of every language must reach a tuned preset task."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend_vlm/src"))
import prompting  # noqa: E402


class LanguagePresetsTest(unittest.TestCase):
    def test_every_preset_button_maps_to_its_english_preset(self):
        # Korean has its own preset set; the other languages translate the English buttons.
        english = json.loads((ROOT / "frontend/public/questions/en.json").read_text(encoding="utf-8"))
        for language in ("en", "ja", "zh"):
            questions = json.loads((ROOT / f"frontend/public/questions/{language}.json").read_text(encoding="utf-8"))
            with self.subTest(language=language):
                self.assertEqual([prompting.preset_key(q, language) for q in questions], [q.lower() for q in english])

    def test_korean_buttons_are_presets_with_a_task_and_a_verdict(self):
        questions = json.loads((ROOT / "frontend/public/questions/ko.json").read_text(encoding="utf-8"))
        for question in questions:
            key = prompting.preset_key(question, "ko")
            with self.subTest(question=question):
                self.assertIsNotNone(key)
                self.assertIn(key, prompting.LOCALIZED_TASKS["ko"])
                if key.startswith("find "):
                    self.assertIn(key, prompting.SEARCH_OBJECTS["ko"])

    def test_a_korean_only_preset_sent_with_another_language_is_a_free_question(self):
        # A stale Korean button right after a language switch must not crash the batch.
        for language in ("en", "ja", "zh"):
            with self.subTest(language=language):
                self.assertIsNone(prompting.preset_key("노트북을 사용하는 사람을 찾아줘.", language))
                _, task = prompting.build_prompt("노트북을 사용하는 사람을 찾아줘.", language)
                self.assertTrue(task.startswith("노트북을 사용하는 사람을 찾아줘."))
                verdict = prompting.answer_verdict("노트북을 사용하는 사람을 찾아줘.", "No one.", language)
                self.assertIn(verdict, (None, "yes", "no"))

    def test_korean_find_verdicts(self):
        cases = [
            ("가방을 든 사람을 찾아줘.", "사람이 가방을 들고 있지 않습니다.", "no"),
            ("가방을 든 사람을 찾아줘.", "남성이 검은 서류가방을 들고 걷고 있습니다.", "yes"),
            ("노트북을 사용하는 사람을 찾아줘.", "노트북을 사용하는 사람은 없습니다.", "no"),
            ("노트북을 사용하는 사람을 찾아줘.", "여성이 소파에서 노트북을 사용하고 있습니다.", "yes"),
            ("에스컬레이터나 계단에 있는 사람을 찾아줘.", "에스컬레이터를 타고 올라가는 여성이 있습니다.", "yes"),
            # A negation in another sentence does not undo a match.
            ("가방을 든 사람을 찾아줘.", "남성이 가방을 들고 있습니다. 얼굴은 보이지 않습니다.", "yes"),
            ("노트북을 사용하는 사람을 찾아줘.", "노트북을 사용하는 여성이 있습니다. 다른 사람은 없습니다.", "yes"),
            ("소파에 앉아 있는 사람을 찾아줘.", "아무도 없습니다.", "no"),
            # A negation about something else in the same sentence does not undo a match.
            ("노트북을 사용하는 사람을 찾아줘.", "여성이 노트북을 사용하고 있지만 얼굴은 보이지 않습니다.", "yes"),
            ("가방을 든 사람을 찾아줘.", "남성이 가방을 들고 있으며 상자는 들고 있지 않습니다.", "yes"),
            ("가방을 든 사람을 찾아줘.", "가방을 메고 있는 사람이 없는 것 같습니다.", "no"),
            ("가방을 든 사람을 찾아줘.", "가방을 들고 있는 사람은 없습니다.", "no"),
            # The English presets in Korean use the same rule.
            ("Find Someone wearing black shirts.", "검은 셔츠를 입은 사람은 보이지 않습니다.", "no"),
            ("Find People who are sitting.", "사람들이 앉아 있지 않고 서 있습니다.", "no"),
            ("Find Someone with glasses.", "안경을 쓴 사람은 아무도 없습니다.", "no"),
            ("가방을 든 사람을 찾아줘.", "남성이 가방을 들고 있고 얼굴은 보이지 않습니다.", "yes"),
            ("노트북을 사용하는 사람을 찾아줘.", "여성이 노트북을 사용하고 있는데 얼굴은 잘 보이지 않습니다.", "yes"),
            ("Find Someone wearing black shirts.", "검정색 티셔츠를 입은 남성이 있습니다.", "yes"),
        ]
        for question, answer, verdict in cases:
            with self.subTest(answer=answer):
                self.assertEqual(prompting.answer_match(question, answer, "ko"), verdict)

    def test_japanese_and_chinese_verdicts(self):
        cases = [
            ("ja", "座っている人を探して。", "座っている人は見当たりません。", "no"),
            ("ja", "メガネをかけている人を探して。", "メガネをかけている人は誰もいません。", "no"),
            ("ja", "座っている人を探して。", "女性がソファに座り、ノートパソコンを使っている。", "yes"),
            ("ja", "バッグを持っている人はいますか？", "いいえ、何も持っていません。", "no"),
            ("zh", "找出坐着的人。", "画面中的人都站着，没有坐着的人。", "no"),
            ("zh", "找出坐着的人。", "没有人坐着。人们正在乘坐自动扶梯。", "no"),
            ("zh", "找出戴眼镜的人。", "看不清是否有人戴眼镜。", "no"),
            ("zh", "找出穿黑色衬衫的人。", "无人穿黑色衬衫。可见的衬衫颜色为深蓝色。", "no"),
            ("zh", "找出穿黑色衬衫的人。", "一名男子穿着黑色衬衫。", "yes"),
            ("zh", "有人拿着包吗？", "一个纸箱。不是。", "no"),
            ("zh", "有人拿着包吗？", "肩上背着一个背包。是。", "yes"),
            ("zh", "有人拿着包吗？", "否，什么都没有。", "no"),
            # Negated bag words, words that start with 不 without negating, other spellings of black.
            ("zh", "有人拿着包吗？", "一个纸箱，不是背包。", "no"),
            ("zh", "有人拿着包吗？", "画面中的人没有背包。", "no"),
            ("zh", "有人拿着包吗？", "他手里拿的不是手提包，是文件夹。", "no"),
            ("zh", "找出坐着的人。", "不少人坐在沙发上。", "yes"),
            ("zh", "找出坐着的人。", "不远处一名男子坐在长椅上。", "yes"),
            ("zh", "找出穿黑色衬衫的人。", "一名男子穿着黑衬衫。", "yes"),
            ("ja", "黒いシャツを着ている人を探して。", "男性が黒のシャツを着ている。", "yes"),
        ]
        for language, question, answer, verdict in cases:
            with self.subTest(answer=answer):
                self.assertEqual(prompting.answer_match(question, answer, language), verdict)

    def test_find_presets_highlight_nothing(self):
        # They are searches, not yes/no questions; only the bench scores them (answer_match).
        cases = [
            ("en", "Find People who are sitting.", "A woman is sitting on a sofa."),
            ("en", "Find Someone wearing black shirts.", "A black shirt is visible."),
            ("ko", "가방을 든 사람을 찾아줘.", "남성이 검은 서류가방을 들고 걷고 있습니다."),
            ("ja", "座っている人を探して。", "女性がソファに座り、ノートパソコンを使っている。"),
            ("zh", "找出穿黑色衬衫的人。", "一名男子穿着黑色衬衫。"),
            # A stale Korean-only button sent with another language is still a search.
            ("en", "노트북을 사용하는 사람을 찾아줘.", "Yes, a man is using a laptop."),
            ("ja", "노트북을 사용하는 사람을 찾아줘.", "はい、ノートパソコンを使っている人がいます。"),
        ]
        for language, question, answer in cases:
            with self.subTest(question=question):
                self.assertIsNone(prompting.answer_verdict(question, answer, language))
        self.assertEqual(prompting.answer_verdict("Is anyone carrying a bag?", "A backpack on a shoulder. Yes."), "yes")
        self.assertEqual(prompting.answer_verdict("有人拿着包吗？", "肩上背着一个背包。是。", "zh"), "yes")

    def test_free_yes_no_answers(self):
        cases = [
            ("ko", "네, 두 명이 있습니다.", "yes"),
            ("ko", "네 명이 서 있습니다.", None),
            ("ko", "아니요, 보이지 않습니다.", "no"),
            ("zh", "是的，有两个人。", "yes"),
            ("zh", "不是，没有人。", "no"),
            ("ja", "はい、二人います。", "yes"),
        ]
        for language, answer, verdict in cases:
            with self.subTest(answer=answer):
                self.assertEqual(prompting.answer_verdict("free question?", answer, language), verdict)

    def test_a_free_input_without_a_question_mark_is_a_question(self):
        cases = [
            ("en", "anyone wearing a red shirt", "Yes, a man in a red shirt.", "yes"),
            ("en", "Describe the people.", "Two people stand by a desk.", None),
            ("ko", "빨간 옷 입은 사람 있어", "예, 한 명이 있습니다.", "yes"),
            ("ja", "赤い服の人はいる", "いいえ、いません。", "no"),
            ("zh", "有人穿红衣服", "是的，有一个人。", "yes"),
        ]
        for language, question, answer, verdict in cases:
            with self.subTest(question=question):
                self.assertEqual(prompting.answer_verdict(question, answer, language), verdict)

    def test_a_free_find_request_is_asked_for_a_count(self):
        # The model tells a find request from a yes/no question; a count answer gets no verdict.
        for language, phrase in [("en", "find or look for"), ("ko", "찾아 달라는"), ("ja", "探す依頼"), ("zh", "查找")]:
            with self.subTest(language=language):
                _, task = prompting.build_prompt("Can you find someone in red?", language)
                self.assertIn(phrase, task)
        self.assertIsNone(prompting.answer_verdict("Can you find someone in red?", "One man in a red shirt."))
        self.assertIsNone(prompting.answer_verdict("赤い服の人を捜して", "一人、赤い服の男性がいます。", "ja"))
        # A yes/no question about someone searching keeps its verdict.
        self.assertEqual(prompting.answer_verdict("Is anyone searching their bag?", "Yes, a woman."), "yes")

    def test_free_input_may_ask_something_other_than_the_image(self):
        # "2+1" and "explain Dijkstra's algorithm" are answered, not turned into a head count.
        system, _ = prompting.build_prompt("2+1", "ko")
        self.assertTrue(system.startswith(prompting.FREE_SYSTEM))
        # A yes/no question that is not about the image must not open with Yes/No, or every card would light up.
        self.assertIn("do not start with Yes or No", prompting.FREE_SYSTEM)
        _, task = prompting.build_prompt("Is 7 a prime number?", "en")
        self.assertIn("yes/no question about the image", task)
        self.assertIn("Korean", system)
        # The presets keep the system instruction they were tuned with.
        system, _ = prompting.build_prompt("Is anyone carrying a bag?", "en")
        self.assertEqual(system, prompting.SYSTEM)

    def test_open_presets_and_camera_questions(self):
        # The talking and scene presets are not yes/no questions.
        for question in ("How many people are talking right now?", "Describe the scene in each camera view."):
            with self.subTest(question=question):
                self.assertIsNone(prompting.answer_verdict(question, "Yes, two people appear to talk."))
        # 探头 (surveillance camera) is not a Japanese 探す search.
        _, task = prompting.build_prompt("每个探头里有人吗？", "zh")
        self.assertTrue(task.endswith(prompting.LOCALIZED_GENERIC_SUFFIX["zh"]))
        self.assertEqual(prompting.answer_verdict("每个探头里有人吗？", "是的，有两个人。", "zh"), "yes")

    def test_a_bench_override_question_keeps_its_yes_no_match(self):
        # bench_vlm.py --presets-json adds a new English question to PRESETS.
        prompting.PRESETS["is anyone holding a phone?"] = "Is anyone holding a phone? Answer Yes or No."
        try:
            self.assertEqual(prompting.answer_match("Is anyone holding a phone?", "Yes, a man."), "yes")
        finally:
            del prompting.PRESETS["is anyone holding a phone?"]

    def test_every_language_localizes_every_preset(self):
        for language in ("ko", "ja", "zh"):
            with self.subTest(language=language):
                self.assertLessEqual(set(prompting.PRESETS), set(prompting.LOCALIZED_TASKS[language]))
                system, _ = prompting.build_prompt("anything", language)
                self.assertIn(prompting.LANGUAGE_NAMES[language], system)


if __name__ == "__main__":
    unittest.main()
