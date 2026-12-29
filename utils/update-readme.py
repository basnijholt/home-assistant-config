#!/usr/bin/env python3

#  _   _ ____  ____    _  _____ _____   ____  _____    _    ____  __  __ _____
# | | | |  _ \|  _ \  / \|_   _| ____| |  _ \| ____|  / \  |  _ \|  \/  | ____|
# | | | | |_) | | | |/ _ \ | | |  _|   | |_) |  _|   / _ \ | | | | |\/| |  _|
# | |_| |  __/| |_| / ___ \| | | |___  |  _ <| |___ / ___ \| |_| | |  | | |___
#  \___/|_|   |____/_/   \_\_| |_____| |_| \_\_____/_/   \_\____/|_|  |_|_____|
#
# - from github.com/basnijholt/home-assistant-config

# The command-line entry point keeps its existing hyphenated filename.
# pylint: disable=invalid-name
"""Update the generated README sections from the repository root."""

import functools
import json
import re
import subprocess
import urllib.parse
from contextlib import suppress
from pathlib import Path

import yaml
from _generated_files import read_regular, replace_if_changed
from _readme_tables import html_table

# pylint: enable=invalid-name

URL = "https://github.com/basnijholt/home-assistant-config/blob/{commit_hash}/{fname}"


@functools.lru_cache
def git_latest_edit_hash(fname):
    """Get the latest commit that changed the file on main."""
    git_output = subprocess.check_output(["git", "rev-list", "-1", "main", str(fname)])
    return git_output.decode("utf-8").replace("\n", "")


def line_number(fname, text, regex_check):
    """Find the first matching line, optionally checking the word boundary."""
    assert isinstance(text, str)
    with fname.open(encoding="utf-8") as source:
        for number, line in enumerate(source, start=1):
            if text in line:
                if regex_check and re.search(rf"\b{text}", line) is None:
                    break
                return number
    raise ValueError(f"Text ({text}) doesn't exist in file {fname}.")


def line_number_icase(fname, text):
    """Find the first matching line without regard to case."""
    assert isinstance(text, str)
    text_lower = text.lower()
    with fname.open(encoding="utf-8") as source:
        for number, line in enumerate(source, start=1):
            if text_lower in line.lower():
                return number
    raise ValueError(f"Text ({text}) doesn't exist in file {fname}.")


def permalink(fname):
    """Link to the file at its latest commit on main."""
    return URL.format(commit_hash=git_latest_edit_hash(fname), fname=fname)


def permalink_automation(fname, automation):
    """Link to the line containing the automation alias."""
    from_line = line_number(fname, automation["alias"], False)
    return permalink(fname) + f"#L{from_line}"


SKIP_LIST = {"switch.turn_on", "switch.turn_off"}


def entity_name_to_friendly(name):
    """Convert the entity name to the corresponding space-separated pattern."""
    return name.replace("_", " ")


def permalink_entity(entity_id, yaml_fname):
    """Link to the entity definition in its YAML file."""
    if entity_id in SKIP_LIST:
        raise ValueError("Incorrectly identified entity which is actually a service.")
    domain, name = entity_id.split(".")
    fname = Path(yaml_fname or f"includes/{domain}s.yaml")
    friendly_name = entity_name_to_friendly(name)
    # Try: key format, unique_id format, then name format (case-insensitive via file search)
    for pattern in [f"{name}:", f"unique_id: {name}", f"name: {friendly_name}"]:
        with suppress(ValueError):
            from_line = line_number_icase(fname, pattern)
            return permalink(fname) + f"#L{from_line}"
    raise ValueError(f"Entity {entity_id} not found in {fname}")


def title_and_summary(automation):
    """Build the category and summary labels from the automation alias."""
    title, summary = automation["alias"].split(": ")
    emoji = get_emoji(title.strip())
    title = f"{title} {emoji}"
    summary = summary[0].upper() + summary[1:]
    return title, summary


def automations_as_dict(fname):
    """Load the automation definitions from a YAML file."""
    with fname.open(encoding="utf-8") as source:
        return yaml.safe_load(source)


def find_inputs(text):
    """Find input helper IDs in the automation text."""
    pattern = "(input_(select|boolean|number|datetime|text)[.][a-z0-9_]+)"
    return {groups[0] for groups in re.findall(pattern, text)}


def find_entities(text, domain):
    """Find entity IDs in the given domain."""
    pattern = f"({domain}[.][a-z0-9_]+)"
    return set(re.findall(pattern, text))


def get_dependencies(automation):
    """Format links to the definitions referenced by the automation."""
    deps = []
    inputs = find_inputs(str(automation))
    for input_entity in sorted(inputs):
        with suppress(ValueError):
            url = permalink_entity(input_entity, None)
            deps.append(f"  - [{input_entity}]({url})")

    for domain, yaml_file in [
        ("script", "scripts.yaml"),
        ("sensor", "includes/sensors.yaml"),
        ("sensor", "includes/templates.yaml"),
        ("binary_sensor", "includes/templates.yaml"),
        ("switch", "includes/templates.yaml"),
        ("shell_command", "includes/shell_commands.yaml"),
        ("group", "includes/groups.yaml"),
        ("plant", "includes/plant.yaml"),
    ]:
        entities = find_entities(str(automation), domain)
        for entity in sorted(entities):
            with suppress(ValueError):
                url = permalink_entity(entity, yaml_file)
                deps.append(f"  - [{entity}]({url})")

    text = "\n".join(deps)
    if deps:
        text = "  *which uses:*\n" + text + "\n"
    return text


def toc_entry(automations):
    """Format a table-of-contents entry for one category."""
    title, _ = title_and_summary(automations[0])
    return f"1. [{title}](#{slugify(title)}) ({len(automations)} automations)"


