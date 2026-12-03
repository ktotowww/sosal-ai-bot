from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import ai_engine
import knowledge


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        mocks = ExitStack()
        self.addCleanup(mocks.close)
        directory = Path(mocks.enter_context(TemporaryDirectory()))
        self.topics_path = directory / "knowledge.json"
        mocks.enter_context(patch("knowledge.KNOWLEDGE_PATHS", (self.topics_path,)))
        people_path = directory / "people.json"
        mocks.enter_context(patch("people.PEOPLE_PATHS", (people_path,)))
        mocks.enter_context(patch("ai_engine.SYSTEM_PROMPT", "Ты бот."))
        mocks.enter_context(patch("user_profiles.get_user_profile", return_value=None))
        write_json(people_path, {"people": [
            {"handles": ["@writer"], "summary": "Карточка автора."},
            {"handles": ["@hidden"], "summary": "Закрытая карточка автора.", "private": True},
        ]})
        write_json(self.topics_path, {"knowledge": [
            {"name": "Проект Север", "aliases": ["north demo"], "summary": "Учебный проект."},
            {"name": "Проект Юг", "summary": "Закрытый проект.", "private": True},
        ]})

    def test_reply_mentions_go_to_model_but_not_to_profile_or_saved_question(self):
        question = "@test_bot мнение?"
        quote = "@writer: Предлагаю NORTH DEMO.\nИтог завтра."
        with patch("ai_engine.get_user_config", return_value={"text_model": ai_engine.DEFAULT_TEXT_MODEL}), \
             patch("ai_engine.get_user_context", return_value=[]), \
             patch("ai_engine.request_google_studio", return_value="Хорошая идея.") as model, \
             patch("ai_engine.save_user_context") as save, \
             patch("ai_engine.threading.Thread") as thread:
            result = ai_engine.ask_text_ai("@reader", question, 11, reply_context=quote)

        self.assertEqual(result, "Хорошая идея.")
        self.assertIn("> @writer: Предлагаю NORTH DEMO.\n> Итог завтра.", model.call_args.args[2])
        self.assertIn(f"Запрос пользователя:\n[@reader]: {question}", model.call_args.args[2])
        prompt = model.call_args.kwargs["system_prompt_override"]
        self.assertIn("Карточка автора.", prompt)
        self.assertIn("Учебный проект.", prompt)
        self.assertNotIn("Закрытый проект.", prompt)
        self.assertEqual(save.call_args.args[1][0]["text"], f"[@reader]: {question}")
        self.assertEqual(thread.call_args.kwargs["args"], (11, "reader", question))

    def test_guest_filters_private_cards_in_request_and_recent_history(self):
        history = [{"role": "user", "text": "@hidden, Проект Юг"}]
        question = "Что думаешь о @writer и Проект Север?"
        guest_prompt = ai_engine.build_system_prompt(question, history, 11, guest=True)
        member_prompt = ai_engine.build_system_prompt(question, history, 11)

        self.assertIn("Карточка автора.", guest_prompt)
        self.assertIn("Учебный проект.", guest_prompt)
        for summary in ("Закрытая карточка автора.", "Закрытый проект."):
            self.assertNotIn(summary, guest_prompt)
            self.assertIn(summary, member_prompt)

    def test_topic_loader_accepts_plain_list_and_keeps_ranking_and_limits(self):
        write_json(self.topics_path, [
            {"aliases": ["север"], "summary": f"Алиас {i}"} for i in range(3)
        ] + [{"name": "Север", "summary": "Точное название"}])

        self.assertEqual(knowledge.build_knowledge_section("северный"), "")
        section = knowledge.build_knowledge_section("СЕВЕР?")
        self.assertEqual(len(section.splitlines()), 4)
        self.assertIn("Точное название", section.splitlines()[1])
        self.assertNotIn("Алиас 2", section)

    def test_missing_topic_file_is_optional(self):
        with patch("knowledge.KNOWLEDGE_PATHS", (self.topics_path.with_name("missing.json"),)):
            prompt = ai_engine.build_system_prompt("@writer, Проект Север", [], 11)
        self.assertIn("Карточка автора.", prompt)
        self.assertNotIn("СПРАВКА ПО ТЕМАМ", prompt)
