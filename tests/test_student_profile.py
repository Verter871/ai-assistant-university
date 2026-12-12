"""Profile integration tests. Profile storage is in SQLite memory, not user databases."""
import importlib.util
import os
import sqlite3
import sys
import types
import unittest
import uuid
from pathlib import Path
from contextlib import contextmanager, closing
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
CODE_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = Path(os.environ.get("MAGIC_TEST_SOURCE_ROOT", CODE_ROOT))
sys.path.insert(0, str(SOURCE_ROOT))
sys.path.insert(0, str(CODE_ROOT))

from flask import Blueprint, Flask


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, (CODE_ROOT / filename if (CODE_ROOT / filename).exists() else SOURCE_ROOT / filename))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@contextmanager
def patched_modules(replacements):
    # Restore only our stubs; keep lazily imported scientific modules loaded.
    absent = object()
    previous = {name: sys.modules.get(name, absent) for name in replacements}
    sys.modules.update(replacements)
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is absent:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


# Importing the original requests module initializes real DB files, so isolate it.
request_stub = types.ModuleType("requests")
request_stub.register_request = Mock(return_value=1)
request_stub.get_requests = Mock(return_value=[])
activity_stub = types.ModuleType("activity")
activity_stub.log_event = Mock()
activity_stub.generate_report = Mock(return_value="")
with patched_modules({"requests": request_stub, "activity": activity_stub}):
    agent_module = load_module("_profile_test_agent", "agent.py")
profile_module = load_module("_profile_test_store", "student_profile.py")

A = "КРТ4-21Б"
B = "ТВН5-11Б"


class ProfileAPITests(unittest.TestCase):
    def setUp(self):
        self.uri = "file:profile-tests-" + uuid.uuid4().hex + "?mode=memory&cache=shared"
        self.keeper = sqlite3.connect(self.uri, uri=True)
        self.addCleanup(self.keeper.close)
        self.app = Flask("profile-tests")
        self.app.config.update(TESTING=True, SECRET_KEY="test-only-secret",
                               STUDENT_PROFILE_DB=self.uri)
        profile_module.setup_student_profiles(self.app)
        self.client = self.app.test_client()

    def payload(self, group=A, name="Никита Тестов"):
        return dict(full_name=name, group_name=group, email="nikita@example.test",
                    student_id="ST-101", library_id="LIB-202", pass_id="PASS-303")

    def token(self, client=None):
        response = (client or self.client).get("/api/profile")
        self.assertEqual(response.status_code, 200)
        return response.json["csrf_token"]

    def save(self, payload=None, client=None):
        client = client or self.client
        return client.put("/api/profile", json=payload or self.payload(),
                          headers={"X-CSRF-Token": self.token(client)})

    def test_roundtrip_and_persistence_without_session_cookie(self):
        response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/profile").json["profile"], self.payload())
        cookie = self.client.get_cookie(profile_module.COOKIE_NAME)
        self.assertIsNotNone(cookie)
        header = next(h for h in response.headers.getlist("Set-Cookie")
                      if h.startswith(profile_module.COOKIE_NAME + "="))
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Lax", header)
        self.assertNotIn("nikita@example.test", cookie.value)
        reopened = self.app.test_client()
        reopened.set_cookie(profile_module.COOKIE_NAME, cookie.value)
        self.assertEqual(reopened.get("/api/profile").json["profile"], self.payload())

    def test_two_browsers_are_isolated(self):
        other = self.app.test_client()
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(self.save(self.payload(B, "Другой Студент"), other).status_code, 200)
        self.assertEqual(self.client.get("/api/profile").json["profile"]["group_name"], A)
        self.assertEqual(other.get("/api/profile").json["profile"]["group_name"], B)

    def test_csrf_required_for_save_and_delete(self):
        self.assertEqual(self.client.put("/api/profile", json=self.payload()).status_code, 403)
        self.assertEqual(self.client.delete("/api/profile").status_code, 403)
        self.token()
        self.assertEqual(self.client.put("/api/profile", json=self.payload(),
                         headers={"X-CSRF-Token": "invalid"}).status_code, 403)

    def test_unknown_group_does_not_replace_saved_group(self):
        self.save()
        response = self.save(self.payload("АБВ0-00А"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/profile").json["profile"]["group_name"], A)

    def test_invalid_data(self):
        token = self.token()
        for change in [{"full_name": ""}, {"full_name": 123}, {"email": "not-an-email"},
                       {"full_name": "a" * 121}, {"role": "admin"}]:
            payload = {**self.payload(), **change}
            with self.subTest(change=change):
                response = self.client.put("/api/profile", json=payload,
                                          headers={"X-CSRF-Token": token})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.put("/api/profile", data="text",
                         headers={"X-CSRF-Token": token}).status_code, 415)

    def test_group_case_is_canonicalized(self):
        response = self.save(self.payload(A.lower()))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["profile"]["group_name"], A)

    def test_tampered_cookie_has_no_profile(self):
        self.save()
        cookie = self.client.get_cookie(profile_module.COOKIE_NAME)
        other = self.app.test_client()
        other.set_cookie(profile_module.COOKIE_NAME, "tampered" + cookie.value)
        self.assertFalse(other.get("/api/profile").json["profile"]["full_name"])

    def test_clear_profile(self):
        self.save()
        response = self.client.delete("/api/profile",
                                      headers={"X-CSRF-Token": self.token()})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.get("/api/profile").json["profile"]["full_name"])
        self.assertEqual(self.keeper.execute("SELECT COUNT(*) FROM student_profiles").fetchone()[0], 0)


