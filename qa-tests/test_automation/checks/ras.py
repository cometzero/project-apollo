# SPDX-License-Identifier: MIT
"""Group ARM RAS CPER output by Linux event identifier."""

import re


def parse_cper(output):
    events = {}
    for event, message in re.findall(r"\{(\d+)\}\[Hardware Error\](.*)", output):
        events.setdefault(event, []).append(message)
    return {event: "\n".join(lines) for event, lines in events.items()}
