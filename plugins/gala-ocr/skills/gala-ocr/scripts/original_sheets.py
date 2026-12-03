#!/usr/bin/env python3
"""Print the lane sheets exactly as Meet Manager printed them, from the original (digital) lane-sheet PDF.

Usage: original_sheets.py ORIGINAL.pdf [EVENT [LANE]]

Prints JSON: a list of sheets {page, meetName, meetDate, eventNumber, round, eventDescription, lane, rows}, each row
{heat, swimmerName, age, classification, team, seedTime} with "" where nothing is printed. round is the round in the
printed title: "P" (... Prelims), "F" (... Finals), "S" (a swim-off: event "306S" or ... Swim-off), else "". EVENT may
name the round too ("101P", "306S"). A relay's row has the team as swimmerName and its swimmers in "relay"
({team, letter, legs: [{leg, name, age}]}), from the line Meet Manager prints under it ("1) Doe, John 14 2) ...").
A multi-day meet's header ("Meet - 2026/09/04 to 2026/09/06") gives the first day as meetDate. Field values follow
galaaudit.ocr.OriginalLaneSheets, so they can be copied straight into a lane-sheet cache file.
Needs pdftotext (poppler-utils).
"""
import json
import re
import subprocess
import sys

MEET = re.compile(r"^(.*?) - (\d{4}/\d{2}/\d{2})(?: to \d{4}/\d{2}/\d{2})?$")
EVENT = re.compile(r"^Event (\d+)([A-Z]?) (.*?)(?:\s{2,}Soft Touch \?)?$")
LEGS = re.compile(r"(?:^|\s)([1-4])\)\s*")
ROW = re.compile(r"^Lane (\d+)\s+Heat (\d+)\s*(.*)$")
# "Doe, John 17", with a para sport class "Roe, Sam M SB6 21", and in a mixed event the sex before the age ("Doe,
# John W10"). A long name pushes the team against the age ("Doe, John V W9OLDE-JH"), or the team and seed time onto
# the next line.
TEAM = r"[A-Z0-9]{2,6}-[A-Z]{2}"
SEED_TIME = r"NT|\d{1,2}:\d{2},\d{2}|\d{1,2},\d{2}"
NAME_AGE = re.compile(rf"^(.*?)\s+(?:(S[BM]?\d{{1,2}})\s+)?[MW]?(\d{{1,3}})(?:\s*({TEAM}|[A-Z0-9]{{2,6}}))?$")
NAME_TEAM = re.compile(rf"^(.*?)\s+({TEAM})$")
SEED = re.compile(rf"\s+({SEED_TIME})$")
CONTINUED = re.compile(rf"^({TEAM})?\s*({SEED_TIME})?\s*(?:_{{3,}}.*)?$")
# A relay team with a long name: its letter pushed onto the next line with the seed time ("A   5:50,69 ____"), and
# the name run into the club code ("Curro Aquatics Johannesburg-JHCAJB-JH").
LETTER_SEED = re.compile(rf"^([A-Z])\s+({SEED_TIME})?\s*(?:_{{3,}}.*)?$")
NAME_RUN_TEAM = re.compile(rf"^(.*-[A-Z]{{2}})({TEAM})$")


def page_texts(pdf):
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], check=True, capture_output=True, text=True).stdout
    return text.split("\f")


def row(heat, rest):
    out = {"heat": heat, "swimmerName": "", "age": "", "classification": "", "team": "", "seedTime": ""}
    text = re.sub(r"\s*_{3,}.*$", "", rest.strip())  # the boxes for the times
    if m := SEED.search(text):
        out["seedTime"], text = m.group(1), text[:m.start()]
    if m := NAME_AGE.match(text):
        out["swimmerName"], out["classification"], out["age"] = m.group(1).strip(), m.group(2) or "", m.group(3)
        out["team"] = m.group(4) or ""
    elif m := NAME_TEAM.match(text):
        out["swimmerName"], out["team"] = m.group(1).strip(), m.group(2)
    elif m := NAME_RUN_TEAM.match(text.strip()):
        out["swimmerName"], out["team"] = m.group(1).strip(), m.group(2)
    else:
        out["swimmerName"] = text.strip()
    return out


