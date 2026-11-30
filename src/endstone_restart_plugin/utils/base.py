import math
from datetime import datetime, timedelta

from endstone_restart_plugin.utils.vote import VOTE


class RestartBase:
    def initialize_restart(self, plugin, configuration):
        self.plugin = plugin
        self.configuration = configuration
        self.notify_sound = configuration["sound"]
        self.hub_ip = configuration["hub"]["ip"]
        self.hub_port = configuration["hub"]["port"]
        self.vote_start = configuration["vote"]["start"]
        self.vote_delay = configuration["vote"]["delay"]
        self.vote_voted = configuration["vote"]["voted"]
        self.vote_notification = configuration["vote"]["notification"]
        self.toast_title = configuration["toast"]["title"]
        self.toast_message = configuration["toast"]["message"]
        self.message_delay = configuration["messages"]["restart"]["delay"]
        self.restart_message_text = configuration["messages"]["restart"]["text"]
        self.restart_message_count = configuration["messages"]["restart"]["count"]
        self.shutdown_interval = configuration["interval"]
        self.night_start = configuration["night"]["start"]
        self.night_end = configuration["night"]["end"]
        self.restart_tasks = set()
        self.restart_enabled = True
        self.reset_restart_state()

    def _schedule(self, callback, delay_seconds=0):
        ticks = max(0, math.ceil(delay_seconds * 20))

        def run():
            self.restart_tasks.discard(task)
            if self.restart_enabled:
                callback()

        task = self.plugin.server.scheduler.run_task(self.plugin, run, ticks)
        self.restart_tasks.add(task)
        return task

    def cancel_restart_tasks(self):
        for task in tuple(getattr(self, "restart_tasks", ())):
            try:
                task.cancel()
            except Exception as error:  # noqa: BLE001 - continue cancelling remaining tasks
                self.plugin.logger.error(f"Could not cancel restart task: {type(error).__name__}")
        self.restart_tasks.clear()
        VOTE.update(start=0, data={"yes": [], "no": []})

    def send_notification(self, minutes):
        message = self.toast_message.format(minutes=minutes)
        for player in self.plugin.server.online_players:
            player.send_toast(title=self.toast_title, content=message)

    def send_vote_notification(self):
        server = self.plugin.server
        server.broadcast_message(self.vote_notification)
        if self.notify_sound:
            for player in server.online_players:
                player.play_sound(player.location, self.notify_sound, 1, 1)
        VOTE.update(start=1, data={"yes": [], "no": []})

    def run_shutdown_timer(self):
        now = datetime.now()
        restart_at = self.last_restart + timedelta(seconds=self.shutdown_interval)
        remaining = (restart_at - now).total_seconds()
        if remaining <= 0 and not self.shutdown_initiated:
            self.shutdown_initiated = True
            self.start_shutdown()
        elif remaining <= 60 and not self.vote_started:
            self.vote_started = True
            self.send_vote_notification()
        elif 60 < remaining <= 300 and not self.second_warning_sent:
            self.second_warning_sent = True
            self._schedule(lambda: self.send_notification(5), max(0, remaining - 300))
        elif 300 < remaining <= 600 and not self.first_warning_sent:
            self.first_warning_sent = True
            self._schedule(lambda: self.send_notification(10), max(0, remaining - 600))

    def reset_restart_state(self):
        self.vote_started = False
        self.first_warning_sent = False
        self.second_warning_sent = False
        self.shutdown_initiated = False
        self.manual_shutdown_started = False
        self.last_restart = datetime.now()
        VOTE.update(start=0, data={"yes": [], "no": []})

    def start_shutdown(self):
        if self.manual_shutdown_started:
            return
        self.manual_shutdown_started = True
        self.shutdown_initiated = True
        VOTE.update(start=0, data={"yes": [], "no": []})
        self.plugin.server.broadcast_message(self.vote_start)
        for i in range(self.restart_message_count):
            self._schedule(lambda: self.plugin.server.broadcast_message(self.restart_message_text),
                           i * self.message_delay)
        self._schedule(self.shutdown_server, self.restart_message_count * self.message_delay)

    def shutdown_server(self):
        self.plugin.logger.info("Shutting down the server...")
        for player in tuple(self.plugin.server.online_players):
            try:
                player.transfer(self.hub_ip, self.hub_port)
            except Exception as error:  # noqa: BLE001 - transfer failures must not block shutdown
                self.plugin.logger.error(
                    f"Could not transfer player {getattr(player, 'name', '<unknown>')}: "
                    f"{type(error).__name__}"
                )
        self.plugin.server.shutdown()
