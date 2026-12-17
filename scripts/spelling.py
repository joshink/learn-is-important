#!/usr/bin/env python3
"""Find the words you misspell in the prompts you typed to coding agents, and build a page that teaches them.

  spelling.py scan             list likely misspellings in candidates.txt, strongest first
  spelling.py show WORD...     print prompts that use these words
  spelling.py build [--open]   build index.html from lessons.json

Reads Claude Code, Codex and OpenCode prompts. Files go in ~/.claude/spelling-coach; nothing leaves this computer.
"""

import argparse
import collections
import datetime as dt
import glob
import json
import os
import pathlib
import re
import sqlite3
import sys
import webbrowser

CLAUDE = os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"
DIR = os.path.expanduser(os.path.join(CLAUDE, "spelling-coach"))
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_jsonl(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                pass


def history(path):
    for row in read_jsonl(path):
        if "display" in row:
            text = row["display"] or ""
            if not text.startswith(("/", "!")):  # slash commands and shell mode
                yield "Claude Code", text, (row.get("timestamp") or 0) / 1000
        elif "text" in row:
            yield "Codex", row["text"] or "", row.get("ts") or 0


NOT_TYPED = ("isMeta", "isSidechain", "isCompactSummary", "isVisibleInTranscriptOnly")


def transcripts(root):
    # Subagent transcripts sit a level deeper, so this glob skips them.
    for path in glob.glob(os.path.join(root, "*", "*.jsonl")):
        for row in read_jsonl(path):
            if row.get("type") != "user" or any(row.get(flag) for flag in NOT_TYPED):
                continue
            content = (row.get("message") or {}).get("content")
            texts = [content] if isinstance(content, str) else [
                block.get("text") or "" for block in content or []
                if isinstance(block, dict) and block.get("type") == "text"]
            try:
                ts = dt.datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
            except (KeyError, AttributeError, ValueError):
                ts = 0
            for text in texts:
                yield "Claude Code", text, ts


def opencode(path):
    try:
        rows = sqlite3.connect(pathlib.Path(path).as_uri() + "?immutable=1", uri=True).execute(
            "select p.data, p.time_created from part p join message m on m.id = p.message_id"
            " where json_extract(m.data, '$.role') = 'user'").fetchall()
    except sqlite3.Error:
        return
    for data, created in rows:
        try:
            part = json.loads(data)
        except json.JSONDecodeError:
            continue
        if part.get("type") == "text" and not part.get("synthetic"):
            yield "OpenCode", part.get("text") or "", (created or 0) / 1000


SOURCES = [
    (history, os.path.join(CLAUDE, "history.jsonl")),
    (transcripts, os.path.join(CLAUDE, "projects")),
    (history, os.path.join(os.environ.get("CODEX_HOME") or "~/.codex", "history.jsonl")),
    (opencode, os.path.join(os.environ.get("XDG_DATA_HOME") or "~/.local/share", "opencode", "opencode.db")),
]


def prompts():
    """Each distinct prompt as (source, text, timestamp)."""
    seen = set()
    for read, path in SOURCES:
        path = os.path.expanduser(path)
        if os.path.exists(path):
            for source, text, ts in read(path):
                key = " ".join(text.split())
                if key and key not in seen:
                    seen.add(key)
                    yield source, text, ts


NOT_PROSE = [
    re.compile(r"<([A-Za-z][\w-]*)\b[^>]*>.*?</\1\s*>", re.S),  # pastes, other agents' messages
    re.compile(r"</?[A-Za-z][^>]*>"),
    re.compile(r"```.*?(```|$)", re.S),
    re.compile(r"`[^`\n]*`"),
    re.compile(r"\b[a-z][a-z0-9+.-]*://\S+|\bwww\.\S+", re.I),
    re.compile(r"\S+@\S+\.\S+"),
    re.compile(r"\[(?:Pasted text|Image|Request interrupted)[^\]]*\]", re.I),
]
CODE_LINE = re.compile(r"^\s*(\$ |> |at |#include|import |from \S+ import|func |def |class |let |var |const |return |if \(|\}|\{|//|#!)")
LOG_LINE = re.compile(r"^\s*(\[?\d{4}-\d\d-\d\d|\d\d:\d\d:\d\d|[A-Z]+:\s|E\d{4}|Traceback|error:|warning:)", re.I)
NOT_WORD = set("/\\@#$%^&*=_|~<>{}[]0123456789")
WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
CAMEL = re.compile(r"[a-z][A-Z]|[A-Z]{2}[a-z]")


def clean(text):
    """The prose in a prompt, without code, logs, links and pasted blocks."""
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    for pattern in NOT_PROSE:
        text = pattern.sub(" ", text)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or line.startswith("    ") or CODE_LINE.match(line) or LOG_LINE.match(line):
            continue
        symbols = sum(not (ch.isalnum() or ch.isspace() or ch in ".,'\"!?-:;()") for ch in stripped)
        if symbols <= 0.12 * len(stripped):
            lines.append(stripped)
    return "\n".join(lines)


def words(text):
    """Lowercased English-looking words: no identifiers, acronyms, file names or numbers."""
    for raw in text.split():
        if raw.startswith(("-", ".")) or any(ch in NOT_WORD for ch in raw):
            continue
        core = raw.strip(".,;:!?\"'()…*")
        if re.search(r"\w\.\w", core):
            continue
        for word in re.split(r"[-–—]", core):
            word = word.strip("'")
            if (len(word) >= 3 and WORD.fullmatch(word) and not CAMEL.search(word)
                    and not (word.isupper() and len(word) <= 5)):
                yield word.lower()


def usage():
    """When each word was typed ({word: [timestamps]}), prompts per source, and every prompt's timestamp."""
    times = collections.defaultdict(list)
    sources = collections.Counter()
    stamps = []
    for source, text, ts in prompts():
        sources[source] += 1
        if ts:
            stamps.append(ts)
        for word in words(clean(text)):
            times[word].append(ts)
    if not sources:
        sys.exit("No prompts found in ~/.claude, ~/.codex or ~/.local/share/opencode.")
    return times, sources, stamps


def day(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else None


def dictionary():
    """{word: its SCOWL size}, smaller for more common words; None for words never suggested."""
    sizes, size = {}, None
    with open(os.path.join(SKILL, "assets", "words.txt"), encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line.startswith("#"):
                size = int(line[1:]) if line[1:].strip().isdigit() else None
            elif line:
                sizes[line] = size
    return sizes


def shortened(word):
    """The word with up to two letters taken out."""
    one = {word[:i] + word[i + 1:] for i in range(len(word))}
    return {word, *one, *(w[:i] + w[i + 1:] for w in one for i in range(len(w)))}


def misspellings(candidates, sizes):
    """{word: [(suggestion, edits)]} for the candidates that aren't in the word list.

    Suggestions are words within two edits (one for words of four letters or fewer)
    and splits into two common words (eachother).
    """
    wrong = [w for w in candidates if w not in sizes and not (w.endswith("'s") and w[:-2] in sizes)]
    # Two words within two edits of each other still match once up to two letters are taken out of each.
    index = collections.defaultdict(list)
    for word in wrong:
        for form in shortened(word):
            index[form].append(word)
    forms = set(index)
    near = collections.defaultdict(set)
    for option, size in sizes.items():
        if size:
            for form in shortened(option) & forms:
                for word in index[form]:
                    near[word].add(option)
    found = {}
    for word in wrong:
        limit = 1 if len(word) <= 4 else 2
        options = [(option, edits) for option in near[word] if (edits := distance(word, option)) <= limit]
        for i in range(1, len(word)):
            parts = word[:i], word[i:]
            # Sizes up to 35 are everyday words.
            if all((sizes.get(part) or 99) <= 35 and (len(part) > 1 or part in "ai") for part in parts):
                options.append((" ".join(parts), 1))
        found[word] = options
    return found


def distance(a, b):
    """Edit distance, counting a swap of neighbouring letters as one edit."""
    before, previous = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb))
            if before and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                current[j] = min(current[j], before[j - 2] + 1)
        before, previous = previous, current
    return previous[-1]


def meant(word, options, counts, sizes):
    """The word the user meant, and up to three other suggestions they type, most typed first.

    A misspelling keeps its first letter (adress is address, not dress). Then the cheapest
    suggestion wins: each edit costs 1, and each letter added or dropped overall costs half
    an edit more (recieve has all of receive's letters), as does a word the user never types.
    Ties go to the word typed most, then to the more common one.
    """
    def likely(option):
        text, edits = option
        letters = collections.Counter(word)
        letters.subtract(text)
        cost = edits + (sum(map(abs, letters.values())) + (counts[text] == 0)) / 2
        return text[0] == word[0], -cost, counts[text], -(sizes.get(text) or 99)

    if not options:
        return None, []
    right = max(options, key=likely)[0]
    others = sorted((counts[text], text) for text, _ in options if counts[text] and text != right)
    return right, [(text, n) for n, text in reversed(others[-3:])]


KEYS = {ch: (row, col) for row, keys in enumerate(["qwertyuiop", "asdfghjkl", "zxcvbnm"]) for col, ch in enumerate(keys)}
SLIPS = {"transposition", "adjacent_key", "extra_key"}


def adjacent(a, b):
    if a not in KEYS or b not in KEYS:
        return False
    (r1, c1), (r2, c2) = KEYS[a], KEYS[b]
    return abs(r1 - r2) <= 1 and abs(c1 - c2 + (r1 - r2) * 0.5) <= 1  # rows are staggered by half a key


def edit(wrong, right):
    """Name the one edit that turns the right spelling into the wrong one, or 'multi'."""
    if len(wrong) == len(right):
        diffs = [i for i, (a, b) in enumerate(zip(wrong, right)) if a != b]
        if len(diffs) == 1:
            a, b = wrong[diffs[0]], right[diffs[0]]
            return "vowel" if a in "aeiouy" and b in "aeiouy" else "adjacent_key" if adjacent(a, b) else "substitution"
        if len(diffs) == 2 and diffs[1] == diffs[0] + 1 and wrong[diffs[0]] == right[diffs[1]] and wrong[diffs[1]] == right[diffs[0]]:
            return "ie_ei" if right[diffs[0]:diffs[1] + 1] in ("ie", "ei") else "transposition"
    elif abs(len(wrong) - len(right)) == 1:
        longer, shorter = (wrong, right) if len(wrong) > len(right) else (right, wrong)
        for i, ch in enumerate(longer):
            if longer[:i] + longer[i + 1:] == shorter:
                neighbours = longer[max(0, i - 1):i] + longer[i + 1:i + 2]
                if ch in neighbours:
                    return "double_letter"
                if longer is wrong:
                    return "extra_key" if any(adjacent(ch, n) for n in neighbours) else "extra_letter"
                return "dropped_vowel" if ch in "aeiou" else "dropped_letter"
    return "multi"


def scan(args):
    times, sources, _ = usage()
    counts = collections.Counter({word: len(ts) for word, ts in times.items()})
    sizes = dictionary()
    rows = []
    # A word typed wrong only once is as likely a slip as a gap, so only repeats are checked.
    for word, options in misspellings([w for w, n in counts.items() if n >= 2], sizes).items():
        right, others = meant(word, options, counts, sizes)
        compound = bool(right) and " " in right
        right_count = counts[right] if right and not compound else None
        kind = "unknown" if not right else "compound" if compound else edit(word, right)
        days = len({day(t) for t in times[word] if t})
        share = counts[word] / (counts[word] + (right_count or 0))
        # Misses on many days count most; spelling the word right far more often than wrong points to a slip.
        score = days * share ** 0.5 * (0.3 if kind in SLIPS else 0.15 if kind == "unknown" else 1)
        also = ", ".join(f"{w} {n}" for w, n in others)
        rows.append((score, counts[word], f"{word} | {right or '?'} | {counts[word]}/{days}d | "
                                          f"{'-' if right_count is None else right_count} | {kind} | {also}"))
    rows.sort(reverse=True)
    os.makedirs(DIR, exist_ok=True)
    out = os.path.join(DIR, "candidates.txt")
    with open(out, "w", encoding="utf-8") as handle:
        handle.write("word | meant | wrong x / days | right x | edit | other words you type that it could be\n")
        handle.writelines(row[-1] + "\n" for row in rows)
    by_source = ", ".join(f"{name} {n:,}" for name, n in sources.most_common())
    print(f"{sum(sources.values()):,} prompts ({by_source}), {len(counts):,} distinct words.")
    print(f"{len(rows)} candidates, strongest first: {out}")


def show(args):
    wanted = [w.lower() for arg in args.words for w in arg.split(",") if w]
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, wanted)) + r")\b", re.I)
    found = collections.defaultdict(list)
    for _, text, _ in prompts():
        text = clean(text)
        for match in pattern.finditer(text):
            snippets = found[match.group().lower()]
            if len(snippets) < 3:
                snippets.append(text[max(0, match.start() - 60):match.end() + 60].replace("\n", " "))
    for word in wanted:
        print(word)
        for snippet in found[word] or ["(not in your prompts)"]:
            print(f"  …{snippet}…")


