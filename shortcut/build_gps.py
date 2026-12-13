#!/usr/bin/env python3
"""Build the "Navigate by GPS" iOS Shortcut: Google Maps link in, Apple Maps directions to exact coordinates out.

Unlike "Open in Apple Maps", this never hands Apple Maps a name or address, only lat,lng, because Apple Maps
often places names and addresses in the wrong spot (much of India, for one).

    link in it?  no  -> the text must itself be coordinates ("13.05, 80.28")
                 yes -> take the first link, as plain text
                        short link (goo.gl)? -> ask Google where it points
                        run the regex rules in gps_rules.json -> coordinates, or a Google lookup URL
                        lookup URL? -> fetch it and read the place's coordinates from the response
    coordinates?  yes -> maps://?daddr=lat,lng&dirflg=d (Apple Maps driving directions)
                  no  -> say so; never fall back to a name search

Usage (macOS): python3 shortcut/build_gps.py   -> writes "site/Navigate by GPS.shortcut" (signed).
"""
import json
import plistlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import (  # noqa: E402  (shares the shortcut file helpers)
    BEGINS_WITH,
    HAS_ANY_VALUE,
    LINK_PATTERN,
    SHORTCUT_INPUT,
    Shortcut,
    text,
    value,
    where_short_links_point,
)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "Navigate by GPS.shortcut"
RULES_FILE = ROOT / "shortcut" / "gps_rules.json"
PLAIN_COORDS = r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$"


def load():
    """gps_rules.json, with each {part} filled in everywhere."""
    data = json.loads(RULES_FILE.read_text())
    parts = data["parts"]

    def expand(pattern):
        while True:
            filled = re.sub(r"\{([a-z_]+)\}", lambda m: parts[m.group(1)], pattern)
            if filled == pattern:
                return pattern
            pattern = filled

    rules = [{**r, "find": expand(r["find"]), "replace": expand(r["replace"])} for r in data["rules"]]
    responses = {
        k: {key: expand(v) for key, v in r.items()} for k, r in data["responses"].items() if k != "about"
    }
    return rules, responses, data["coordinates"]


def replace(s, source, find, to, name):
    return s.add(
        "text.replace",
        name,
        WFInput=text(source),
        WFReplaceTextFind=find,
        WFReplaceTextReplace=to,
        WFReplaceTextRegularExpression=True,
        WFReplaceTextCaseSensitive=False,
    )


def look_up(s, current, response):
    """If `current` is a lookup URL of this kind, fetch it and keep just the coordinates it returns."""
    group = s.if_(current, BEGINS_WITH, response["prefix"])
    fetched = s.add("downloadurl", "Lookup Response", WFURL=text(current), WFHTTPMethod="GET")
    as_text = s.add("gettext", "Lookup Text", WFTextActionText=text(fetched))
    replace(s, as_text, response["find"], response["replace"], "Looked Up Coordinates")
    s.otherwise(group)
    s.add("gettext", "Unchanged", WFTextActionText=text(current))
    return s.end_if(group)


def build():
    rules, responses, coordinates = load()
    s = Shortcut()
    links = s.add("text.match", "Links", WFMatchTextPattern=LINK_PATTERN, text=text(SHORTCUT_INPUT))

    has_link = s.if_(links, HAS_ANY_VALUE)
    first = s.add("getitemfromlist", "First Link", WFItemSpecifier="First Item", WFInput=value(links))
    current = where_short_links_point(s, first)
    for rule in rules:
        current = replace(s, current, rule["find"], rule["replace"], rule["name"])
    current = look_up(s, current, responses["place"])
    current = look_up(s, current, responses["search"])
    s.add("gettext", "From Link", WFTextActionText=text(current))
    s.otherwise(has_link)
    replace(s, SHORTCUT_INPUT, PLAIN_COORDS, "$1,$2", "From Text")
    found = s.end_if(has_link)

    final = s.add("gettext", "Coordinates", WFTextActionText=text(found))
    ok = s.add("text.match", "Valid Coordinates", WFMatchTextPattern=coordinates, text=text(final))
    group = s.if_(ok, HAS_ANY_VALUE)
    url = s.add("gettext", "Apple Maps URL", WFTextActionText=text(final, before="maps://?daddr=", after="&dirflg=d"))
    s.add("openurl", WFInput=value(url))
    s.otherwise(group)
    s.add(
        "alert",
        WFAlertActionTitle="No exact GPS location",
        WFAlertActionMessage=(
            "Couldn't find this place's coordinates, so nothing was opened (a name search in Apple Maps "
            "could land in the wrong spot). Open the exact place in Google Maps and share it again."
        ),
        WFAlertActionCancelButtonShown=False,
    )
    s.end_if(group)

    # Return nothing, or iOS asks whether the shortcut may "output" the link.
    s.add("nothing")

    return {
        "WFWorkflowClientVersion": "2607.0.1",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 463140863, "WFWorkflowIconGlyphNumber": 59769},  # blue map pin
        "WFWorkflowImportQuestions": [],
        "WFWorkflowTypes": ["ActionExtension"],
        "WFWorkflowInputContentItemClasses": ["WFURLContentItem", "WFStringContentItem", "WFSafariWebPageContentItem"],
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowHasShortcutInputVariables": True,
        "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorGetClipboard", "Parameters": {}},
        "WFQuickActionSurfaces": [],
        "WFWorkflowActions": s.actions,
    }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        unsigned = Path(tmp) / OUT.name
        unsigned.write_bytes(plistlib.dumps(build(), fmt=plistlib.FMT_BINARY))
        result = subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned), "--output", str(OUT)],
            capture_output=True,
            text=True,
        )
    if result.returncode != 0:
        sys.exit(f"shortcuts sign failed: {result.stderr.strip()}")
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
