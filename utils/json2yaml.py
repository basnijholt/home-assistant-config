#!/usr/bin/env python3

#       _ ____   ___  _   _   _         __   __ _    __  __ _
#      | / ___| / _ \| \ | | | |_ ___   \ \ / // \  |  \/  | |
#   _  | \___ \| | | |  \| | | __/ _ \   \ V // _ \ | |\/| | |
#  | |_| |___) | |_| | |\  | | || (_) |   | |/ ___ \| |  | | |___
#   \___/|____/ \___/|_| \_|  \__\___/    |_/_/   \_\_|  |_|_____|
#
# - from github.com/basnijholt/home-assistant-config

"""Export a Lovelace JSON configuration to YAML."""

import argparse
import fcntl
import json
import os
from pathlib import Path

import yaml
from _generated_files import read_regular, replace_if_changed, split_header

p = argparse.ArgumentParser()
p.add_argument("json_fname", type=Path)
p.add_argument("yaml_fname", type=Path)
args = p.parse_args()

# Lovelace is exported to the config root, the same directory chores locks.
lock = os.open(args.yaml_fname.parent, os.O_RDONLY | os.O_DIRECTORY)
try:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Config directory is locked by another writer") from None

    with args.json_fname.open(encoding="utf-8") as f:
        info = json.load(f)["data"]["config"]
    try:
        previous, original = read_regular(args.yaml_fname)
    except FileNotFoundError:
        previous, original = "", None
    _, header, _ = split_header(previous)
    content = "---\n" + header + yaml.dump(info, allow_unicode=True)
    replace_if_changed(args.yaml_fname, content, previous, original)
finally:
    os.close(lock)
