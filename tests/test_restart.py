import copy
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime as RealDateTime
from pathlib import Path
from unittest.mock import PropertyMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class Logger:
    def __init__(self):
        self.infos, self.warnings, self.errors = [], [], []

    def info(self, message): self.infos.append(message)
    def warning(self, message): self.warnings.append(message)
    def error(self, message): self.errors.append(message)


class FakeTask:
    def __init__(self, callback, delay, period=0):
        self.callback = callback
        self.delay = delay
        self.period = period
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


class Scheduler:
    def __init__(self):
        self.tasks = []

    def run_task(self, plugin, callback, delay=0, period=0):
        task = FakeTask(callback, delay, period)
        self.tasks.append(task)
        return task


class Player:
    def __init__(self, xuid, fail=False, is_op=False):
        self.xuid = xuid
        self.fail = fail
        self.is_op = is_op
        self.messages = []
        self.location = None

    def send_toast(self, **kwargs): self.messages.append(kwargs)
    def send_message(self, message): self.messages.append(message)
    def play_sound(self, *_): pass

    def transfer(self, *_):
        if self.fail:
            raise RuntimeError("transfer failed")


class Server:
    def __init__(self):
        self.scheduler = Scheduler()
        self.online_players = []
        self.messages = []
        self.shutdowns = 0

    def broadcast_message(self, text): self.messages.append(text)
    def shutdown(self): self.shutdowns += 1


def configuration():
    from endstone_restart_plugin.utils.config_provider import DEFAULTS
    return copy.deepcopy(DEFAULTS)


