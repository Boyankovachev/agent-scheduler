"""What fires the schedules. systemd today; launchd and Windows would go next to it."""

from .systemd import Systemd

SCHEDULER = Systemd()