def round_of(event_letter, description):
    d = description.lower()
    if event_letter == "S" or re.search(r"swim[ -]?off", d):
        return "S"
    return "P" if re.search(r"\bprelims?$", d) else "F" if re.search(r"\bfinals?$", d) else ""


def legs(line):
    """'1) Du Toit, Francois 14 2) Gallant Da Silva, Emma L 3) ...' -> [{leg, name, age}] (an age pushed off by a long
    name is left empty)."""
    parts = LEGS.split(" " + line)
    out = []
    for i in range(1, len(parts) - 1, 2):
        text = parts[i + 1].strip()
        m = re.match(r"^(.*?)\s+(\d{1,3})$", text)
        out.append({"leg": int(parts[i]), "name": (m.group(1) if m else text).strip(), "age": m.group(2) if m else ""})
    return out


def sheets(pdf):
    result = []
    for page_no, text in enumerate(page_texts(pdf), start=1):
        meet_name = meet_date = ""
        current = None
        for line in (l.strip() for l in text.splitlines()):
            if not line:
                continue
            if m := MEET.match(line):
                meet_name, meet_date = m.group(1), m.group(2)
            elif m := EVENT.match(line):
                current = {"page": page_no, "meetName": meet_name, "meetDate": meet_date,
                           "eventNumber": int(m.group(1)), "round": round_of(m.group(2), m.group(3).strip()),
                           "eventDescription": m.group(3).strip(), "lane": 0, "rows": []}
                result.append(current)
            elif current is not None and current["rows"] and line.startswith("1)"):   # a relay's swimmers
                last = current["rows"][-1]
                name = last["swimmerName"]
                letter = name.rsplit(" ", 1)[-1] if " " in name else ""
                last["relay"] = {"team": last["team"].split("-")[0], "letter": letter if len(letter) == 1 else "",
                                 "legs": legs(line)}
            elif current is not None and (m := ROW.match(line)):
                current["lane"] = int(m.group(1))
                current["rows"].append(row(int(m.group(2)), m.group(3)))
            elif (current and current["rows"] and not current["rows"][-1]["seedTime"]
                  and not current["rows"][-1]["age"] and (m := LETTER_SEED.match(line))):   # a relay's letter
                last = current["rows"][-1]
                last["swimmerName"] += " " + m.group(1)
                last["seedTime"] = m.group(2) or ""
            elif (current and current["rows"] and not current["rows"][-1]["team"]
                  and (m := CONTINUED.match(line)) and (m.group(1) or m.group(2))):
                last = current["rows"][-1]
                last["team"], last["seedTime"] = m.group(1) or "", last["seedTime"] or m.group(2) or ""
    fix_relay_letters(result)
    return result


def fix_relay_letters(result):
    """A long relay team name pushes its letter against the club code ("Crusaders Swimming Club-JH ACRSC-JH"): when
    the code is no club's in the print but is one without its first letter, that letter is the team's."""
    clubs = {r["team"] for s in result for r in s["rows"] if r["team"] and "relay" not in r}
    for s in result:
        for r in s["rows"]:
            t = r["team"]
            if "relay" in r and t and t not in clubs and t[1:] in clubs and t[0].isalpha() and t[1:].split("-")[0][:1]:
                r["team"], r["swimmerName"] = t[1:], r["swimmerName"] + " " + t[0]
                r["relay"]["team"], r["relay"]["letter"] = t[1:].split("-")[0], t[0]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    found = sheets(sys.argv[1])
    if len(sys.argv) > 2:
        m = re.fullmatch(r"(\d+)([PFS]?)", sys.argv[2].upper())
        found = [s for s in found if s["eventNumber"] == int(m.group(1)) and (not m.group(2) or s["round"] == m.group(2))]
    if len(sys.argv) > 3:
        found = [s for s in found if s["lane"] == int(sys.argv[3])]
    json.dump(found, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
