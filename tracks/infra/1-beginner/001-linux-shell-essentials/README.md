# 001 · Linux shell essentials

> Track: `infra` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
When production breaks, you're often on a box (or in a container) with a shell, a log file and no dashboard. Being able to answer *"which IP is hammering us?"* or *"what's slow?"* in one pipeline, in 30 seconds, is incident-response muscle memory, and incidents are exactly where you can't wait for an AI to guess at your system.

## Core concepts (8–10 min)

**The Unix philosophy.** Small tools that each do one thing, joined with pipes `|`. Each tool reads text on stdin and writes text to stdout.

| Tool | Use |
|---|---|
| `wc -l` | count lines |
| `grep PATTERN` | keep matching lines (`-v` to invert, `-c` to count) |
| `awk '{print $1}'` | split a line on whitespace, print fields; `$NF` = last field |
| `awk '$9 >= 500'` | filter rows by a condition on a field |
| `sort` | `-n` numeric, `-r` reverse, `-k2,2` sort by field 2 |
| `uniq -c` | count *adjacent* duplicates, so always `sort` first |
| `head -3` / `tail -f` | first 3 lines / follow a growing file |

**The classic "top N" pipeline:**

```bash
awk '{print $1}' access.log | sort | uniq -c | sort -nr | head -3
#   97 10.0.0.1
#   73 10.0.0.2
#   55 10.0.0.3
```

**Fields in this log** (split on spaces):

```
10.0.0.2 - - [06/Nov/2026:09:00:06 +0000] "POST /login HTTP/1.1" 200 6191 0.329
$1       $2 $3 $4                   $5     $6     $7     $8        $9  $10  $11 (= $NF)
```

**Safer scripts.** Start bash scripts with `set -euo pipefail`: stop on errors (`-e`), on unset variables (`-u`), and when any command in a pipe fails (`pipefail`).

**Exit codes.** `0` means success, anything else is failure. `check.sh` relies on this; so does every CI system.

## Hands-on (10–15 min)
Complete `exercise/logstats.sh` so that `./exercise/logstats.sh access.log` prints exactly:

```
total_requests <N>
errors_5xx <N>
top_ips
  <ip> <count>
  <ip> <count>
  <ip> <count>
slowest_path <path> <seconds>
```

```bash
cd tracks/infra/1-beginner/001-linux-shell-essentials
./exercise/logstats.sh access.log    # see your output
./check.sh                           # compare with expected.txt
```

Done = `PASS`. Use `expected.txt` to check your format, but compute every number from the log.

## Check yourself
1. Why does `uniq -c` need `sort` before it?
2. How would you watch 5xx errors live as they're written to the log?
3. What does `set -o pipefail` change for `cat missing.log | wc -l`?

<details>
<summary>Answers</summary>

1. `uniq` only collapses *adjacent* duplicate lines, so identical IPs must be grouped together first.
2. `tail -f access.log | awk '$9 >= 500'`
3. Without it, the pipeline's exit code is `wc`'s (0, success, it printed "0"). With it, the pipeline fails because `cat` failed, so the script stops instead of reporting a misleading zero.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (pipes and redirection, grep, awk, sort and uniq, strict mode, exit codes), each with a drill
- [The Art of Command Line](https://github.com/jlevy/the-art-of-command-line)
- [GNU awk user guide](https://www.gnu.org/software/gawk/manual/gawk.html)

## Next
→ [002 · Docker: your first image](../002-docker-your-first-image/)
