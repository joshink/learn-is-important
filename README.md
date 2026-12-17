# learn is important

Your coding agent understands "seperate" and "recieve" just fine, so nobody ever corrects you.

This is a skill for Claude Code. It reads the prompts you typed to Claude Code, Codex and OpenCode and finds the words you get wrong again and again, leaving out one-off typos, tech words and names. Then it builds a page that teaches you those words:

- the tricky letters highlighted
- a memory hook for each word
- a practice mode that says a word and has you type it

## Install

You need Python 3.9 or later. It runs on macOS, Linux and Windows.

```sh
git clone https://github.com/joshink/learn-is-important ~/.claude/skills/learn-is-important
```

In Windows PowerShell, clone it to `$HOME\.claude\skills\learn-is-important`.

## Use

Ask Claude Code "which words do I misspell?" or run `/learn-is-important`. It:

1. scans your prompts
2. picks the words worth learning
3. writes a hook for each word
4. opens the page

Ask again later to refresh the page. Your practice progress is kept.

Everything runs on your computer, and its files live in `~/.claude/learn-is-important`. The page holds words, counts and what Claude wrote for them, never your prompts. It's a single file, so you can send it to someone.

## License

MIT. The word list comes from [SCOWL](http://wordlist.aspell.net) and [cspell-dicts](https://github.com/streetsidesoftware/cspell-dicts); their licenses are in `assets/words-LICENSE.txt`.
