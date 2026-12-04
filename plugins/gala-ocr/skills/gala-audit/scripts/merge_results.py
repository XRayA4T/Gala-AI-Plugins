#!/usr/bin/env python3
"""Write a Hy-Tek Meet Manager merge results file (.hy3) with the audited results: the final times, splits, backup
times, DQs and no-shows worked out by audit_report.py.

Usage: merge_results.py OCR_DIR GEN7 ENTRIES.hy3 RESULTS.hy3|- OUT.hy3 [--events 1-12] [--hand-times 12] [--fixes FIXES.json] [--tolerance 0.30] [--watches-over-pad]
                        [--codes DQ_CODES.txt] [--age-groups 10U,11,12,13,14,15,16,17O] [--not-entered NOT_ENTERED.json]
                        [--round P|F] [--prelims PRELIMS_MERGE.hy3 ...] [--meet-events MEET_EVENTS.zip|.ev3|.hyv]

Prelims/finals galas (1.7.0): --round P or F writes one round of the events swum as prelims and a final (those with
E2P lines in the entries export); their other events (timed finals) are written as usual. Prelims: each entry gets
an empty E2F line and its prelims result (E2P), placed in the finals' age groups (--age-groups 14-15,16O; impaired
swimmers, D1 column 102 "%", on their own; an age outside the groups counts in the last). A swim-off (E1 event
"306S", which Gen7 times as an extra prelims heat of 306) is written with its own heats. Final: every entry of the
event, the finalists with their final result (E2F, placed in their heat: one heat per age group and one for
multiclass) and everyone with their prelims result (E2P) copied from --prelims (the merge results written for the
event's prelims; give one per event, it is required), so Meet Manager gets everyone who swam the event. The final's
seeding comes from the lane sheets when the entries export has none. Relay teams (F1, with F2 and F3) are written
too, each with its swimmers' D1 lines (leg order) after its C1, as Meet Manager exports them (1.7.4). The course on every result is the meet's (B2 column 99), and the date the day its Gen7 race started.
--meet-events (1.7.2) is Meet Manager's meet events export: each event's own age groups (its sub-events, 101A 14-15,
101B 16 & over) are used to place it, in place of --age-groups (an age outside them counts in the last group), and an
event it marks P is a prelims/finals event even before the entries export has prelims seeding.

--fixes FIXES.json applies fixes made by hand after the audit (the gala audit portal writes them):
{"<event>-<heat>-<lane>": {"time": "1:05.32", "status": "OK|NS|DQ", "code": "BaG", "note": "", "watches": {...},
"swimmer": {...}}}; result fixes override the audited time and status of those swims, and places are worked out
with them; watch and swimmer fixes change the lane sheet first (see audit_report.apply_hand_fixes).
--not-entered NOT_ENTERED.json lists the swims by swimmers not entered in the race: an entry scratched in Meet Manager
that swam, and a swim confirmed by hand for a swimmer with no entry in the event (an entry is added for it). A fix with
status "NS" on such a swim marks it as no swim: a scratched entry then has no result, and no entry is added ("noSwim"
in the list).
GEN7 is the session report PDF or a folder of one session's race-by-race PDFs. For a gala run session by session,
give that session's entries export, merge results export and Gen7 folder; --events limits the file to those events
(by default every event in ENTRIES.hy3).

ENTRIES.hy3 is Meet Manager's meet entries export (the Hfile in "Meet Entries-<meet>.zip"): every swimmer (D1), team
(C1) and entry (E1), with the heat and lane each was seeded in (E2). An export made before seeding (no E2 lines) works
too: each entry is then seeded from the lane sheet it is printed on (same event, matched by name). RESULTS.hy3 is a merge results file Meet Manager
exported for the same meet, or "-" to need only ENTRIES.hy3 (its B1 and B2, with an A1 that says Merge Meet
Results and Meet Manager's result line layout): its header (A1, B1, B2) is copied, with today's date and time in A1, and its result lines
show the layout written here. Every entry gets its C1, D1 and E1 line copied from ENTRIES.hy3 (the E1 with its event marked done, "A" in column
32, where MM writes 1 for seeded and S for scored), then:
- E2: the final time; the pad (TP) time; up to three backup times: the lane sheet (SW) times when the final time comes
  from them or TP was kept in doubt (two SW times in backups 2 and 3, one in backup 3, with PB in backup 1 when there
  is one), otherwise the Gen7 buttons (as Meet Manager writes them for a pad time), or,
  with no PB time, the SW median (thousandths dropped) as backup 1, or, when TP agrees with the SW median but not
  PB, PB as backup 1 and the SW median as backup 2; the heat, lane, place in the heat and place in the swimmer's age group; "A" when the final
  time is not the pad time. A DQ (a slip in OCR_DIR, coded in dq-codes.json) is "Q" with the code in Hy-Tek's form
  (stroke number and letter: BaG -> 2G); a lane sheet no-show is "R"; an entry not seeded in a heat has no result.
- G1: the Gen7 splits before the finish.
Ages are the D1 age; groups default to the CGA's (10 and under, 11 to 16 each, 17 and over).
Lines are 128 characters plus Hy-Tek's two-digit checksum, CRLF ended. Prints what it could not place: a lane sheet
swimmer who doesn't match the seeded entry, a swim with no time anywhere, a lane sheet swimmer with no entry.
"""
import pathlib
import re
import sys
from datetime import datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import audit_report as ar  # noqa: E402
import hy3  # noqa: E402

