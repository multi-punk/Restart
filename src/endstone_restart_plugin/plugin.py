from datetime import datetime
from typing import ClassVar

from endstone.command import CommandExecutor
from endstone.plugin import Plugin

from endstone_restart_plugin.commands.command_restart import CommadRestart
from endstone_restart_plugin.utils.base import RestartBase
from endstone_restart_plugin.utils.config_provider import load_configuration
from endstone_restart_plugin.utils.vote import VOTE


class Restart(Plugin, RestartBase):
    # Lowest API we support: 1.21.71 servers run Endstone 0.7, which rejects newer
    # values and skips the plugin with all its commands. Newer Endstone accepts 0.7.
    api_version = "0.7"
    commands: ClassVar[dict] = {
        # Endstone 0.11.17+ has its own console-only /restart and refuses a plugin command
        # with that name. The alias keeps /restart working on servers where it is free.
        "reboot": {
            "description": "Запуск рестарта.",
            "usages": ["/reboot (start|yes|no)<name: RestartAction>"],
            "aliases": ["restart"],
            "permissions": ["plugin.command.restart"],
        }
    }
    permissions: ClassVar[dict] = {
        "plugin.command.restart": {
            "description": "Только операторы могут использовать команду /reboot.",
            "default": True,
        }
    }

    def on_enable(self) -> None:
        Plugin.on_enable(self)
        configuration = load_configuration(self)
        self.initialize_restart(self, configuration)
        self.register_command("reboot", CommadRestart(self))
        self.ticker = self.server.scheduler.run_task(self, self.schedule_restart_check, 20, 20)

    def on_disable(self) -> None:
        self.restart_enabled = False
        if hasattr(self, "restart_tasks"):
            self.cancel_restart_tasks()
        ticker = getattr(self, "ticker", None)
        if ticker is not None:
            ticker.cancel()

    def register_command(self, command_name: str, executor: CommandExecutor):
        command = self.get_command(command_name)
        if command:
            command.executor = executor
        else:
            self.logger.warning(f"Command '{command_name}' not found during registration.")

    def schedule_restart_check(self):
        now = datetime.now().time()
        night_start = datetime.strptime(self.night_start, "%H:%M").time()
        night_end = datetime.strptime(self.night_end, "%H:%M").time()
        is_night = (
            night_start < night_end and night_start <= now < night_end
        ) or (
            night_start > night_end and (now >= night_start or now < night_end)
        )
        if self.restart_enabled and not is_night and not self.manual_shutdown_started and not self.shutdown_initiated:
            self.run_shutdown_timer()

    def start_shutdown(self):
        if self.manual_shutdown_started:
            return
        no_votes = {p.xuid for p in self.server.online_players if p.xuid in VOTE["data"]["no"]}
        yes_votes = {p.xuid for p in self.server.online_players if p.xuid in VOTE["data"]["yes"]}
        online = {p.xuid for p in self.server.online_players}
        yes_votes.update(online - yes_votes - no_votes)
        if len(yes_votes) >= len(no_votes):
            RestartBase.start_shutdown(self)
        else:
            self.reset_restart_state()
            self.last_restart = datetime.now()
            self.server.broadcast_message(self.vote_delay)

    def start_manual_shutdown(self):
        if self.manual_shutdown_started:
            return
        self.cancel_restart_tasks()
        self.shutdown_initiated = True
        RestartBase.start_shutdown(self)