def build(args):
    with open(os.path.join(DIR, "lessons.json"), encoding="utf-8") as handle:
        plan = json.load(handle)
    times, sources, stamps = usage()
    problems, notes = [], []

    def evidence(entry):
        """What the logs say about an entry: how often and when each misspelling was typed."""
        word = entry["word"]
        wrong = []
        for spelling in map(str.lower, entry.get("misspellings", [])):
            if spelling in times:
                wrong.append((len(times[spelling]), spelling))
            else:
                notes.append(f"{word}: dropped {spelling}, which isn't in your prompts")
        if not wrong:
            notes.append(f"{word}: left out, none of its misspellings are in your prompts")
            return None
        wrong.sort(reverse=True)
        wrong_times = [t for _, spelling in wrong for t in times[spelling] if t]
        last_wrong = max(wrong_times, default=0)
        right = {word.lower(), *map(str.lower, entry.get("right_forms", []))}
        return {
            "word": word,
            "wrong": [{"spelling": spelling, "count": n} for n, spelling in wrong],
            "wrong_count": sum(n for n, _ in wrong),
            "wrong_days": len({day(t) for t in wrong_times}),
            "last_wrong": day(last_wrong),
            "right_since_last_wrong": sum(t > last_wrong for form in right for t in times.get(form, [])),
        }

    lessons = []
    for entry in plan.get("lessons", []):
        word = entry["word"]
        trap, syllables = entry.get("trap", ""), entry.get("syllables", "")
        if "[" not in trap or re.sub(r"[\[\]]", "", trap).lower() != word.lower():
            problems.append(f"{word}: trap must be the word with the tricky letters in [brackets]")
        if entry.get("sentence", "").count("___") != 1:
            problems.append(f"{word}: sentence needs exactly one ___ where the word goes")
        if not entry.get("hook"):
            problems.append(f"{word}: needs a hook")
        if syllables and re.sub(r"[·\s-]", "", syllables).lower() != re.sub(r"\s", "", word).lower():
            problems.append(f"{word}: syllables {syllables} don't spell the word")
        facts = evidence(entry)
        if facts:
            facts.update({key: entry.get(key, "") for key in ("trap", "hook", "why", "syllables", "sentence")})
            facts["weight"] = facts["wrong_days"] * 3 + facts["wrong_count"]  # missing on many days counts most
            lessons.append(facts)
    slips = []
    for entry in plan.get("slips", []):
        facts = evidence(entry)
        if facts:
            slips.append({"word": facts["word"], "misspellings": [w["spelling"] for w in facts["wrong"]],
                          "wrong_count": facts["wrong_count"]})
    if problems:
        sys.exit("Fix lessons.json, then build again:\n  " + "\n  ".join(problems))

    now = dt.datetime.now()
    data = {
        "stats": {
            "generated": f"{now:%B} {now.day}, {now.year}",
            "prompts": sum(sources.values()),
            "sources": dict(sources.most_common()),
            "first": day(min(stamps, default=0)),
            "last": day(max(stamps, default=0)),
        },
        "lessons": sorted(lessons, key=lambda lesson: -lesson["weight"]),
        "slips": sorted(slips, key=lambda slip: -slip["wrong_count"]),
    }
    with open(os.path.join(SKILL, "assets", "page.html"), encoding="utf-8") as handle:
        page = handle.read()
    out = os.path.join(DIR, "index.html")
    with open(out, "w", encoding="utf-8") as handle:
        handle.write(page.replace("/*DATA*/", "const DATA = " + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";"))
    for note in notes:
        print("note:", note)
    print(f"{len(lessons)} words, {len(slips)} slips: {out}")
    if args.open:
        webbrowser.open(pathlib.Path(out).as_uri())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("scan", help="list likely misspellings").set_defaults(run=scan)
    show_command = commands.add_parser("show", help="print prompts that use these words")
    show_command.add_argument("words", nargs="+")
    show_command.set_defaults(run=show)
    build_command = commands.add_parser("build", help="build the page from lessons.json")
    build_command.add_argument("--open", action="store_true", help="open it in the browser")
    build_command.set_defaults(run=build)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # prompts hold any text; Windows pipes default to cp1252
    args.run(args)


if __name__ == "__main__":
    main()
