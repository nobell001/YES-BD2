"""Add what is missing to i18n/<lang>/LC_MESSAGES/ok.po from the workbooks here.

The .po files are the truth: new sentences are written there by hand, then
scripts/compile_translations.py makes the .mo.  The workbooks stopped growing
at about 1,350 entries while the catalogs went on to about 2,000, and this
script used to write ja, ko and zh_TW from the workbooks alone, which would
have dropped some 600 translations (2027-01-02).  It now only ADDS: an entry
already in a catalog is never changed or removed.

    python tools/i18n/build_po.py           what would be added
    python tools/i18n/build_po.py --write   add it and compile

Game words come from souseha BD2DB (names.json, terms.md).  A workbook
sentence the tool no longer shows is left out.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SP = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(SP, "..", ".."))
sys.path.insert(0, REPO)
from scripts.compile_translations import read_catalog  # noqa: E402
from src.ui.traditional import to_traditional  # noqa: E402


def read_json(name):
    with open(f"{SP}/{name}.json", encoding="utf-8") as file:
        return json.load(file)


names = read_json("names")
ui_keys = read_json("ui_keys")
extra = read_json("extra")  # {zh: {en,ja,ko}}
TW_TERMS = read_json("tw_terms")  # {cn: tw}


def to_tw(text):
    """The tool's own conversion, but souseha's Traditional names for game terms."""
    table = dict(TW_TERMS)
    for cn, d in names.items():
        if d.get("tw"):
            table[cn] = d["tw"]
    marks = {}
    for i, cn in enumerate(sorted(table, key=len, reverse=True)):
        if cn in text:
            mark = f"{i}"
            text = text.replace(cn, mark)
            marks[mark] = table[cn]
    text = to_traditional(text)
    for mark, tw in marks.items():
        text = text.replace(mark, tw)
    return text


def placeholders(s):
    return sorted(re.findall(r"\{[a-z]+\}", s))


def source_text():
    """Every .py of the tool, to tell a sentence still in use."""
    parts = []
    for folder, _dirs, files in os.walk(f"{REPO}/src"):
        for name in files:
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as file:
                    parts.append(file.read())
    return "\n".join(parts)


def missing_entries(existing, entries):
    """The entries a catalog lacks; what it has stays as it is."""
    found = {}
    for msgid, msgstr in sorted(entries.items()):
        if msgstr and msgid not in existing:
            assert placeholders(msgid) == placeholders(msgstr), (msgid, msgstr)
            found[msgid] = msgstr
    return found


def po_quote(text):
    return json.dumps(text, ensure_ascii=False)


def add_missing(lang, entries, write=False):
    path = f"{REPO}/i18n/{lang}/LC_MESSAGES/ok.po"
    existing = [msgid for msgid in read_catalog(Path(path)) if msgid]
    found = missing_entries(set(existing), entries)
    print(f"{lang}: {len(existing)} entries, {len(found)} to add")
    for msgid, msgstr in found.items():
        print(f"  + {msgid!r} -> {msgstr!r}")
    if not write or not found:
        return found
    with open(path, "a", encoding="utf-8", newline="\n") as file:
        for msgid, msgstr in found.items():
            file.write(f"\nmsgid {po_quote(msgid)}\nmsgstr {po_quote(msgstr)}\n")
    subprocess.run(
        [sys.executable, f"{REPO}/scripts/compile_translations.py", path, path[:-3] + ".mo"],
        check=True,
    )
    return found


def workbook_entries():
    """{catalog: {msgid: msgstr}} from the workbooks, without sentences the
    tool no longer shows."""
    source = source_text()
    sentences = [k for k in ui_keys if k in source]
    extras = {k: d for k, d in extra.items() if k in source}
    result = {}
    for lang, code in (("en", "en_US"), ("ja", "ja_JP"), ("ko", "ko_KR")):
        book = read_json(f"ui_{lang}")["translations"]
        entries = {k: book.get(k, "") for k in sentences}
        entries.update({cn: d[lang] for cn, d in names.items()})
        entries.update({zh: d[lang] for zh, d in extras.items()})
        result[code] = entries
    # 繁中 needs an entry only where the tool's own conversion gets it wrong.
    tw = {}
    for k in sentences + list(names) + list(extras):
        converted = to_tw(k)
        if converted != to_traditional(k):
            tw[k] = converted
    result["zh_TW"] = tw
    return result


def main():
    write = "--write" in sys.argv[1:]
    for code, entries in workbook_entries().items():
        add_missing(code, entries, write)
    if not write:
        print("nothing written; --write adds these")


if __name__ == "__main__":
    main()