class AgentProfileTests(unittest.TestCase):
    def setUp(self):
        self.agent = agent_module.Agent()

    def query(self, text, group=A):
        return self.agent.handle(text, default_group=group)

    def chosen(self):
        return self.agent.schedule["params"]["group_name"]

    def test_unrelated_answer_is_not_changed_by_profile(self):
        without_profile = agent_module.Agent()
        without_profile.handle("Как приготовить суп?")
        self.query("Как приготовить суп?")
        self.assertEqual(self.agent.last_result, without_profile.last_result)

    def test_default_group_without_question(self):
        answer = self.query("Расписание на понедельник")
        self.assertEqual(self.chosen(), A)
        self.assertNotIn(agent_module.FIELD_QUESTIONS["group_name"], answer)

    def test_capitalized_generic_schedule(self):
        self.query("Расписание")
        self.assertEqual(self.agent.pending["params"]["group_name"], A)
        self.assertEqual(self.agent.pending["action"], "get_group_schedule")

    def test_explicit_other_group_wins(self):
        self.query(f"Расписание {B} на вторник")
        self.assertEqual(self.chosen(), B)

    def test_unknown_explicit_group_never_falls_back_to_profile(self):
        self.query("Расписание АБВ0-00А на понедельник")
        self.assertEqual(self.chosen(), "АБВ0-00А")
        self.assertEqual(self.agent.last_result["status"], "not_found")

    def test_override_while_answering_date_question(self):
        self.query("Покажи расписание")
        self.query(f"{B} на вторник")
        self.assertEqual(self.chosen(), B)
        self.assertEqual(self.agent.schedule["params"]["weekday"], 2)

    def test_profile_change_while_waiting_for_date(self):
        self.query("Покажи расписание", A)
        self.query("На вторник", B)
        self.assertEqual(self.chosen(), B)

    def test_explicit_context_survives_profile_change(self):
        self.query(f"Расписание {B}")
        self.query("На вторник", A)
        self.assertEqual(self.chosen(), B)

    def test_profile_clear_asks_group_again(self):
        self.query("Расписание на понедельник")
        answer = self.query("А на вторник?", None)
        self.assertIn(agent_module.FIELD_QUESTIONS["group_name"], answer)

    def test_followup_keeps_explicit_group_but_new_request_uses_profile(self):
        self.query(f"Расписание {B} на понедельник")
        self.query("А на вторник?")
        self.assertEqual(self.chosen(), B)
        self.query("Моё расписание на среду")
        self.assertEqual(self.chosen(), A)

    def test_date_only_first_request_uses_profile(self):
        self.query("А на вторник?")
        self.assertEqual(self.chosen(), A)

    def test_teacher_schedule_not_replaced_by_profile(self):
        self.query("Расписание преподавателя Ветрова на понедельник")
        self.assertEqual(self.agent.schedule["action"], "get_teacher_schedule")
        self.assertNotIn("group_name", self.agent.schedule["params"])

    def test_exams_use_profile_and_allow_override(self):
        with patch.object(agent_module, "execute_action", return_value=[]) as execute:
            self.query("Когда экзамены?")
            self.assertEqual(execute.call_args.args[0], "get_exam_schedule")
            self.assertEqual(execute.call_args.kwargs["group_name"], A)
            self.query(f"Когда экзамены {B}?")
            self.assertEqual(execute.call_args.kwargs["group_name"], B)

    def test_without_profile_keeps_existing_group_question(self):
        answer = self.query("Расписание на понедельник", None)
        self.assertIn(agent_module.FIELD_QUESTIONS["group_name"], answer)


