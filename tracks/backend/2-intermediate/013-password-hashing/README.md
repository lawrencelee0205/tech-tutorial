# 013 · Password Hashing

> Track: `backend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Databases leak: a backup in the wrong bucket, a SQL injection, a stolen laptop. What you stored decides whether that leak is an incident or a catastrophe. Store `sha256(password)` and a single GPU recovers most of your users' passwords in an afternoon, and they reuse those passwords everywhere. The code that gets it right is about twenty lines, and it is easy to get subtly wrong (unsalted, too fast, `==` comparison, no upgrade path). An AI assistant will happily produce any of those variants; recognising the bad ones is on you.

## Core concepts (8–10 min)

**Fast hashes are the wrong tool.** MD5, SHA-1 and SHA-256 are designed to be fast. That's good for checksums and terrible for passwords, because the attacker who steals your table guesses offline as fast as their hardware allows:

| Algorithm | Rough guesses/second on one high-end GPU |
|---|---|
| MD5 | ~150 billion |
| SHA-256 | ~20 billion |
| bcrypt, cost 10 | ~5 thousand |
| argon2id, OWASP params | a few thousand, and each guess needs 19 MiB of RAM |

**Salt: a random value per user, stored next to the hash.** Without it, identical passwords give identical hashes, and precomputed tables (rainbow tables) crack the whole table at once. With a 16-byte random salt, every user must be attacked separately. A salt is not secret.

**Slow, memory-hard KDFs.** Use a function built for passwords, with a tunable cost:

| KDF | OWASP minimum (Password Storage Cheat Sheet) | Notes |
|---|---|---|
| **argon2id** | m=19 MiB, t=2, p=1 | today's first choice; memory-hard (GPUs and ASICs gain little) |
| scrypt | N=2^17, r=8, p=1 | memory-hard, older |
| bcrypt | cost 10 or more | fine and everywhere; only the first **72 bytes** of input count |
| PBKDF2-HMAC-SHA256 | 600,000 iterations | not memory-hard; use when FIPS compliance requires it |

Tune the cost so one hash takes tens to a few hundred milliseconds on your servers. A **pepper** (a secret key mixed in, kept in a secret manager, not the DB) is optional extra defence if only the database leaks.

**Store the settings with the hash.** A self-describing string lets you raise the cost later without breaking old users (the PHC string format):

```
$pbkdf2-sha256$i=600000$<salt base64>$<key base64>
$argon2id$v=19$m=19456,t=2,p=1$<salt>$<hash>
```

On a successful login, if the stored params are weaker than today's, **rehash and save** while you have the plaintext.

**Login gotchas:**
- Compare derived keys with `subtle.ConstantTimeCompare`, not `==` or `bytes.Equal`.
- Return one generic "invalid credentials" for both unknown user and wrong password.
- If the user doesn't exist, still run the KDF on a dummy, or the fast response tells attackers which emails have accounts.
- Rate-limit login attempts per account and per IP; a slow hash slows offline guessing, not an online attacker with patience.

## Hands-on (10–15 min)
Implement `Hash`, `Verify` and `Login` in `exercise/password.go`. `Hash` writes `$pbkdf2-sha256$i=<n>$<salt>$<key>` with a 16-byte random salt and a 32-byte key; `Verify` parses it defensively (malformed input returns `ErrMalformedHash`, never a panic), compares in constant time and reports `needsRehash`; `Login` hides unknown users behind the same error and the same cost. Production code would use `golang.org/x/crypto/argon2` or `bcrypt`; the exercise uses stdlib `crypto/pbkdf2` (Go 1.24+) to stay dependency-free.

```bash
cd tracks/backend
go test -race ./2-intermediate/013-password-hashing/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Then delete the dummy `Hash` call for unknown users in `Login` and watch `TestLoginUnknownUserTiming` catch it.

## Check yourself
1. Your colleague proposes `sha256(salt + password)` with a per-user salt. What does the salt fix, and what is still wrong?
2. You raise PBKDF2 iterations from 310,000 to 600,000. What happens to existing users, and how do their hashes get upgraded?
3. Login returns "invalid credentials" for both cases, yet an attacker can still tell which emails are registered. How, and what's the fix?

<details>
<summary>Answers</summary>

1. The salt stops rainbow tables and makes identical passwords hash differently, so each user must be cracked separately. But SHA-256 is still billions of guesses per second per GPU, so weak and medium passwords fall quickly. Use a slow KDF (argon2id, scrypt, bcrypt, PBKDF2 with a high iteration count).
2. Nothing breaks: each stored string carries its own `i=310000`, so `Verify` re-derives with the old count. When one of those users logs in successfully, `Verify` reports `needsRehash` and you store `Hash(password, newParams)`. Users who never log in keep the old hash; you can expire those or force a reset after a while.
3. Timing. A wrong password costs one KDF run (say 100 ms); an unknown user returns in microseconds. Run the same KDF work for unknown users (hash a dummy), and also check signup and password-reset flows, which often leak "email already registered" directly.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (why fast hashes fail, salts and peppers, choosing a KDF, encoded hashes and rehashing, constant-time verification, login endpoint hardening), each with a drill
- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [`crypto/pbkdf2`](https://pkg.go.dev/crypto/pbkdf2) and [`golang.org/x/crypto/argon2`](https://pkg.go.dev/golang.org/x/crypto/argon2)
- [PHC string format](https://github.com/P-H-C/phc-string-format/blob/master/phc-sf-spec.md)

## Next
→ [014 · Sessions, Cookies and Basic Auth](../014-sessions-cookies-and-basic-auth/)