def get_header(fname, automation):
    """Format the category heading with a link to its file."""
    title, _ = title_and_summary(automation)
    return f"## [{title}]({permalink(fname)})"


def get_automation_line(fname, automation):
    """Format the automation heading with a link to its alias."""
    _, summary = title_and_summary(automation)
    return f"### [{summary}]({permalink_automation(fname, automation)})"


def slugify(text):
    """Convert heading text to an ASCII anchor."""
    slug = text.lower().strip().replace(" ", "-")
    return slug.encode("ascii", "ignore").decode("ascii")


def get_description(automation):
    """Format the optional automation description."""
    if "description" not in automation:
        return ""
    desc = automation["description"]
    return "\n  " + desc + "\n"


def remove_text(content, start, end):
    """Remove the lines between the section markers."""
    do_append = True
    new = []
    for line in content:
        if end in line:
            do_append = not do_append
        if do_append:
            new.append(line)
        if start in line:
            do_append = not do_append
    return new


def get_emoji(title):
    """Return the icon for the automation category."""
    return {
        "Adaptive lighting": "🌄🌇",
        "Alarm clock": "⏰",
        "Apple Watch": "⌚",
        "Arriving": "👞",
        "Bike": "🚲",
        "Climate": "🔥🥶",
        "Control switches": "🎛",
        "Cube": "∛",
        "Doorbell": "🚪🔔",
        "Frontend": "👨‍💻",
        "KEF DSP": "🔈🎛",
        "Leaving": "👞",
        "Light": "💡",
        "Lovelace": "👨‍💻",
        "LSX": "🔈",
        "Mailbox": "📫📣",
        "Media player": "🔈📺",
        "Music": "🎵",
        "Night mode": "🌕🌑",
        "Notifications": "🔔",
        "Plant": "🌱",
        "Rhasspy": "🤖",
        "Security": "👮🚨",
        "System": "🖥",
        "Test": "🧪",
        "Utilities": "🧺👚🍽",
        "Vacation mode": "🏝",
        "Vacuum": "🧹",
        "Work": "💼",
    }[title]


def modify_lines(to_insert, lines, tag):
    """Replace one generated section while retaining its markers."""
    start = f"<!-- start-{tag} -->"
    end = f"<!-- end-{tag} -->"
    new_lines = remove_text(lines, start, end)
    index = next(i for i, line in enumerate(new_lines, start=1) if start in line)
    return new_lines[:index] + [line + "\n" for line in to_insert] + new_lines[index:]


def modify_version(lines):
    """Refresh the README version badge."""
    version = Path(".HA_VERSION").read_text(encoding="utf-8")
    msg = f"Running Home Asssistant-{version} -darkblue"
    url_part = urllib.parse.quote(msg)
    ha_url = f"https://github.com/home-assistant/core/releases/tag/{version}"
    pattern = "[![HA Version]"
    new_lines = []
    for line in lines:
        if line.startswith(pattern):
            line = f"{pattern}(https://img.shields.io/badge/{url_part})]({ha_url})\n"
        new_lines.append(line)
    return new_lines


def get_addons():
    """Get installed add-ons when the supervisor CLI is available."""
    try:
        output = subprocess.check_output(["ha", "addons", "--raw-json"])
    except FileNotFoundError:
        # the 'ha' program isn't available in the host image, I can only
        # run it from the 'SSH & Web Terminal' Add-on.
        return None
    raw = output.decode("utf-8")
    addons = json.loads(raw)["data"]
    installed_addons = addons["addons"]
    return installed_addons


def get_addon_line(addon):
    """Format an add-on entry with its author as a sort key."""
    name = addon["name"]
    url = addon["url"]
    try:
        by = addon["url"].split("github.com/")[1].split("/")[0]
    except IndexError:
        by = "home-assistant.io"
    version = addon["version"]
    return by, f"- [{name}]({url}) version {version} by @{by}"


def get_addon_lines():
    """Format and sort the add-on section when the CLI is available."""
    installed_addons = get_addons()
    if installed_addons is None:
        return None
    addons = {get_addon_line(addon) for addon in installed_addons}
    _, addons = zip(*sorted(addons))
    return addons


def automation_lines():
    """Build the table of contents and automation entries in file order."""
    automation_files = sorted(Path("automations/").glob("*yaml"))

    toc_title = "Automations - Table of Content"
    text = [f"# {toc_title}"]
    total_automations = 0
    for fname in automation_files:
        automations = automations_as_dict(fname)
        if automations is None:
            continue
        total_automations += len(automations)
        text.append(toc_entry(automations))
    text.append("\n")
    text.append(f"⚠️ Total number of automations: **{total_automations}** ⚠️\n")
    back_to_toc = f"[^ toc](#{slugify(toc_title)})"

    for fname in automation_files:
        automations = automations_as_dict(fname)
        if automations is None:
            continue
        text.append(get_header(fname, automations[0]))
        for automation in automations:
            text.append(get_automation_line(fname, automation))
            text.append(get_description(automation))
            text.append(get_dependencies(automation))
        text.append(back_to_toc)
        text.append("\n")
    return text


def main():
    """Regenerate the README, replacing it only when its content changes."""
    text = automation_lines()
    addons = get_addon_lines()
    readme = Path("README.md")
    previous, original = read_regular(readme)
    lines = previous.splitlines(keepends=True)

    lines = modify_version(lines)
    lines = modify_lines(text, lines, "automations")
    lines = modify_lines(html_table.split("\n"), lines, "table")
    if addons is not None:
        # Only works when running from the 'SSH & Web Terminal' Add-on
        lines = modify_lines(addons, lines, "addons")

    replace_if_changed(readme, "".join(lines), previous, original)


if __name__ == "__main__":
    main()