class RestartTests(unittest.TestCase):
    def setUp(self):
        from endstone_restart_plugin.utils.base import RestartBase
        self.plugin = RestartBase()
        self.plugin.server = Server()
        self.plugin.logger = Logger()
        self.plugin.initialize_restart(self.plugin, configuration())

    def test_api_version_is_accepted_by_endstone_0_7(self):
        from endstone_restart_plugin.plugin import Restart
        # SUPPORTED_API of Endstone 0.7.x, the release line for Minecraft 1.21.71.
        self.assertIn(Restart.api_version, ("0.5", "0.6", "0.7"))

    def test_command_name_does_not_clash_with_builtin_restart(self):
        from endstone_restart_plugin.plugin import Restart
        # Endstone 0.11.17+ registers its own /restart first and rejects ours.
        self.assertEqual(list(Restart.commands), ["reboot"])
        self.assertEqual(Restart.commands["reboot"]["aliases"], ["restart"])

    def test_packaged_toml_matches_defaults(self):
        import tomllib

        from endstone_restart_plugin.utils.config_provider import DEFAULTS
        with (ROOT / "src/endstone_restart_plugin/config.toml").open("rb") as stream:
            self.assertEqual(tomllib.load(stream), DEFAULTS)

    def test_first_launch_defaults_and_data_folder_json_migration(self):
        from endstone_restart_plugin.utils.config_provider import load_configuration
        with tempfile.TemporaryDirectory() as tmp:
            data_folder = Path(tmp) / "data"
            class FakePlugin:
                logger = Logger()
                def __init__(self): self.data_folder = data_folder
                def save_default_config(self):
                    self.data_folder.mkdir(parents=True, exist_ok=True)
                    target = self.data_folder / "config.toml"
                    if not target.exists():
                        target.write_bytes((ROOT / "src/endstone_restart_plugin/config.toml").read_bytes())
            plugin = FakePlugin()
            loaded = load_configuration(plugin)
            self.assertEqual(loaded, configuration())

            legacy = data_folder / "conf.json"
            legacy.write_text(json.dumps({"messages": {"restart": {"text": "Custom"}}}))
            (data_folder / "config.toml").unlink()
            loaded = load_configuration(plugin)
            self.assertEqual(loaded["messages"]["restart"]["text"], "Custom")
            self.assertEqual(loaded["messages"]["restart"]["count"], 10)
            self.assertTrue(legacy.exists())

    def test_cwd_json_migration_creates_missing_data_folder(self):
        from endstone_restart_plugin.utils.config_provider import load_configuration
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "plugins/configuration/restart/conf.json"
            legacy.parent.mkdir(parents=True)
            legacy.write_text(json.dumps({"hub": {"ip": "legacy.example"}, "sound": None}))
            data_folder = root / "not-created-yet"
            class FakePlugin:
                logger = Logger()
                def __init__(self): self.data_folder = data_folder
                def save_default_config(self):
                    raise AssertionError("must migrate before saving defaults")
            with patch("endstone_restart_plugin.utils.config_provider.Path.cwd", return_value=root):
                loaded = load_configuration(FakePlugin())
            self.assertTrue(data_folder.is_dir())
            self.assertEqual(loaded["hub"]["ip"], "legacy.example")
            self.assertEqual(loaded["sound"], "")
            self.assertEqual(json.loads(legacy.read_text())["hub"]["ip"], "legacy.example")

    def test_invalid_json_migration_does_not_write_config(self):
        from endstone_restart_plugin.utils.config_provider import load_configuration
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_folder = root / "data"
            data_folder.mkdir()
            legacy = data_folder / "conf.json"
            legacy.write_text(json.dumps({"interval": 0}))
            class FakePlugin:
                logger = Logger()
                def __init__(self): self.data_folder = data_folder
                def save_default_config(self):
                    raise AssertionError("invalid legacy config must not get defaults")
            with self.assertRaisesRegex(ValueError, "interval"):
                load_configuration(FakePlugin())
            self.assertFalse((data_folder / "config.toml").exists())

    def test_toml_precedes_broken_legacy_json(self):
        from endstone_restart_plugin.utils.config_provider import load_configuration
        with tempfile.TemporaryDirectory() as tmp:
            data_folder = Path(tmp)
            (data_folder / "config.toml").write_text('interval = 1234\n', encoding="utf-8")
            (data_folder / "conf.json").write_text("{ definitely not JSON", encoding="utf-8")
            class FakePlugin:
                logger = Logger()
                def __init__(self): self.data_folder = data_folder
                def save_default_config(self):
                    raise AssertionError("existing TOML must not be overwritten")
            self.assertEqual(load_configuration(FakePlugin())["interval"], 1234)

    def test_validation_rejects_bad_numeric_types_sections_and_times(self):
        from endstone_restart_plugin.utils.config_provider import validate_config
        cases = [
            (("interval",), True),
            (("interval",), float("inf")),
            (("interval",), float("-inf")),
            (("interval",), float("nan")),
            (("interval",), "7200"),
            (("interval",), 0),
            (("messages", "restart", "count"), True),
            (("messages", "restart", "count"), 1.5),
            (("messages", "restart", "count"), 0),
            (("messages", "restart", "delay"), True),
            (("messages", "restart", "delay"), float("inf")),
            (("messages", "restart", "delay"), float("-inf")),
            (("messages", "restart", "delay"), float("nan")),
            (("messages", "restart", "delay"), "1"),
            (("messages", "restart", "delay"), -0.1),
            (("hub", "port"), True),
            (("hub", "port"), 0),
            (("hub", "port"), 65536),
            (("night", "start"), "24:00"),
            (("night", "end"), "noon"),
            (("messages",), "not a table"),
            (("hub",), []),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                cfg = configuration()
                target = cfg
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    validate_config(cfg)
        cfg = configuration()
        cfg["messages"]["restart"]["delay"] = 0
        cfg["hub"]["port"] = 65535
        self.assertEqual(validate_config(cfg), cfg)

    def test_automatic_ticker_singleton_and_disable_cancels_all(self):
        from endstone.plugin import Plugin

        from endstone_restart_plugin.plugin import Restart
        server = Server()
        logger = Logger()
        plugin = Restart.__new__(Restart)
        with (
            patch.object(Plugin, "on_enable"),
            patch.object(Plugin, "server", new_callable=PropertyMock, return_value=server),
            patch.object(Plugin, "logger", new_callable=PropertyMock, return_value=logger),
            patch("endstone_restart_plugin.plugin.load_configuration", return_value=configuration()),
            patch.object(Restart, "register_command"),
        ):
            Restart.on_enable(plugin)
            ticker = plugin.ticker
            self.assertEqual((ticker.delay, ticker.period), (20, 20))
            ticker.callback()
            ticker.callback()
            self.assertEqual([task for task in server.scheduler.tasks if task.period == 20], [ticker])
            callbacks = []
            plugin._schedule(lambda: callbacks.append("ran"), 10)
            pending = plugin.restart_tasks.copy()
            Restart.on_disable(plugin)
            self.assertTrue(ticker.cancelled)
            self.assertTrue(all(task.cancelled for task in pending))
            for task in pending:
                task.callback()
            self.assertEqual(callbacks, [])

    def test_night_window_uses_exact_fixed_boundaries(self):
        from endstone_restart_plugin.plugin import Restart

        class FrozenDateTime:
            current = None
            @classmethod
            def now(cls): return cls.current
            @classmethod
            def strptime(cls, *args): return RealDateTime.strptime(*args)

        r = types.SimpleNamespace(
            night_start="23:00", night_end="05:00",
            manual_shutdown_started=False, shutdown_initiated=False,
            restart_enabled=True,
        )
        calls = []
        r.run_shutdown_timer = lambda: calls.append(FrozenDateTime.current)
        with patch("endstone_restart_plugin.plugin.datetime", FrozenDateTime):
            for time_value, should_run in (
                ("22:59", True), ("23:00", False),
                ("04:59", False), ("05:00", True),
            ):
                FrozenDateTime.current = RealDateTime.fromisoformat(f"2026-01-01T{time_value}:00")
                before = len(calls)
                Restart.schedule_restart_check(r)
                self.assertEqual(len(calls), before + int(should_run))
        self.assertEqual(
            [value.strftime("%H:%M") for value in calls],
            ["22:59", "05:00"],
        )

    def test_real_command_shared_manual_state_permissions_console_and_votes(self):
        from endstone_restart_plugin.commands import command_restart
        from endstone_restart_plugin.utils.vote import VOTE

        class FakeExecutorPlugin:
            def __init__(self):
                self.manual = 0
                self.manual_calls = 0
                self.manual_shutdown_started = False
                self.vote_voted = "Voted {type}"
                self.server = Server()
            def start_manual_shutdown(self):
                self.manual_calls += 1
                if not self.manual_shutdown_started:
                    self.manual_shutdown_started = True
                    self.manual += 1

        plugin = FakeExecutorPlugin()
        player_type = command_restart.Player
        command_restart.Player = Player
        executor = command_restart.CommadRestart(plugin)
        command = object()
        op = Player("op", is_op=True)
        non_op = Player("not-op")
        try:
            executor.on_command(op, command, ["start"])
            executor.on_command(op, command, ["start"])
            self.assertEqual(plugin.manual, 1)
            self.assertEqual(plugin.manual_calls, 2)
            executor.on_command(non_op, command, ["start"])
            self.assertEqual(plugin.manual, 1)
            self.assertEqual(plugin.manual_calls, 2)
            executor.on_command(object(), command, ["start"])
            self.assertEqual(plugin.manual, 1)
            self.assertEqual(plugin.manual_calls, 3)
            VOTE.update(start=1, data={"yes": [], "no": []})
            executor.on_command(Player("voter"), command, ["yes"])
            self.assertEqual(VOTE["data"]["yes"], ["voter"])
        finally:
            VOTE.update(start=0, data={"yes": [], "no": []})
            command_restart.Player = player_type

    def test_countdown_tasks_and_transfer_failure_still_shutdown(self):
        self.plugin.restart_message_count = 2
        self.plugin.message_delay = 0.5
        self.plugin.start_shutdown()
        tasks = self.plugin.server.scheduler.tasks[:]
        self.assertEqual([task.delay for task in tasks], [0, 10, 20])
        tasks[0].callback()
        tasks[1].callback()
        self.assertEqual(self.plugin.server.messages[-2:], ["Restart!", "Restart!"])
        self.plugin.server.online_players = [Player("broken", fail=True)]
        tasks[2].callback()
        self.assertEqual(self.plugin.server.shutdowns, 1)
        self.assertEqual(len(self.plugin.logger.errors), 1)
        self.assertFalse(self.plugin.restart_tasks)

    def test_repeated_start_does_not_duplicate_countdown_tasks(self):
        self.plugin.start_shutdown()
        task_count = len(self.plugin.server.scheduler.tasks)
        self.plugin.start_shutdown()
        self.assertEqual(len(self.plugin.server.scheduler.tasks), task_count)

    def test_no_majority_postpones_and_manual_start_shares_automatic_state(self):
        from endstone.plugin import Plugin

        from endstone_restart_plugin.plugin import Restart
        from endstone_restart_plugin.utils.vote import VOTE

        server = Server()
        server.online_players = [Player("a"), Player("b"), Player("c")]
        plugin = Restart.__new__(Restart)
        with (
            patch.object(Plugin, "server", new_callable=PropertyMock, return_value=server),
            patch.object(Plugin, "logger", new_callable=PropertyMock, return_value=Logger()),
        ):
            plugin.initialize_restart(plugin, configuration())
            VOTE.update(start=1, data={"yes": [], "no": ["a", "b"]})
            plugin.start_shutdown()
            self.assertFalse(plugin.shutdown_initiated)
            self.assertFalse(plugin.manual_shutdown_started)
            self.assertEqual(server.messages, ["Restart was delayed"])
            self.assertEqual(VOTE, {"start": 0, "data": {"yes": [], "no": []}})
            self.assertEqual(server.scheduler.tasks, [])
            plugin.start_manual_shutdown()
            count = len(server.scheduler.tasks)
            plugin.start_manual_shutdown()
            plugin.schedule_restart_check()
            self.assertTrue(plugin.shutdown_initiated)
            self.assertEqual(len(server.scheduler.tasks), count)

    def test_empty_sound_is_not_played(self):
        self.plugin.server.online_players = [Player("a")]
        self.plugin.send_vote_notification()
        self.assertEqual(self.plugin.server.online_players[0].messages, [])


if __name__ == "__main__":
    unittest.main()
