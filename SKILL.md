---
name: spelling-coach
description: Finds the words the user keeps misspelling in the prompts they typed to coding agents (Claude Code, Codex and OpenCode on this computer) and builds a page that teaches them, with the tricky letters highlighted, a memory hook for each word and a practice mode that says each word and has them type it. Use when the user asks which words they misspell or can't spell, wants to work on their spelling, wants a spelling list, quiz or flashcards from their own writing, or asks to refresh their spelling page.
compatibility: Python 3.9 or later, on macOS, Linux or Windows. Nothing else to install.
---

# Spelling coach

Find the words the user doesn't know how to spell, not every typo. Someone who types "seperate" on thirty different days doesn't know the word; someone who now and then types "teh" types fast. Most of the work is telling those apart, and skipping what a spell checker flags that isn't a mistake: tech words, names, shorthand.

Run the script from this skill's folder, with `python3` (`python` on Windows). It keeps its files in `~/.claude/spelling-coach`.

## 1. Scan

```sh
python3 scripts/spelling.py scan
```

It reads only what the user typed (Claude Code's history and session transcripts, Codex's history, OpenCode's database), leaving out code, logs, links, pasted blocks and messages from other agents. Every word typed at least twice is looked up in `assets/words.txt`: about 90,000 English words in American, British, Canadian and Australian spelling, names among them, plus abbreviations and tech words. Each word it lacks gets suggestions: words within two edits, and two words run together. It takes 5 to 15 seconds.

It writes `candidates.txt`, strongest first:

```
word | meant | wrong x / days | right x | edit | other words you type that it could be
seperate | separate | 31/28d | 40 | vowel |
unecessary | unnecessary | 18/17d | 4 | double_letter | necessary 52
```

`meant` is the script's guess at the intended word. `right x` is how often the user typed that word correctly (`-` for two words, like "each other").

## 2. Pick the words

Read the whole file. Most rows are not lessons.

- **Lessons:** real words the user doesn't know how to spell, shown by misses on many days or by rarely typing the word right. Typical: an unstressed vowel (seperate, primative), single or double letters (accomodate, commited, begining), ie or ei (recieve), a letter you can't hear (enviroment), two words run together (eachother).
- **Slips:** words the user knows (`right x` far above `wrong x`) where the edit is a swap, a neighbouring key or an extra keystroke (teh, converstion). Keep up to a dozen of the most repeated for a footnote.
- **Skip the rest:** tech words, products, commands and identifiers (worktree, venv), even when the scan suggests splitting them; names; deliberate shorthand (gonna, pls); rows where you can't tell which word was meant.

When the intended word is unclear (botton could be button or bottom), read the prompts that use it:

```sh
python3 scripts/spelling.py show botton tapp
```

Use them to decide, and keep their text out of the page.

Group a family into one lesson: seperate, seperately and seperator are one lesson on "separate". Aim for the strongest 15 to 40 words, preferring the ones missed on the most days.

## 3. Write lessons.json

Write `~/.claude/spelling-coach/lessons.json`. If it exists, keep its lessons, since practice progress is saved by word: add new words and misspellings, and remove a lesson only if it turns out not to be a spelling problem.

```json
{
  "lessons": [
    {
      "word": "separate",
      "misspellings": ["seperate", "seperately", "seperator"],
      "right_forms": ["separately", "separator"],
      "trap": "sep[a]rate",
      "hook": "There's a rat in sep·a·rate.",
      "why": "The middle vowel is unstressed, so it sounds like \"uh\" and your ear can't tell you it's an a.",
      "syllables": "sep·a·rate",
      "sentence": "Keep the test data ___ from production."
    }
  ],
  "slips": [{"word": "the", "misspellings": ["teh"]}]
}
```

- **misspellings** and **right_forms:** every wrong and right spelling in the family. The page counts them in the prompts.
- **trap:** the word with exactly the letters the user gets wrong in brackets: `sep[a]rate`, `acco[mm]odate`, `be[g]i[nn]ing`, or `each[ ]other` for a missing space.
- **hook:** one memorable line about the trap: a mnemonic, a related word where the letter is easy to hear (definite has finite in it), or a rule that applies. Not generic advice.
- **why** (optional): one sentence on why the word is easy to get wrong.
- **syllables** (optional): split with middle dots.
- **sentence:** one sentence with `___` for the word, about the kind of work the user does. Write it fresh; never copy a prompt.

Write plainly, like a good tutor, without cheerleading.

## 4. Build

```sh
python3 scripts/spelling.py build --open
```

Every number on the page comes from the prompts. The build stops on a malformed trap, hook, sentence or syllables: fix `lessons.json` and build again.

The page is `~/.claude/spelling-coach/index.html`, a single file with no outside assets, so it can be shared as it is. **Practice** says each word and shows its sentence with a blank to type it in; three first-try rights in a row mark a word learned. Progress is saved in the browser, so rebuilding keeps it.

Tell the user how many words made the page, the biggest few with their counts, and that asking again refreshes it without losing progress.

It can't catch wrong words that are real words (its and it's, then and than), and dictated prompts have mishearings rather than misspellings.