# Hy-Tek numbers the strokes; a FINA code's group gives the number, its last letter the rest. Misc (GA false start,
# GK did not finish) is 7, as in Meet Manager's own reserved 7P/7Q; no Meet Manager export with one has been seen.
STROKE_NO = {"free": "1", "back": "2", "breast": "3", "fly": "4", "IM": "5", "Relay": "6", "Misc": "7"}


def read(path):
    with open(path, encoding="latin-1", newline="") as f:
        return [ln for ln in f.read().split("\r\n") if ln]


def checksum(line):
    total = sum(ord(c) for c in line[0::2]) + 2 * sum(ord(c) for c in line[1::2])
    v = str(total // 21 + 205)
    return v[-1] + v[-2]


def out_line(line):
    line = line[:128].ljust(128)
    return line + checksum(line)


def relay_ids(f3_lines):
    """The swimmer IDs in a relay's F3 lines, in leg order: 13 characters a swimmer ("M  182De SoF1")."""
    out = []
    for x in f3_lines:
        for k in range(2, len(x.rstrip()) - 1, 13):
            sid = x[k + 1:k + 6].strip()
            if sid and sid not in out:
                out.append(sid)
    return out


def put(line, start, text):
    return line[:start] + text + line[start + len(text):]


def tm(h, width=8):
    return f"{h // 100},{h % 100:02d}".rjust(width) if h else "0,00".rjust(width)


def hy_code(code, codes):
    group = codes.get(code, ("", ""))[1]
    return STROKE_NO.get(group, "") + code[-1] if code and group in STROKE_NO else ""


def age_groups(spec):
    out = []
    for g in spec.split(","):
        m = re.fullmatch(r"(\d+)\s*(?:-\s*(\d+)|([UO+]?))", g.strip())   # 10U, 11, 14-15, 17O (or 16+)
        n = int(m[1])
        out.append((n, int(m[2])) if m[2] else (0, n) if m[3] == "U" else (n, 200) if m[3] in ("O", "+") else (n, n))
    return out


def surname(name):
    return re.sub(r"[^a-z]", "", name.split(",")[0].lower())


def first(d1):
    return re.sub(r"[^a-z]", "", d1[28:48].lower())


def firsts(d1):
    """The swimmer's first name and preferred name (D1 columns 49-68), e.g. a legal first name and a nickname."""
    return {x for x in (first(d1), re.sub(r"[^a-z]", "", d1[48:68].lower())) if x}


def first_full(name):
    """All of a "Surname, First Middle" name's first names, letters only ("Yu Rui Gordon" -> "yuruigordon")."""
    return re.sub(r"[^a-z]", "", name.split(",", 1)[1].lower()) if "," in name else ""


def first_of(name):
    return re.sub(r"[^a-z]", "", (name.split(",", 1) + [""])[1].split()[0].lower()) if "," in name else ""


def ranks(swims, key):
    """Place each swim with a time among those with the same key; ties share a place."""
    groups = {}
    for s in swims:
        if s["time"] and not s["status"]:
            groups.setdefault(key(s), []).append(s)
    for g in groups.values():
        for s in g:
            yield s, 1 + sum(1 for o in g if o["time"] < s["time"])


def main():
    args = sys.argv[1:]
    if len(args) < 5:
        sys.exit(__doc__)
    opt = lambda k, d: args[args.index(k) + 1] if k in args else d  # noqa: E731
    ocr, gen7, entries, template, out = args[:5]
    tol = round(float(opt("--tolerance", "0.30")) * 100)
    codes = ar.load_codes(opt("--codes", ar.DQ_CODES))
    groups = age_groups(opt("--age-groups", "10U,11,12,13,14,15,16,17O"))
    rnd = (opt("--round", "") or "").upper() or None
    mev = hy3.meet_events(opt("--meet-events", None)) if opt("--meet-events", None) else {}
    sheets, slips, etd, races, nprelim = ar.load_round(ocr, gen7, rnd)
    not_entered = []   # --not-entered: swims by swimmers not entered in the race
    if opt("--fixes", None):   # watches accepted or captured by hand, swimmers chosen for written-in names
        ar.apply_hand_fixes(sheets, opt("--fixes", None))
    given = pathlib.Path(ocr) / "dq-codes.json"
    assigned = ar.json.loads(given.read_text(encoding="utf-8")) if given.exists() else {}
    events = ar.parse_events(opt("--events", None))
    ar.HAND_EVENTS.update(ar.parse_events(opt("--hand-times", None)) or [])
    ar.WATCHES_OVER_PAD = "--watches-over-pad" in sys.argv   # the rule before 1.6.13 (see audit_report.py)
    audit = ar.Audit(sheets, slips, etd, races, tol, codes, assigned, events)

    # RESULTS may be "-" (or the entries export itself): the header and the result line's layout are then made from
    # the entries export, so Meet Manager's merge results export isn't needed.
    tpl = read(entries if template == "-" else template)
    # The meet's course is B2 column 99 (L long course, S short course, Y yards): every result is written with it.
    b2 = next((ln for ln in read(entries) if ln.startswith("B2")), "")
    course = b2[98:99] if b2[98:99] in ("L", "S", "Y") else "L"
    base = next((ln for ln in tpl if ln.startswith("E2") and ln[12] == " " and ln[11] == course), None)
    # An entry with no result: no time, no status and heat 0 (a done event's export has the course on it too).
    unseeded = next((ln for ln in tpl if ln.startswith("E2") and ln[3:11].strip() == "0,00" and ln[12] == " "
                     and not ln[20:23].strip("0 ")), None) if base else None
    if base:
        meet_date = base[87:95]
    else:
        # No result line to copy (the entries export, or a merge results export made before any event was swum):
        # the A1 says Merge Meet Results, B1 and B2 are the meet's as they are, and the result line is Meet
        # Manager's layout (every field written below is set for each swim), dated with the meet's start (B1).
        tpl = [put(tpl[0], 2, "04Merge Meet Results     ")] + tpl[1:3]
        meet_date = tpl[1][92:100]
        base = put(put(put(put(" " * 128, 0, "E2F"), 3, tm(0) + "    "), 15, "    0  0  0  0   0  0"), 36,
                   tm(0) + tm(0) + tm(0) + "  0" + tm(0, 10) + "     0,00     " + meet_date)
        base = put(put(base, 99, "0"), 122, "0")

    # The entries file: C1 (team), D1 (swimmer), E1 (entry) and the E2 with the seeded heat and lane; relay teams are
    # F1 (team), F2 (seeded heat and lane) and F3 (its swimmers). A prelims/finals event's entries have an E2P line
    # (prelims seeding) and, once finals are seeded, an E2F; --round picks the line. A swim-off (E1 event "306S") is
    # seeded in its own heats, which follow the event's prelim heats (Gen7 times it as an extra prelims heat).
    swims, c1, d1 = [], None, None
    ent = read(entries)
    d1_by_id, club_of, c1x = {}, {}, ""
    for ln in ent:
        if ln.startswith("C1"):
            c1x = ln[2:7].strip()
        elif ln.startswith("D1"):
            d1_by_id[ln[3:8].strip()] = ln
            club_of[ln[3:8].strip()] = c1x
    pf_events = {hy3.event_of(ln[38:42])[0] for i, ln in enumerate(ent) if ln.startswith(("E1", "F1"))
                 and any(x.startswith(("E2P", "F2P")) for x in ent[i + 1:i + 3])}
    pf_events |= {e for e, v in mev.items() if v["round"] == "P"}   # the meet events export's prelims/finals events
    nprelim_ent = {}
    cur = None
    for ln in ent:
        if ln.startswith("E1"):
            cur = hy3.event_of(ln[38:42])
        elif ln.startswith("E2P") and cur and ln[20:23].strip().isdigit():
            nprelim_ent[cur[0]] = max(nprelim_ent.get(cur[0], 0), int(ln[20:23]))
    for i, ln in enumerate(ent):
        if ln.startswith("C1"):
            c1 = ln
        elif ln.startswith("D1"):
            d1 = ln
        elif ln.startswith(("E1", "F1")):
            relay = ln.startswith("F1")
            ev, off = hy3.event_of(ln[38:42])
            follow = []
            for x in ent[i + 1:]:
                if not x.startswith(("E2", "F2", "F3", "G1")):
                    break
                follow.append(x)
            res_lines = [x for x in follow if x.startswith(("E2", "F2"))]
            if rnd and off:
                if rnd == "F":
                    continue   # a swim-off belongs to the prelims
                seed = res_lines[0] if res_lines else ""
            elif rnd and ev in pf_events:
                seed = next((x for x in res_lines if x[2:3] == rnd), "")
            else:
                seed = res_lines[0] if res_lines else ""
            heat = int(seed[20:23] or 0) if seed[20:23].strip() else 0
            lane = int(seed[23:26] or 0) if seed[23:26].strip() else 0
            if off and heat:
                heat += max(nprelim.get(ev, 0), nprelim_ent.get(ev, 0))
            swims.append({"c1": c1, "d1": None if relay else d1, "e1": ln, "event": ev, "heat": heat, "lane": lane,
                          "age": -1 if relay else int(d1[96:99]), "time": 0, "status": "", "problems": [],
                          "relay": relay, "swimOff": off, "f3": [x for x in follow if x.startswith("F3")],
                          "nprelim": max(nprelim.get(ev, 0), nprelim_ent.get(ev, 0)),
                          "e2": {x[2:3]: x for x in res_lines}})
    # The final of a prelims/finals event is written with every swimmer's prelims result too (Meet Manager's E2P line,
    # from --prelims: the merge results written for the event's prelims), so the finals file has everyone who swam
    # the event: finalists with both rounds, the others with their prelims result and an empty E2F.
    prelims = {}
    prelims_files = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "--prelims"]   # one per event, or more
    for pf_file in prelims_files if rnd == "F" else []:
        cur = None
        for ln in read(pf_file):
            if ln.startswith(("E1", "F1")):
                cur = (ln[2:8].strip(), ln[38:42].strip())
            elif ln.startswith(("E2P", "F2P")) and cur:
                prelims[cur] = ln[:128]
    if rnd == "F" and events and any(e in pf_events for e in events) and not opt("--prelims", None):
        sys.exit("The final of a prelims/finals event needs --prelims PRELIMS_MERGE.hy3 (the merge results written "
                 "for its prelims), so every swimmer's prelims result goes in the file too")

    all_swims = swims
    if events:
        swims = [s for s in swims if s["event"] in events]

    problems, used = [], set()
    # An entries export made before the session was seeded (no E2 lines, so no heats or lanes): seed each entry
    # from the lane sheets, which are printed with the heat and lane of every swimmer. A sheet row is matched to an
    # entry in the same event by surname and first name, else by surname alone when only one entry has it.
    no_seed = [s for s in swims if not s["heat"]]
    if no_seed:
        taken = {(s["event"], s["heat"], s["lane"]) for s in swims if s["heat"]}
        placed, unmatched = 0, []
        for (e, ln), sheet in sorted(sheets.items()):
            if events and e not in events:
                continue
            for h, row in enumerate(sheet["rows"], start=1):
                name = row["swimmerName"]
                if not name or (e, h, ln) in taken:
                    continue
                pool = [s for s in no_seed if s["event"] == e and not s["heat"] and not s.get("relay")
                        and surname(s["d1"][8:28]) == surname(name)]
                cand = [s for s in pool if first_full(name) in firsts(s["d1"])] or \
                    [s for s in pool if first_of(name) in firsts(s["d1"])] or (pool if len(pool) == 1 else [])
                if len(cand) == 1:
                    cand[0]["heat"], cand[0]["lane"] = h, ln
                    taken.add((e, h, ln))
                    placed += 1
                elif row["status"] in ("SWAM", "DISQUALIFIED") or row["handTimes"]:
                    unmatched.append(f"E{e} H{h} L{ln} {name}")
        print(f"The entries file has no seeding for {len(no_seed)} entries: {placed} seeded from the lane sheets")
        for u in unmatched:
            problems.append(f"{u}: no entry matches the lane sheet's swimmer, so it couldn't be seeded")
    # A lane sheet swimmer other than the one seeded there: if they have an entry in the event, the swim is theirs.
    for s in swims:
        if not s["heat"] or s.get("relay"):
            continue
        sheet = sheets.get((s["event"], s["lane"]))
        row = sheet["rows"][s["heat"] - 1] if sheet and s["heat"] <= len(sheet["rows"]) else None
        if not row or not row["swimmerName"] or surname(row["swimmerName"]) == surname(s["d1"][8:28]):
            continue
        swap = [o for o in swims if o["event"] == s["event"] and not o.get("relay") and surname(o["d1"][8:28]) == surname(row["swimmerName"])
                and first_of(row["swimmerName"]) in firsts(o["d1"])]
        if len(swap) == 1:
            o = swap[0]
            o["heat"], o["lane"], s["heat"], s["lane"] = s["heat"], s["lane"], 0, 0
            problems.append(f"E{o['event']} H{o['heat']} L{o['lane']}: the lane sheet has a different swimmer from "
                            f"the one seeded; the swim is given to the lane sheet's swimmer (also entered in the "
                            f"event), and the seeded swimmer has no result")
    # A relay team changed after the entries export (a relay amendment): the scanned lane sheet, reprinted with the new
    # team, names other swimmers than the entries' F3. Its legs win when each one is a swimmer of the team's club in
    # the entries (surname and first or preferred name, one match only); otherwise the entries' legs are kept.
    for s in swims:
        if not s.get("relay") or not s["heat"]:
            continue
        sheet = sheets.get((s["event"], s["lane"]))
        row = sheet["rows"][s["heat"] - 1] if sheet and s["heat"] <= len(sheet["rows"]) else None
        legs = sorted(((row or {}).get("relay") or {}).get("legs") or [], key=lambda x: x.get("leg") or 0)
        if len(legs) != 4:
            continue
        club = s["e1"][2:7].strip()
        ids = []
        for leg in legs:
            name = leg.get("name") or ""
            m = [i for i, d in d1_by_id.items() if club_of.get(i) == club and surname(d[8:28]) == surname(name)
                 and first_of(name) in firsts(d)]
            ids.append(m[0] if len(m) == 1 else None)
        old = relay_ids(s["f3"])
        who = f"E{s['event']} H{s['heat']} L{s['lane']} {club} {s['e1'][7:8].strip()}".rstrip()
        if None in ids:
            if [surname(x.get("name") or "") for x in legs] != [surname(d1_by_id[i][8:28]) for i in old if i in d1_by_id]:
                problems.append(f"{who}: the lane sheet's relay swimmers differ from the entries, but not all are the "
                                f"club's swimmers in the entries; the entries' team is written")
            continue
        if ids == old:
            continue
        cells = "".join(f"{d1_by_id[i][2]}{i:>5}{d1_by_id[i][8:13]}F{k}" for k, i in enumerate(ids, 1))
        s["f3"] = [put("F3" + cells, 0, "F3")]
        problems.append(f"{who}: relay team from the lane sheet (amended after the entries export): "
                        + ", ".join(d1_by_id[i][8:28].strip() for i in ids))
    # Swims confirmed by hand for a swimmer ("swimmer": {"id"}, "add": true in --fixes): the swim at that event, heat
    # and lane is that swimmer's. Their entry in the event takes it; with no entry, one is added (their C1 and D1, and
    # an E1 made from another entry in the event with their ID and no seed time).
    for k, f in sorted((ar.json.loads(pathlib.Path(opt("--fixes", None)).read_text(encoding="utf-8")) if opt("--fixes", None) else {}).items()):
        m = re.fullmatch(r"(\d+)-(\d+)-(\d+)", k)
        sw = f.get("swimmer") if isinstance(f, dict) else None
        if not m or not isinstance(sw, dict) or not sw.get("id") or not f.get("add"):
            continue
        e, h, ln = (int(x) for x in m.groups())
        if events and e not in events:
            continue
        who = f"E{e} H{h} L{ln}"
        sid = sw["id"].strip()
        mine = next((o for o in swims if o["event"] == e and o["e1"][2:8].strip() == sid), None)
        there = next((o for o in swims if (o["event"], o["heat"], o["lane"]) == (e, h, ln)), None)
        if mine is not None and mine is there:
            continue
        if there is not None:
            there["heat"] = there["lane"] = 0
            problems.append(f"{who}: the swim was confirmed for {sw.get('name') or sid}; the entry seeded there has no result")
        if mine is None and (f.get("status") or "").upper() == "NS":   # marked as no swim: no entry is added
            not_entered.append({"event": e, "heat": h, "lane": ln, "kind": "added", "noSwim": True,
                                "name": sw.get("name") or sid, "text": f"{sw.get('name') or sid} has no entry in event {e}"})
            continue
        if mine is None:
            c1 = d1 = own = c1_cur = None
            for line in ent:
                if line.startswith("C1"):
                    c1_cur = line
                elif line.startswith("D1"):
                    if line[2:8].strip() == sid:
                        c1, d1 = c1_cur, line
                elif line.startswith("E1") and line[2:8].strip() == sid and own is None:
                    own = line
            tpl_e1 = next((o["e1"] for o in swims if o["event"] == e), None)
            if not d1 or not tpl_e1:
                problems.append(f"{who}: {sw.get('name') or sid} is not in the entries file; enter the swim in Meet Manager")
                continue
            e1 = tpl_e1[:2] + (own[2:15] if own else (d1[2:8] + d1[8:13].ljust(5) + "XX")) + tpl_e1[15:]
            e1 = put(put(e1, 42, "    0,00"), 51, "    0,00")
            mine = {"c1": c1, "d1": d1, "e1": e1, "event": e, "heat": 0, "lane": 0, "age": int(d1[96:99] or 0),
                    "time": 0, "status": "", "problems": []}
            swims.append(mine)
            problems.append(f"{who}: {sw.get('name') or sid} had no entry in event {e}; an entry was added for the "
                            f"confirmed swim (check it in Meet Manager after the import)")
            not_entered.append({"event": e, "heat": h, "lane": ln, "kind": "added", "noSwim": False,
                                "name": sw.get("name") or sid,
                                "text": f"{sw.get('name') or sid} has no entry in event {e}: an entry was added for the swim"})
        mine["heat"], mine["lane"] = h, ln
        problems = [p for p in problems if not (p.startswith(who + " ") and "couldn't be seeded" in p)]

    # A swim that counts for another event ("swimsEvent": N in --fixes, e.g. a swimmer swimming their 200 breast in
    # the 200 free's heat): the swimmer's entry in event N takes the swim (its heat and lane, timed in that race),
    # and their entry in the race's own event has no result. It is written with the race's event.
    for k, f in sorted((ar.json.loads(pathlib.Path(opt("--fixes", None)).read_text(encoding="utf-8")) if opt("--fixes", None) else {}).items()):
        m = re.fullmatch(r"(\d+)-(\d+)-(\d+)", k)
        if not m or not isinstance(f, dict) or not str(f.get("swimsEvent") or "").isdigit():
            continue
        e, h, ln = (int(x) for x in m.groups())
        other = int(f["swimsEvent"])
        if events and e not in events and other not in events:
            continue
        src = next((s for s in all_swims if (s["event"], s["heat"], s["lane"]) == (e, h, ln)), None)
        who_id = (f.get("swimmer") or {}).get("id") if isinstance(f.get("swimmer"), dict) else None
        sid = src["d1"][2:8] if src and src["d1"] else None
        target = next((s for s in all_swims if s["event"] == other and s["d1"]
                       and (s["d1"][2:8] == sid or (who_id and s["d1"][2:8].replace(" ", "") == who_id.replace(" ", "")))), None)
        who = f"E{e} H{h} L{ln}"
        if not target:
            problems.append(f"{who}: counts for event {other}, but the swimmer has no entry in event {other}; not moved")
            continue
        if src and src is not target:
            src["heat"], src["lane"] = 0, 0
        target["heat"], target["lane"], target["src"] = h, ln, (e, h, ln)
        if target not in swims:
            swims.append(target)
        problems.append(f"{who}: swum for event {other} (the swimmer's entry there takes it); "
                        f"their event {e} entry has no result")

    for s in swims:
        if not s["heat"]:
            continue
        key = s.get("src") or (s["event"], s["heat"], s["lane"])
        used.add(key)
        res = audit.lane_result(*key)
        row = res["row"]
        who = f"E{s['event']} H{s['heat']} L{s['lane']}"
        if row and row["swimmerName"] and s["d1"] and surname(row["swimmerName"]) != surname(s["d1"][8:28]):
            problems.append(f"{who}: the lane sheet swimmer doesn't match the seeded entry; entry kept, check it")
        s["res"] = res
        dq = [sl for sl in slips if (sl["eventNumber"], sl["heat"], sl["lane"]) == key]
        if res["ns"] or (row and row["status"] == "NO_SHOW" and res["final"] is None):
            s["status"] = "R"
        elif res["final"] is None:
            s["status"] = "R"
            problems.append(f"{who}: no time anywhere and not marked N/S on the lane sheet; written as a no-show")
        else:
            s["time"] = res["final"]
            if dq:
                code = next((assigned.get(sl["_file"], {}).get("code") for sl in dq
                             if assigned.get(sl["_file"], {}).get("code")), "")
                s["status"], s["dq"] = "Q", hy_code(code, codes)
                if not s["dq"]:
                    problems.append(f"{who}: DQ with no code that maps to Hy-Tek ({code or 'none'})")

    # Lane sheet swimmers with no seeded entry.
    for (e, ln), sheet in sorted(sheets.items()):
        if events and e not in events:
            continue
        for h, row in enumerate(sheet["rows"], start=1):
            if row["status"] in ("SWAM", "DISQUALIFIED") and row["handTimes"] and (e, h, ln) not in used:
                problems.append(f"E{e} H{h} L{ln}: swam on the lane sheet but has no seeded entry; not in the file")

    # Fixes made by hand (e.g. in the gala audit portal): {"E-H-L": {"time", "status", "code", "note"}}. They override
    # what the audit worked out for that swim: status "NS" a no-show, "DQ" a DQ with "code" (FINA style), "OK" a swim;
    # "time" (m:ss.hh) the final time. Places are worked out after them.
    if opt("--fixes", None):
        given = ar.json.loads(pathlib.Path(opt("--fixes", None)).read_text(encoding="utf-8"))
        by_swim = {(s["event"], s["heat"], s["lane"]): s for s in swims if s["heat"]}
        applied = 0
        for k, f in sorted(given.items()):
            m = re.fullmatch(r"(\d+)-(\d+)-(\d+)", k)
            if not m or not isinstance(f, dict) or not (f.get("status") or f.get("time")):
                continue   # a lane sheet fix only (watches, swimmer): already applied to the transcriptions
            key = tuple(int(x) for x in m.groups())
            if events and key[0] not in events:
                continue
            who = f"E{key[0]} H{key[1]} L{key[2]}"
            s = by_swim.get(key)
            if s is None:
                problems.append(f"{who}: a fix was given but there is no seeded entry in that heat and lane; not applied")
                continue
            status, t = (f.get("status") or "").upper(), (f.get("time") or "").strip()
            v = ar.hundredths(t) if t else None
            if t and v is None:
                problems.append(f"{who}: the fixed time {t!r} isn't a time (m:ss.hh); not applied")
                continue
            if status == "NS":
                s["status"], s["time"] = "R", 0
                s.pop("dq", None)
            else:
                if v is not None:
                    s["time"] = v
                if status == "DQ":
                    s["status"], s["dq"] = "Q", hy_code(f.get("code") or "", codes)
                    if not s["dq"]:
                        problems.append(f"{who}: fixed as a DQ with no code that maps to Hy-Tek ({f.get('code') or 'none'})")
                elif status == "OK" or (v is not None and s["status"] == "R"):
                    s["status"] = ""
                    s.pop("dq", None)
            applied += 1
        print(f"Applied {applied} result fix{'es' if applied != 1 else ''} (time, no-show, DQ) from {opt('--fixes', None)}")

    def group(s):
        # In prelims Meet Manager places impaired swimmers (D1 column 102 "%") on their own, as they swim their
        # own (multiclass) final.
        if rnd == "P" and s["d1"] and s["d1"][101:102] == "%":
            return "multiclass"
        own = mev.get(s["event"], {}).get("groups")   # the event's own age groups (meet events export)
        gs = own or groups
        g = next((i for i, (lo, hi) in enumerate(gs) if lo <= s["age"] <= hi), -1)
        if g < 0 and (rnd or own) and gs and s["age"] >= 0:   # an age outside the groups counts in the last, as in Meet Manager
            g = len(gs) - 1
        return g

    for s, p in ranks(swims, lambda s: (s["event"], group(s), bool(s.get("swimOff")))):
        s["place"] = p
    for s, p in ranks(swims, lambda s: (s["event"], s["heat"])):
        s["heatPlace"] = p
    for s in swims:
        # A final of a prelims/finals event is swum as one heat per age group (and one for multiclass), and a
        # swim-off on its own: the place is the place in the heat.
        if s.get("swimOff") or (rnd == "F" and s["event"] in pf_events):
            s["place"] = s.get("heatPlace", 0)
    # The day the swims were swum (the start of their Gen7 races), else the meet's first day.
    sdate = session_date([s["res"]["race"] for s in swims if s.get("res") and s["res"].get("race")]) or meet_date

    def empty_line():
        e2 = unseeded
        if not e2:
            e2 = put(put(put(base, 3, tm(0)), 12, "   "), 20, f"{0:3d}{0:3d}{0:3d}{0:4d}")
            for k in range(3):
                e2 = put(e2, 36 + 8 * k, tm(0))
            e2 = put(put(e2, 63, tm(0, 10)), 95, " ")
        return put(put(put(e2, 87, sdate), 11, course), 99, "0")

    lines = [out_line(stamp(tpl[0]))] + [out_line(ln) for ln in tpl[1:3]]
    for s in sorted(swims, key=lambda s: (s["event"], bool(s.get("swimOff")))):
        relay = bool(s.get("relay"))
        tag = "F2" if relay else "E2"
        # E1 column 32 is the event's status in Meet Manager: 1 seeded, S scored, A done. Every event is done.
        # A relay team is written as Meet Manager exports it: the team's swimmers (D1, in leg order, from the entries
        # file) between its C1 and F1, so the import has their names, not just the IDs in F3.
        legs = [d1_by_id[x] for x in relay_ids(s.get("f3", [])) if x in d1_by_id] if relay else [s["d1"]]
        lines += [out_line(s["c1"])] + [out_line(x) for x in legs] + [out_line(put(s["e1"], 31, "A"))]
        # In a done event Meet Manager writes the course on every result, and a 0 in column 100.
        # An entry scratched in Meet Manager (E1 column 80 "Y") that didn't swim gets no result, as Meet Manager has
        # it, not a no-show; one that swam keeps its result (the audit lists it to check the scratch).
        scratched = s["e1"][79:80] == "Y"
        name = (s["d1"][8:28].strip() + ", " + (s["d1"][48:68].strip() or s["d1"][28:48].strip())) if s["d1"] \
            else s["e1"][2:8].strip()
        if scratched and s["heat"] and s.get("res") and s["res"]["final"] is not None:   # swam, though scratched
            not_entered.append({"event": s["event"], "heat": s["heat"], "lane": s["lane"], "kind": "scratched",
                                "noSwim": s["status"] == "R", "name": name,
                                "text": "Scratched in Meet Manager but swam"})
        if scratched and s["heat"] and s["status"] == "R":
            problems.append(f"E{s['event']} H{s['heat']} L{s['lane']}: scratched in the entries and didn't swim; "
                            f"written with no result")
        elif scratched and s["heat"] and s["time"]:
            problems.append(f"E{s['event']} H{s['heat']} L{s['lane']}: scratched in the entries but swam; result kept")
        splits = []
        if not s["heat"] or (scratched and s["status"] == "R"):
            e2 = empty_line()
        else:
            res = s["res"]
            # A swim-off is written in its own heats (Meet Manager's event "306S", heat 1 ...).
            heat = s["heat"] - s.get("nprelim", 0) if s.get("swimOff") else s["heat"]
            e2 = put(base, 3, tm(s["time"]))
            e2 = put(e2, 11, course)
            e2 = put(e2, 12, (s["status"] + s.get("dq", "")).ljust(3))
            e2 = put(e2, 20, f"{heat:3d}{s['lane']:3d}{s.get('heatPlace', 0):3d}{s.get('place', 0):4d}")
            # The SW times go in only when the final time comes from them, or TP was kept in doubt; otherwise the Gen7
            # buttons, as Meet Manager writes them for a pad time.
            from_tp = res["tp"] is not None and res["final"] == res["tp"] and not res["swOverride"]
            use_sw = res["sw"] and (not from_tp or res["swDoubt"])
            backups = button_times(res)
            if use_sw:
                # The SW times fill the last backups (two SW times in backups 2 and 3, one in backup 3), so it is plain
                # which backups are watches; PB, when there is one, goes in backup 1.
                sw = [v for _, v, _ in res["sw"]][:3]
                backups = [int(res["pb"] or 0)] * (len(sw) < 3) + [0] * (len(sw) == 1) + sw
            # TP with no PB time to back it: the SW median goes in as backup 1.
            if res["swBackup"]:
                backups = [int(res["median"])]
            # TP backed by the SW median but not PB: PB as backup 1, the SW median as backup 2.
            elif res["swBackup2"]:
                backups = [res["pb"], int(res["median"])]
            for k in range(3):
                e2 = put(e2, 36 + 8 * k, tm(backups[k] if k < len(backups) else 0))
            # A pad time less than half the final time is a stray touch, which Meet Manager drops.
            tp = res["tp"] if res["tp"] and s["time"] and res["tp"] * 2 >= s["time"] else 0
            e2 = put(e2, 63, tm(tp, 10))
            e2 = put(e2, 87, sdate)
            e2 = put(e2, 99, "0")
            e2 = put(e2, 95, "A" if s["time"] and s["time"] != res["tp"] and s["status"] != "R" else " ")
            if s["status"] == "R":
                for k in range(3):
                    e2 = put(e2, 36 + 8 * k, tm(0))
                e2 = put(e2, 63, tm(0, 10))
            splits = [out_line(g) for g in split_lines(res, s["event"], audit, s["status"] == "R")]
        # The round: P for the prelims of a prelims/finals event, F otherwise (finals, timed finals, swim-offs).
        pf = s["event"] in pf_events and not s.get("swimOff")
        rc = "P" if rnd == "P" and pf else "F"
        if rc == "P":   # before the final Meet Manager writes an empty E2F line ahead of the prelims result
            lines.append(out_line(put(empty_line(), 0, tag + "F")))
        if relay:   # a relay's result (F2) has its date in columns 103-110 and nothing in 88-102
            e2 = put(put(e2, 87, " " * 15), 102, e2[87:95])
        lines.append(out_line(put(e2, 0, tag + rc)))
        lines += [out_line(x) for x in s.get("f3", [])]
        lines += splits
        if rnd == "F" and pf:   # the swimmer's prelims result, so the file has both rounds
            key = (s["e1"][2:8].strip(), s["e1"][38:42].strip())
            got = prelims.get(key)
            if got is None:
                got = s["e2"].get("P")
                if got:
                    problems.append(f"E{s['event']} {name}: no prelims result in the --prelims file; the entries "
                                    f"export's prelims line is written instead")
            if got:
                lines.append(out_line(put(got, 0, tag + "P")))
    pathlib.Path(out).write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))
    def shown(s):   # a scratched entry that didn't swim is written with no result, like one not seeded
        return "-" if not s["heat"] or (s["e1"][79:80] == "Y" and s["status"] == "R") else s["status"]
    counts = {k: sum(1 for s in swims if shown(s) == k) for k in ("", "Q", "R", "-")}
    print(f"Wrote {out}: {len(swims)} entries, {counts['']} with a time, {counts['Q']} DQ, {counts['R']} no-show, "
          f"{counts['-']} with no result (not seeded, or scratched and not swum)")
    for p in problems:
        print(p)
    if opt("--not-entered", None):
        pathlib.Path(opt("--not-entered", None)).write_text(
            ar.json.dumps(sorted(not_entered, key=lambda x: (x["event"], x["heat"], x["lane"])), indent=1), encoding="utf-8")


