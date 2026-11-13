# 001 · Deep dive: Linux shell essentials

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small extension of `exercise/logstats.sh`. `./check.sh` must still print `PASS`, and each drill gives a command and the answer to compare with.

Contents:
1. [Pipes, streams and redirection](#1-pipes-streams-and-redirection)
2. [grep and regular expressions](#2-grep-and-regular-expressions)
3. [awk: fields, filters and arrays](#3-awk-fields-filters-and-arrays)
4. [sort, uniq and the top-N pipeline](#4-sort-uniq-and-the-top-n-pipeline)
5. [Safer scripts: strict mode and quoting](#5-safer-scripts-strict-mode-and-quoting)
6. [Exit codes](#6-exit-codes)

---

## 1. Pipes, streams and redirection

### Three streams
Every process starts with three open file descriptors:

| fd | Name | Default | Used for |
|---|---|---|---|
| 0 | stdin | keyboard / pipe | input data |
| 1 | stdout | terminal / pipe | results |
| 2 | stderr | terminal | errors, progress, warnings |

A pipe `a | b` connects `a`'s stdout to `b`'s stdin. stderr is *not* piped, so error messages still reach your terminal while the data flows on. That is why scripts should print errors to stderr (`echo "bad input" >&2`): they stay out of the data that a caller pipes or diffs.

### Redirection cheat sheet
```bash
cmd > out.txt          # stdout to a file (truncate)
cmd >> out.txt         # append
cmd 2> err.txt         # stderr to a file
cmd > all.txt 2>&1     # both, in this order: first point 1 at the file, then 2 at 1
cmd 2>&1 | less        # both into a pipe
cmd < in.txt           # file as stdin
cmd > /dev/null        # discard
```

Order matters: `cmd 2>&1 > file` sends stderr to the *terminal* (where stdout pointed at the time) and only stdout to the file.

### `wc -l < file` vs `wc -l file`
With a filename, `wc` prints `400 access.log`. With `<`, the shell opens the file and `wc` sees only a stream, so it prints just `400`. The solution's `total_requests` line relies on this to avoid a second `awk` or `cut`.

### Process substitution
`check.sh` compares outputs with `diff <(bash logstats.sh access.log) expected.txt`. `<(cmd)` runs `cmd` and gives the other program a path (like `/dev/fd/63`) to read its output from. It lets you diff two commands without temp files:

```bash
diff <(sort a.txt) <(sort b.txt)
```

It is a bash feature, not POSIX `sh`, which is one reason the scripts start with `#!/usr/bin/env bash`.

### A stream can be read only once
A file can be read as often as you like. A pipe cannot: once `wc` has consumed stdin, there is nothing left for `awk`. `logstats.sh` reads the log four times, so it needs a real file. The usual fix is to copy stdin to a temp file and delete it on exit:

```bash
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT   # runs however the script ends
cat > "$tmp"
```

### Following a live file
`tail -f` follows a file descriptor; if the log is rotated (renamed and recreated), it keeps reading the old file. `tail -F` re-opens by name, which is what you want for rotated logs. Inside a pipe after `tail -f`, add `--line-buffered` to `grep`, or output can sit in a buffer for a long time:

```bash
tail -F access.log | grep --line-buffered '" 5[0-9][0-9] '
```

**Drill:** make `logstats.sh` accept `-` as the file name, meaning "read the log from stdin". Copy stdin into a `mktemp` file with a `trap` that removes it, then point `log` at it. Check: `cat access.log | ./exercise/logstats.sh - | diff - expected.txt` prints nothing, `./check.sh` still passes, and no temp file is left behind.

---

## 2. grep and regular expressions

### Flags worth memorising
| Flag | Meaning |
|---|---|
| `-c` | count matching lines |
| `-v` | invert: keep non-matching lines |
| `-i` | case-insensitive |
| `-E` | extended regex (`+`, `?`, `{n}`, `|`, `()` without backslashes) |
| `-F` | fixed string, no regex at all (faster, and `.` means a literal dot) |
| `-o` | print only the matched part, one per line |
| `-n` | prefix line numbers |
| `-r` | search a directory tree |
| `-A 3` / `-B 3` / `-C 3` | context lines after / before / around a match |
| `-q` | print nothing; just set the exit code (for `if`) |

### Anchor your patterns
A loose pattern matches things you didn't mean. In this log:

```bash
grep -c '404' access.log     # 20  (one line is a 200 with a byte count of 4049)
grep -c ' 404 ' access.log   # 19  (the status field, surrounded by spaces)
```

The status code always follows the closing quote of the request, so `'" 404 '` is tighter still. Anchor on structure: quotes, spaces, `^` (line start), `$` (line end).

### Basic vs extended regex
In plain `grep` (BRE), `+`, `?`, `|`, `{}` and `()` are literal unless backslashed. With `-E` (ERE) they are operators. Prefer `-E`; it reads like regexes elsewhere.

```bash
grep -cE '" 4[0-9]{2} ' access.log            # 19: any 4xx
grep -cE '"(GET|POST) /api/' access.log        # requests to the API
grep -oE '"[A-Z]+ ' access.log | sort | uniq -c # count methods
```

`\d` is not part of POSIX regex. Use `[0-9]`. (GNU grep has `-P` for Perl regexes, but it isn't available everywhere, including the BSD grep on macOS.)

### grep or awk?
`grep` matches text anywhere on the line. `awk '$9 >= 500'` compares a *field* as a *number*. When the question is about a specific column, awk is more precise: it can't be fooled by a `500` in the byte count.

### grep in scripts
`grep` exits `0` if something matched, `1` if nothing matched, `2` on error. That's handy for `if grep -q ...; then`, but it means a perfectly valid "zero matches" stops a `set -e` script. Section 5 shows the fix.

**Drill:** without changing the script's normal output, add a mode: when called as `./exercise/logstats.sh access.log 4xx`, print only `errors_4xx N`, computed with a single anchored `grep -cE`. Expected: `errors_4xx 19`. Then check that `grep -c '404' access.log` (20) and your answer for 404s only (19) differ, and find the line that causes the difference with `grep '404' access.log | grep -v '" 404 '`.

---

## 3. awk: fields, filters and arrays

### The model
An awk program is a list of `pattern { action }` rules, run for every input line. A missing pattern matches every line; a missing action prints the line.

```awk
BEGIN { ... }          # once, before the first line
$9 >= 500 { n++ }      # for each line where field 9 is >= 500
END   { print n+0 }    # once, after the last line
```

`n+0` prints `0` instead of an empty string when nothing matched, because an unset variable is both `""` and `0`.

### Built-in variables
| Variable | Meaning |
|---|---|
| `$0` | the whole line |
| `$1 … $NF` | fields; `NF` is the number of fields, `$NF` the last one |
| `NR` | line number (across all files) |
| `FS` / `-F` | input field separator (default: runs of spaces and tabs) |
| `OFS` | output separator, used between `print a, b` arguments |

`awk -F: '{print $1}' /etc/passwd` splits on colons. For CSV with quoted commas, awk is the wrong tool; use a real parser.

### Numbers vs strings
Fields that look like numbers compare numerically: `$9 >= 500` is a numeric test. Compare against a string constant and you get string comparison: `$9 >= "500"` compares character by character. Force a number with `$9+0` if in doubt.

### Associative arrays: group-by in one pass
awk arrays are keyed by strings, so "count per key" or "sum per key" is one line:

```bash
# requests per status class
awk '{ c[substr($9, 1, 1) "xx"]++ } END { for (k in c) print k, c[k] }' access.log | sort
# 2xx 307
# 3xx 24
# 4xx 19
# 5xx 50
```

`for (k in c)` visits keys in an unspecified order, so pipe through `sort` when order matters.

### printf
`print` is quick; `printf` controls format. Note there's no automatic newline:

```bash
awk '{ s += $NF } END { printf "avg %.3f\n", s / NR }' access.log
```

### Which awk do you have?
On Debian and Ubuntu, `awk` is often `mawk`; on macOS it's the BSD "one true awk"; elsewhere it's GNU `gawk`. Stick to POSIX awk features. GNU-only extras such as `asort()` or `PROCINFO["sorted_in"]` break on the others. Check with `awk --version` (mawk accepts `-W version`).

**Drill:** add a `paths` mode: `./exercise/logstats.sh access.log paths` prints `PATH AVG_SECONDS COUNT` for every path, average with 3 decimals, slowest first, using one awk program with two arrays and a `sort`. Expected first and last lines: `/api/report 1.700 53` and `/api/orders/42 0.179 54`. `./check.sh` must still pass.

---

## 4. sort, uniq and the top-N pipeline

### Sort keys
`sort` compares whole lines as text by default. Keys narrow and type the comparison:

| Option | Meaning |
|---|---|
| `-n` | numeric |
| `-r` | reverse |
| `-k2,2` | key is field 2 *only* (`-k2` alone means "from field 2 to end of line") |
| `-k1,1nr` | per-key options: field 1, numeric, reversed |
| `-t,` | field separator (default: blank-to-non-blank transitions) |
| `-u` | drop duplicate lines (like `sort | uniq`) |
| `-V` | "version" sort: `10.0.0.9` before `10.0.0.10` |
| `-s` | stable: keep input order for equal keys |

### Ties are a correctness question
"Top 3 IPs" is only well-defined if you say how to break ties. The lesson asks for count descending, then IP ascending:

```bash
awk '{print $1}' access.log | sort | uniq -c | sort -k1,1nr -k2,2 | head -5
#      97 10.0.0.1
#      73 10.0.0.2
#      55 10.0.0.3
#      30 10.0.0.4   <- tie
#      30 10.0.0.5   <- tie
```

With `-k1,1nr` alone, GNU sort falls back to comparing the whole line for equal keys (unless you pass `-s`), so you get *an* order, but not one you chose on purpose.

"IP ascending" is also ambiguous. Text order puts `10.0.0.10` before `10.0.0.9`; `-V` (GNU and recent BSD sort) orders by numeric parts. For real IP sorting, `sort -t. -k1,1n -k2,2n -k3,3n -k4,4n` works everywhere.

### Locale changes the order
GNU sort follows your locale's collation rules, which can ignore punctuation and mix upper and lower case. The same script can sort differently on two machines. For byte-wise, predictable (and faster) sorting:

```bash
LC_ALL=C sort file
```

### uniq
`uniq` only collapses *adjacent* duplicates, so it almost always follows `sort`. Useful flags: `-c` (count), `-d` (only duplicated lines), `-u` (only unique lines). The count is padded with spaces, which is why the solution reformats it with a final `awk`.

### Percentiles with sort
Averages hide the slow tail. A nearest-rank p95 is "sort the values, take the one at position ceil(0.95 × N)":

```bash
awk '{print $NF}' access.log | sort -n \
  | awk '{ v[NR] = $1 } END { i = int(NR * 0.95); if (i < NR * 0.95) i++; print v[i] }'
# 2.246
```

### Big files
GNU `sort` spills to temp files when input doesn't fit in memory, so it handles files larger than RAM. `-S 50%` gives it more buffer, `--parallel=4` more threads, `-T /bigdisk` another temp dir.

**Drill:** add a `status` mode that prints `STATUS COUNT` for every status code, most frequent first, ties by status ascending. Expected first lines: `200 286`, `500 30`, `304 24`. Then add a `p95` mode printing `p95 2.246`. `./check.sh` must still pass.

---

## 5. Safer scripts: strict mode and quoting

### What `set -euo pipefail` really does
| Option | Effect | Blind spot |
|---|---|---|
| `-e` | exit when a command fails | ignored in `if`/`while` conditions, left of `&&`/`||`, and inside functions called from those places |
| `-u` | error on unset variables | `${var:-default}` is still fine |
| `-o pipefail` | a pipeline fails if *any* part fails | some failures are harmless (see SIGPIPE below) |

### Gotcha 1: failures inside `$(...)` as an argument
```bash
set -euo pipefail
echo "count $(grep -c zzz access.log)"   # grep exits 1, yet this prints "count 0" and continues
n=$(grep -c zzz access.log)              # here the script exits: an assignment keeps the exit code
```

`set -e` sees only the exit code of `echo`, which succeeded. The solution's `echo "total_requests $(wc -l < "$log")"` has this blind spot: with a missing file it prints `total_requests ` and carries on until a later pipeline fails. Assign to a variable first if a failure must stop the script.

### Gotcha 2: "no match" is not an error
`grep -c` prints `0` *and* exits `1` when nothing matches. Under `set -e` that kills the script. Make your intent explicit:

```bash
n=$(grep -c ' 599 ' "$log" || true)   # zero matches is a valid answer
```

### Gotcha 3: SIGPIPE under pipefail
```bash
set -o pipefail
yes | head -1; echo $?    # prints y, then 141
```

`head` exits after one line; `yes` is killed by SIGPIPE (128 + 13 = 141) and pipefail reports that. With big inputs the same can happen to `sort ... | head -3`. If you see a mysterious 141, this is it.

### Gotcha 4: functions in conditions
```bash
f() { false; echo "still here"; }
f || echo "failed"     # prints "still here": -e is off inside f
```

### Quoting
Unquoted `$var` is split on whitespace and expanded as a glob. Always quote: `"$log"`, `"$@"`. The cost of a missing quote is a script that works until someone's file is called `my log.txt`.

```bash
rm $file      # file="a b"  -> removes "a" and "b"
rm "$file"    # removes "a b"
```

Use `[[ ... ]]` in bash rather than `[ ... ]`: it doesn't word-split, and supports `==` patterns and `=~` regexes.

### Lint it
[ShellCheck](https://www.shellcheck.net/) catches unquoted variables, useless `cat`s, `$?` misuse and dozens of other bugs. Many teams run it in CI on every `.sh` file.

**Drill:** run your script on an empty file: `: > /tmp/empty.log && ./exercise/logstats.sh /tmp/empty.log; echo "rc=$?"`. Decide what the right output is (zeros, and `slowest_path - 0` instead of an empty value is one reasonable choice), make it so, and keep `rc=0`. Then point it at a missing file and confirm no partial output reaches stdout: `./exercise/logstats.sh /nope 2>/dev/null | wc -l` should print `0`. `./check.sh` must still pass.

---

## 6. Exit codes

### Conventions
| Code | Meaning |
|---|---|
| `0` | success |
| `1` | general failure (also `grep`'s "no match") |
| `2` | misuse: bad arguments (bash builtins, `grep` errors, many CLIs) |
| `126` | found but not executable |
| `127` | command not found |
| `128 + N` | killed by signal N: `130` = Ctrl-C (SIGINT), `137` = SIGKILL (often the OOM killer), `141` = SIGPIPE, `143` = SIGTERM |

`137` and `143` come back in the Docker and Kubernetes lessons: a container that exits `137` was killed, often for using too much memory.

### Reading them
```bash
cmd; echo $?              # $? is the last command's code; read it immediately
if cmd; then ...; fi      # `if` tests the exit code, not output
cmd || { echo "cmd failed" >&2; exit 1; }
echo "${PIPESTATUS[@]}"   # bash: codes of every command in the last pipeline
```

### Make your own scripts honest
- Exit non-zero on any failure, with a message on stderr saying what went wrong.
- Use distinct codes when callers might react differently (usage error vs runtime error).
- `exit` without a number returns the code of the last command, which may not be what you meant at the end of a script.

`${1:?usage: ...}` already does part of this for you: when the argument is missing, bash prints the message to stderr and the script exits with a non-zero code.

### Why CI cares
GitHub Actions, `make`, `check.sh` and Kubernetes probes with `exec` all judge success purely by the exit code. A script that prints `ERROR` but exits `0` is a green build.

**Drill:** make `logstats.sh` exit `2` with a message on stderr (`logstats: cannot read '<file>'`) when the file doesn't exist or isn't readable, *before* printing anything. Check: `./exercise/logstats.sh /nope; echo "rc=$?"` shows the message and `rc=2`, and `./exercise/logstats.sh /nope 2>/dev/null` prints nothing at all. `./check.sh` must still pass.

---

## Further reading
- [GNU Bash manual](https://www.gnu.org/software/bash/manual/bash.html)
- [GNU awk user guide](https://www.gnu.org/software/gawk/manual/gawk.html)
- [GNU coreutils manual: sort](https://www.gnu.org/software/coreutils/manual/html_node/sort-invocation.html)
- [GNU grep manual](https://www.gnu.org/software/grep/manual/grep.html)
- [POSIX Shell Command Language](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html)
- [ShellCheck](https://www.shellcheck.net/)
- [The Art of Command Line](https://github.com/jlevy/the-art-of-command-line)

Back to [the lesson](README.md).