class WebWiringTests(unittest.TestCase):
    def test_real_chat_route_reads_server_profile_not_json_hint(self):
        auth_stub = types.ModuleType("auth")
        def setup_auth(app):
            app.secret_key = "test-only-web-secret"
            bp = Blueprint("admin", __name__)
            bp.add_url_rule("/admin/", "dashboard", lambda: "")
            app.register_blueprint(bp)
        auth_stub.setup_auth = setup_auth
        support_stub = types.ModuleType("support_chat")
        support_stub.support_bp = Blueprint("support", __name__)
        support_stub.attach_request_to_student = Mock()
        support_stub.get_session_request = Mock(return_value=None)
        with patched_modules({
            "agent": agent_module, "student_profile": profile_module,
            "auth": auth_stub, "support_chat": support_stub,
            "requests": request_stub, "activity": activity_stub,
        }):
            web = load_module("_profile_test_web", "web_app.py")
        uri = "file:web-profile-tests-" + uuid.uuid4().hex + "?mode=memory&cache=shared"
        with closing(sqlite3.connect(uri, uri=True)):
            web.app.extensions["student_profiles"] = profile_module.ProfileStore(uri)
            web.app.config["TESTING"] = True
            client = web.app.test_client()
            token = client.get("/api/profile").json["csrf_token"]
            saved = client.put("/api/profile",
                json=dict(full_name="Тест Студент", group_name=A),
                headers={"X-CSRF-Token": token})
            self.assertEqual(saved.status_code, 200)
            result = client.post("/api/chat", json={"message": "Расписание на понедельник",
                                                   "group_name": B})
            self.assertEqual(result.status_code, 200)
            agent = next(iter(web.agents.values()))
            self.assertEqual(agent.schedule["params"]["group_name"], A)
            client.post("/api/chat", json={"message": f"Расписание {B} на вторник"})
            self.assertEqual(agent.schedule["params"]["group_name"], B)
            client.post("/api/chat", json={"message": "Моё расписание на среду"})
            self.assertEqual(agent.schedule["params"]["group_name"], A)

            # Invalid payloads do not get through to the bot or a database write.
            self.assertEqual(client.post('/api/chat', data='text').status_code, 415)
            for payload in [[], {}, {'message': 12}, {'message': ''}, {'message': 'x' * 2001}]:
                self.assertEqual(client.post('/api/chat', json=payload).status_code, 400)
            other = web.app.test_client()
            other.post('/api/chat', json={'message': 'Расписание на понедельник'})
            self.assertEqual(list(web.agents.values())[-1].last_result['status'], 'needs_info')

            # Confirmed complaints are linked by the trusted created ID/description,
            # not by the final confirmation message "да".
            created = []
            def register(**kwargs):
                row = dict(id=73, **kwargs)
                created.insert(0, row)
                return 73
            with patch.object(agent_module, 'register_request', side_effect=register), \
                 patch.object(web, 'get_requests', side_effect=lambda **kwargs: created[:1]):
                client.post('/api/chat', json={'message': 'Хочу оставить жалобу'})
                description = 'В аудитории 111 холодно и не закрывается окно'
                client.post('/api/chat', json={'message': description})
                support_stub.attach_request_to_student.assert_not_called()
                reply = client.post('/api/chat', json={'message': 'да'})
                self.assertEqual(reply.json['status'], 'escalated')
                support_stub.attach_request_to_student.assert_called_once_with(73, description)


if __name__ == "__main__":
    unittest.main(verbosity=2)
