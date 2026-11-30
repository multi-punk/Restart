from endstone import Player
from endstone.command import Command, CommandExecutor, CommandSender

from endstone_restart_plugin.utils.vote import VOTE


class CommadRestart(CommandExecutor):
    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin

    def on_command(self, sender: CommandSender, _: Command, args: list[str]) -> bool:
        if not args:
            return False
        action = args[0].lower()
        if action == "start":
            if isinstance(sender, Player) and not sender.is_op:
                return True
            self.plugin.start_manual_shutdown()
            return True
        if action not in ("yes", "no") or not isinstance(sender, Player):
            return False
        self.vote(sender, action)
        return True

    def vote(self, sender: Player, vote_type: str):
        if int(VOTE["start"]) != 1:
            sender.send_message("nope")
            return
        other = "no" if vote_type == "yes" else "yes"
        if sender.xuid in VOTE["data"].get(other, []):
            VOTE["data"][other].remove(sender.xuid)
        if sender.xuid in VOTE["data"].get(vote_type, []):
            return
        VOTE["data"][vote_type].append(sender.xuid)
        sender.send_message(self.plugin.vote_voted.format(type=vote_type))
