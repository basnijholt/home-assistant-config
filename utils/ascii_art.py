#!/usr/bin/env python3

#      _    ____   ____ ___ ___              _
#     / \  / ___| / ___|_ _|_ _|   __ _ _ __| |_
#    / _ \ \___ \| |    | | | |   / _` | '__| __|
#   / ___ \ ___) | |___ | | | |  | (_| | |  | |_
#  /_/   \_\____/ \____|___|___|  \__,_|_|   \__|
#
# - from github.com/basnijholt/home-assistant-config

# Use manually on http://patorjk.com/software/taag/#p=display&f=Standard&t=input_boolean

"""Refresh the generated ASCII art headers in configuration YAML files."""

from pathlib import Path

import pyfiglet
from _generated_files import (
    HEADER_END,
    HEADER_START,
    read_regular,
    replace_if_changed,
    split_header,
)

for folder in (Path("automations"), Path("includes"), Path(".")):
    if folder.is_symlink():
        continue
    for fname in folder.glob("*.yaml"):
        if fname.is_symlink():
            continue
        previous, original = read_regular(fname)
        try:
            prefix, _, body = split_header(previous)
        except ValueError as exc:
            raise ValueError(f"{fname}: {exc}") from exc
        art = pyfiglet.figlet_format(fname.stem, width=200)
        lines = [("# " + line).rstrip(" ") for line in art.split("\n")]
        replace_if_changed(
            fname,
            prefix + "\n".join([HEADER_START, *lines, HEADER_END, ""]) + body,
            previous,
            original,
        )
