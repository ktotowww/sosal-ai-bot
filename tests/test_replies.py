from contextlib import ExitStack
import importlib
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from telebot import TeleBot, types

from handlers import register_handlers


def telegram_message(user_id, username, **content):
    return {
        "message_id": user_id,
        "date": 1700000000,
        "chat": {"id": -100, "type": "supergroup", "title": "Test chat"},
        "from": {"id": user_id, "is_bot": user_id == 123, "first_name": username, "username": username},
        **content,
    }


class ReplyTests(unittest.TestCase):
    def setUp(self):
        self.bot = TeleBot("123:test", threaded=False)
        self.bot.reply_to = Mock()
        self.bot.get_me = Mock(return_value=SimpleNamespace(id=123, username="Sosal_Test_Bot"))
        mocks = ExitStack()
        self.addCleanup(mocks.close)
        self.ask = mocks.enter_context(patch("handlers.ask_text_ai", return_value="Мнение бота."))
        self.compare = mocks.enter_context(patch("handlers.compare_github_targets"))
        mocks.enter_context(patch.multiple(
            "handlers", BOT_ID=None, BOT_USERNAME=None,
            is_flooding=Mock(return_value=False),
            check_and_increment_daily_limit=Mock(return_value=(True, 49)),
        ))
        register_handlers(self.bot)

    def send(self, text, **content):
        message = telegram_message(11, "reader", text=text, **content)
        self.bot.process_new_updates([types.Update.de_json({"update_id": 1, "message": message})])

    def test_mentioned_reply_uses_text_and_skips_github_comparison(self):
        question = "@SOSAL_TEST_BOT, сравни аргументы"
        original = telegram_message(12, "writer", text="Моё предложение.")
        self.send(question, reply_to_message=original)

        self.ask.assert_called_once_with("@reader", question, 11, guest=False, reply_context="@writer: Моё предложение.")
        self.compare.assert_not_called()
        message, answer = self.bot.reply_to.call_args.args
        self.assertEqual(message.message_id, 11)
        self.assertEqual(answer, "Мнение бота.")

    def test_bare_username_in_reply_uses_media_caption(self):
        question = "sosal_test_bot мнение?"
        photo = {"file_id": "photo", "file_unique_id": "unique", "width": 100, "height": 100}
        original = telegram_message(12, "writer", photo=[photo], caption="Подпись к фото.")
        self.send(question, reply_to_message=original)

        self.ask.assert_called_once_with("@reader", question, 11, guest=False, reply_context="@writer: Подпись к фото.")

    def test_other_bot_and_bare_name_without_reply_do_not_trigger(self):
        original = telegram_message(12, "writer", text="Моё предложение.")
        self.send("@sosal_test_bot_extra мнение?", reply_to_message=original)
        self.send("sosal_test_bot мнение?")
        self.ask.assert_not_called()
        self.bot.reply_to.assert_not_called()

    def test_reply_to_bot_without_mention_keeps_existing_behavior(self):
        original = telegram_message(123, "Sosal_Test_Bot", text="Ответ бота.")
        self.send("Почему?", reply_to_message=original)
        self.ask.assert_called_once_with("@reader", "Почему?", 11)

    def test_missing_text_explains_what_is_supported(self):
        original = telegram_message(12, "writer", dice={"emoji": "🎲", "value": 4})
        self.send("@sosal_test_bot мнение?", reply_to_message=original)
        self.ask.assert_not_called()
        self.assertIn("нет текста или подписи", self.bot.reply_to.call_args.args[1])

    def test_guest_reply_is_dispatched_and_uses_guest_context(self):
        guest_bot = TeleBot("123:test", threaded=False)
        with patch("config.TELEGRAM_TOKEN", "123:test"), patch("telebot.TeleBot", return_value=guest_bot):
            main = importlib.import_module("main")
        question = "@sosal_test_bot мнение?"
        original = telegram_message(12, "writer", text="Вот мой текст.")
        query_id = "test_query_" * 8
        guest_message = telegram_message(11, "reader", text=question, reply_to_message=original, guest_query_id=query_id)
        update = types.Update.de_json({"update_id": 1, "guest_message": guest_message})

        with patch.object(guest_bot, "answer_guest_query") as send, patch.multiple(
            main, is_flooding=Mock(return_value=False),
            check_and_increment_daily_limit=Mock(return_value=(True, 49)),
        ):
            guest_bot.process_new_updates([update])

        self.ask.assert_called_once_with("@reader", question, 11, guest=True, reply_context="@writer: Вот мой текст.")
        send.assert_called_once()
        sent_query_id, result = send.call_args.args
        self.assertEqual(sent_query_id, query_id)
        self.assertLessEqual(len(result.id.encode()), 64)
        self.assertEqual(result.input_message_content.message_text, "Мнение бота.")
