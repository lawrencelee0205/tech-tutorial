# 013 · Deep dive: Password Hashing

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Why fast hashes fail](#1-why-fast-hashes-fail)
2. [Salts and peppers](#2-salts-and-peppers)
3. [Choosing a KDF and its cost](#3-choosing-a-kdf-and-its-cost)
4. [Encoded hashes and rehash-on-login](#4-encoded-hashes-and-rehash-on-login)
5. [Constant-time verification and defensive parsing](#5-constant-time-verification-and-defensive-parsing)
6. [Hardening the login endpoint](#6-hardening-the-login-endpoint)

---

## 1. Why fast hashes fail

### The threat model
Password hashing protects users *after* your database has leaked. The attacker has every row, unlimited time and their own hardware. They don't try to invert the hash; they guess: take a candidate password, hash it the same way, compare. Their throughput is guesses per second, and that is the only number you can influence.

### What the attacker guesses
Real passwords are not random. Cracking tools work through leaked password lists (billions of real passwords from earlier breaches), then apply rules (capitalise, append digits, swap `a` for `@`), then brute-force short strings. Most human-chosen passwords are within the first few billion guesses.

### Speed is the problem
MD5, SHA-1 and SHA-256 are general-purpose hashes: designed to be fast and cheap in hardware. One modern GPU computes on the order of 10^11 MD5 or 10^10 SHA-256 hashes per second. At that speed, "a few billion guesses" takes under a second per user.

| Stored value | Time to try 10 billion guesses against one user, one GPU |
|---|---|
| `md5(pw)` | well under a second |
| `sha256(salt+pw)` | about a second |
| PBKDF2-SHA256, 600k iterations | about a week |
| argon2id, 19 MiB, t=2 | months |

Also never: encryption (whoever has the key has every password), or "our own scheme" like `sha256(sha256(pw) + secret)`. Both look clever and both fail.

### MD5 and SHA are fine elsewhere
Checksums, cache keys, content addressing, HMAC for API signatures, deduplication: all good uses of fast hashes (prefer SHA-256 over MD5/SHA-1 where collisions matter). The rule is narrower: *never for passwords* or other low-entropy secrets.

**Drill:** add a test `TestFastHashIsFast` that times 100,000 `sha256.Sum256([]byte("pw"+strconv.Itoa(i)))` calls and 10 calls of `Hash("pw", Params{Iterations: 600_000})`. Log (with `t.Logf`) the per-call cost of each and the ratio. Run with `go test -race -run FastHash -v` and then without `-race`: note how much the race detector slows things, and why you should never benchmark under it.

---

## 2. Salts and peppers

### What a salt does
A salt is a random value generated per password and stored in plain sight next to the hash. It fixes two problems:

- **Identical passwords look identical.** Without a salt, every user with `Summer2024!` has the same hash, so cracking one cracks all of them, and the hash counts show which passwords are popular.
- **Precomputation.** Rainbow tables (or just a big map from hash to password) are computed once and reused against every leaked table. With a unique salt, nothing can be precomputed: each user is a separate attack.

A salt does not slow down the attack on a single user. That's the KDF's job.

### Getting salts right
- 16 bytes from `crypto/rand`. Never `math/rand`, a timestamp, or the username (usernames repeat across sites, so tables for `admin` can be precomputed).
- New salt on every `Hash` call, including password changes and rehashes.
- Since Go 1.24, `crypto/rand.Read` never returns an error on supported platforms (it crashes the program instead of returning predictable bytes). Checking the error is still harmless.

### Pepper
A pepper is a secret key applied to every password, stored *outside* the database (secret manager, HSM, env from a vault). If only the DB leaks, the attacker can't even start guessing. The recommended way is to HMAC the password with the pepper before the KDF, or to encrypt the final hash with it:

```go
mac := hmac.New(sha256.New, pepper)
mac.Write([]byte(password))
pre := base64.RawStdEncoding.EncodeToString(mac.Sum(nil))
key, err := pbkdf2.Key(sha256.New, pre, salt, iter, keyLen)
```

Costs: rotating the pepper means every hash needs the old pepper until the user logs in again (store a pepper version in the encoded string), and losing the pepper locks everyone out. It's defence in depth, not a substitute for the KDF.

**Drill:** add `TestSaltIsRandomBytes` that hashes the same password 50 times, decodes each salt, and asserts all 50 salts are distinct and none is all zeros. Then temporarily replace `rand.Read(salt)` in your exercise with nothing (a zero salt) and confirm both this test and `TestSaltMakesHashesDiffer` fail.

---

## 3. Choosing a KDF and its cost

### The options

| KDF | Year | Cost knobs | Memory-hard | Go package |
|---|---|---|---|---|
| PBKDF2 | 2000 | iterations | no | `crypto/pbkdf2` (stdlib, Go 1.24+) |
| bcrypt | 1999 | cost (log2 of rounds) | a little (4 KiB) | `golang.org/x/crypto/bcrypt` |
| scrypt | 2009 | N, r, p | yes | `golang.org/x/crypto/scrypt` |
| argon2id | 2015 (PHC winner) | memory, time, threads | yes | `golang.org/x/crypto/argon2` |

**Memory-hard** means each guess needs a lot of RAM. GPUs have thousands of cores but limited memory per core, so a 19 MiB requirement cuts their parallelism drastically. That's why argon2id and scrypt beat PBKDF2 at equal wall-clock cost.

### OWASP's current minimums
- argon2id: m=19 MiB, t=2, p=1 (or m=46 MiB, t=1, p=1; the cheat sheet lists equivalent trade-offs)
- scrypt: N=2^17, r=8, p=1
- bcrypt: cost 10 or more
- PBKDF2: 600,000 iterations with HMAC-SHA256, 210,000 with HMAC-SHA512

Treat these as floors. Benchmark on production hardware and pick the highest setting that keeps a login under roughly 100–500 ms and doesn't let a burst of logins exhaust CPU or memory (argon2id at 64 MiB times 200 concurrent logins is 12.8 GiB).

### bcrypt's sharp edges
- **72-byte limit.** Only the first 72 bytes of the password are used. Two long passphrases sharing a 72-byte prefix are the same password. `golang.org/x/crypto/bcrypt` returns `ErrPasswordTooLong` rather than truncating silently; other libraries truncate.
- Pre-hashing to get around it (`bcrypt(sha256(pw))`) works only if you base64-encode the digest first; raw digests can contain `0x00`, which some bcrypt implementations treat as end of string.
- Set a maximum password length on any KDF (say 64–1024 characters). Allow long passphrases, but don't accept megabytes.

### In production Go

```go
import "golang.org/x/crypto/argon2"

key := argon2.IDKey([]byte(password), salt, 2, 19*1024, 1, 32) // t, m in KiB, p, keyLen
```

**Drill:** add a `Benchmark` (lesson 003) `BenchmarkHash` that runs `Hash("pw", Params{Iterations: 600_000})`, run `go test -run x -bench Hash ./2-intermediate/013-password-hashing/exercise/`, and note ns/op. Then write `TestMaxPasswordLength`: make `Hash` return an error for passwords over 1024 bytes and assert a 1025-byte password is rejected while a 1024-byte one is accepted.

---

## 4. Encoded hashes and rehash-on-login

### The PHC string format
Store one self-describing string per user instead of separate columns:

```
$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHRzYWx0$aGFzaGhhc2hoYXNo...
 ^alg     ^ver  ^params          ^salt (b64)      ^hash (b64)
```

The spec uses `$` separators, `name=value` params joined by commas, and unpadded standard base64. Our exercise follows it: `$pbkdf2-sha256$i=600000$<salt>$<key>`. bcrypt has its own older format (`$2b$10$<22-char salt><31-char hash>`) built on the same idea.

Because the algorithm and parameters travel with each hash, you can:
- raise the cost for new hashes without touching old ones,
- migrate algorithms (PBKDF2 to argon2id) user by user,
- run old and new formats side by side, dispatching on the prefix.

### Rehash on login
You can only compute a new hash when you have the plaintext, which is only during a successful login (or password change). So:

```go
ok, needsRehash, err := Verify(pw, stored, current)
if ok && needsRehash {
    if h, err := Hash(pw, current); err == nil {
        _ = store.UpdateHash(ctx, userID, stored, h) // conditional on old value
    }
}
```

Make the update conditional on the old value (`UPDATE ... WHERE id = ? AND password_hash = ?`) so it can't overwrite a password the user changed concurrently. A failed rehash must not fail the login.

### Users who never come back
After a migration window, accounts still on the old hash can be forced through a reset. Another option is to wrap old hashes: store `argon2id(old_pbkdf2_hash)` now, and verify with `argon2id(pbkdf2(pw))` until the user logs in and can be rehashed cleanly.

**Drill:** make `needsRehash` also true when the stored key or salt length differs from today's `keyLen`/`saltLen`. Add a test that builds an encoded string by hand with a 24-byte key (derive it with `pbkdf2.Key` and a fixed 16-byte salt at `testParams.Iterations`) and asserts `Verify` returns `true, true, nil`.

---

## 5. Constant-time verification and defensive parsing

### Why not `bytes.Equal`?
`bytes.Equal` (and `==` on strings) can stop at the first differing byte. In principle, response time then leaks how many leading bytes of a guess matched, letting an attacker learn a secret byte by byte. For a KDF output the attacker can't steer the derived bytes, so this leak is hard to exploit, but for HMAC signatures, API keys and session tokens it is a real attack. Use `subtle.ConstantTimeCompare` for every secret comparison and you never have to think about which case you're in.

`ConstantTimeCompare` returns `1` for equal, `0` otherwise, and returns `0` immediately if the lengths differ: length is not secret.

### The stored hash is input too
Hash strings come from a database that might be corrupted, migrated by hand, or tampered with. Parse defensively:

| Check | Without it |
|---|---|
| exact number of `$` fields | index-out-of-range panic on `parts[4]` |
| algorithm name | silently verifying a bcrypt hash as PBKDF2 |
| `i=` prefix and `strconv.Atoi` | garbage iteration counts |
| `1 <= iter <= max` | `i=0` errors; `i=2000000000` pins a CPU for minutes per login |
| base64 decodes, non-empty | a zero-length key compares "equal" to a zero-length derivation |

The last row matters: if `len(key) == 0` slipped through, `pbkdf2.Key(..., 0)` would fail, but in a hand-rolled KDF it might return an empty slice, and `ConstantTimeCompare([]byte{}, []byte{})` is `1`, so every password would match.

### Errors vs "no match"
A wrong password is a normal outcome (`ok=false, err=nil`). A malformed hash is an operational problem (`err=ErrMalformedHash`): log it and alert, because it means a broken row or a bug, but still show the user only "invalid credentials".

**Drill:** add a fuzz test (lesson 003) `FuzzVerify` seeded with a valid hash and a few malformed strings from `TestMalformed`. The property: `Verify("pw", s, testParams)` never panics, and if `err == nil` then `s` must start with `"$pbkdf2-sha256$i="`. Run it for 20 seconds with `go test -run x -fuzz FuzzVerify -fuzztime 20s ./2-intermediate/013-password-hashing/exercise/`.

---

## 6. Hardening the login endpoint

### One error for every failure
"No such user" and "wrong password" must look identical to the client: same message, same status code (401), same headers, same response time. Different messages enable **user enumeration**: the attacker learns which emails have accounts, then targets them with credential stuffing or phishing.

### Timing: hash a dummy
The obvious code returns early when the user isn't found, skipping the 100 ms KDF. That time difference is easy to measure over the network. Run the same work either way:

```go
encoded, found := users[username]
if !found {
    _, _ = Hash(password, p) // or Verify against a precomputed dummy hash
    return ErrInvalidCredentials
}
```

Verifying against a precomputed dummy hash (computed once at startup with current params) is slightly better than `Hash`: it skips the `crypto/rand` call and exercises exactly the code path a real user takes.

Check the other doors too: signup ("email already registered"), password reset ("we sent you an email" must be shown whether or not the account exists), and API error codes.

### Rate limiting and lockout
A slow hash protects a leaked table. It does nothing against an online attacker trying the 1,000 most common passwords against your login form. Layer:

| Control | Notes |
|---|---|
| per-account limit (e.g. 5 failures, then exponential backoff) | stops targeted guessing; hard lockout lets attackers lock users out, so prefer delays |
| per-IP and per-subnet limits | stops spraying one password across many accounts |
| breached-password check at signup | reject passwords in known leak lists (Have I Been Pwned's k-anonymity API) |
| MFA | the real fix for stolen and reused passwords |

The KDF is also a denial-of-service lever: each login costs ~100 ms of CPU. Rate-limit before hashing, and cap concurrent hash operations with a semaphore (lesson 005) so a login flood can't starve the rest of the service.

### Don't log secrets
Request logging middleware (lesson 007) must not log login request bodies. Passwords in logs are passwords in plaintext.

**Drill:** add a concurrency cap: a package-level `var hashSem = make(chan struct{}, 4)` that `Login` acquires before any `Hash` or `Verify` call and releases after. Write a test that starts 20 goroutines calling `Login` concurrently with an unknown user and checks (with an `atomic.Int32` incremented inside the semaphore and a max tracker) that no more than 4 KDF runs ever overlap. Run it with `-race`.

---

## Further reading
- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) (enumeration, lockout, error messages)
- [`crypto/pbkdf2`](https://pkg.go.dev/crypto/pbkdf2) and [`crypto/subtle`](https://pkg.go.dev/crypto/subtle)
- [`golang.org/x/crypto/argon2`](https://pkg.go.dev/golang.org/x/crypto/argon2), [`bcrypt`](https://pkg.go.dev/golang.org/x/crypto/bcrypt), [`scrypt`](https://pkg.go.dev/golang.org/x/crypto/scrypt)
- [PHC string format spec](https://github.com/P-H-C/phc-string-format/blob/master/phc-sf-spec.md)
- [RFC 9106: Argon2](https://www.rfc-editor.org/rfc/rfc9106)
- [NIST SP 800-63B: Digital Identity Guidelines, Authentication](https://pages.nist.gov/800-63-4/sp800-63b.html)

Back to [the lesson](README.md).