def stamp(a1):
    """The template's A1 line with now as the file's date and time."""
    m = re.search(r"\d{8} +\d{1,2}:\d{2} [AP]M", a1)  # Meet Manager pads a one-digit hour: "11062026  5:25 PM"
    now = datetime.now()
    text = f"{now:%m%d%Y} {now.strftime('%I:%M %p').lstrip('0').rjust(len(m[0]) - 9)}"
    return a1[:m.start()] + text.ljust(len(m[0])) + a1[m.end():]


def session_date(races):
    """The day most of these Gen7 races started, as MMDDYYYY ("Saturday, 21 November 2026 15:25:33"), or None."""
    days = []
    for r in races:
        try:
            days.append(datetime.strptime(" ".join((r.get("startTime") or "").split(",", 1)[-1].split()[:3]),
                                          "%d %B %Y").strftime("%m%d%Y"))
        except ValueError:
            pass
    return max(set(days), key=days.count) if days else None


def button_times(res):
    gl = res["race"] and next((ln for ln in res["race"]["lanes"] if ln["lane"] == res["lane"]), None)
    return [ar.hundredths(gl[k]) for k in ("buttonA", "buttonB", "buttonC") if gl and ar.hundredths(gl[k])]


def split_lines(res, event, audit, no_show):
    """Every split before the finish, as Meet Manager writes them: 0,00 where there is none."""
    race = res["race"]
    gl = race and not no_show and next((ln for ln in race["lanes"] if ln["lane"] == res["lane"]), None)
    dist = ar.distance(race["eventDescription"] if race else audit.events.get(event, "")) or 0
    last = max([max(dist // 100, 1)] + [sp["row"] for ln in (race["lanes"] if race else []) for sp in ln["splits"]])
    times = {sp["row"]: ar.hundredths(sp["time"]) for sp in (gl["splits"] if gl else [])}
    cells = [f"F{row:2d}{tm(times.get(row) or 0)}" for row in range(1, last)]
    return ["G1" + "".join(cells[i:i + 10]) for i in range(0, len(cells), 10)]


if __name__ == "__main__":
    main()
