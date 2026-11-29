from steam_tracker.config import DiscordNotifierConfig, TelegramNotifierConfig, TrackerConfig
from steam_tracker.database import Database
from steam_tracker.engine import Tracker
from steam_tracker.notifiers import DiscordNotifier, Notification, TelegramNotifier

from .fakes import A, FakeClock, FakeSteam, summary


class Post:
    def __init__(self):
        self.sent = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.sent.append((url, json))

        class R:
            status_code = 204
            text = ""

        return R()


def test_discord_and_telegram_payloads():
    n = Notification(title="Started playing", description="Rust <beta>", subject="a_b*c", url="https://x.y/z?a=1&b=2")
    session = Post()
    DiscordNotifier(DiscordNotifierConfig(webhook_url="https://discord/hook")).send(session, n)
    TelegramNotifier(TelegramNotifierConfig(bot_token="T", chat_id="@c")).send(session, n)
    discord = session.sent[0][1]["embeds"][0]
    assert discord["description"] == "**a\\_b\\*c** · Rust <beta>"
    telegram = session.sent[1][1]
    assert telegram["parse_mode"] == "HTML"
    assert "<b>a_b*c</b> · Rust &lt;beta&gt;" in telegram["text"]
    assert "a=1&amp;b=2" in telegram["text"]


class Collector:
    enabled = True

    def __init__(self):
        self.items = []

    def dispatch(self, n):
        self.items.append(n)


def test_only_meaningful_status_changes_notify(tmp_path):
    config = TrackerConfig(api_key="x" * 32, target_users=[A], deep_refresh_minutes=0)
    db = Database(tmp_path / "n.db").connect()
    steam, clock, notifier = FakeSteam(), FakeClock(), Collector()
    tracker = Tracker(config, db, steam, notifier=notifier, clock=clock)
    for state in (1, 3, 4, 1, 0):  # online -> away -> snooze -> online -> offline
        steam.set(summary(A, state=state))
        tracker.poll()
        clock.advance(30)
    texts = [n.description for n in notifier.items]
    assert texts == ["Online → Offline"]
    db.close()
