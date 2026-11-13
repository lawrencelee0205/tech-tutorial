# 004 · Networking: DNS and TLS

> Track: `infra` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
"The site is down" is very often DNS still pointing at the old load balancer, or a certificate that expired at 3 a.m. Three commands, `dig`, `curl -v` and `openssl s_client`, tell you which layer is broken in under a minute. Reading their output well is a debugging skill no dashboard replaces, and choosing TTLs, subnets and renewal windows is a judgment call about *your* system.

## Core concepts (8–10 min)

**A request, layer by layer.** Each step can fail on its own, and each has its tool:

| Step | Question | Tool |
|---|---|---|
| 1. DNS | what IP does the name resolve to? | `dig api.example.com` |
| 2. TCP | can I reach that IP:port? | `curl -v`, `nc -vz host 443` |
| 3. TLS | is the certificate valid, for this name, not expired? | `openssl s_client -connect host:443 -servername host` |
| 4. HTTP | what does the app answer? | `curl -v https://host/health` |

**DNS records and TTL.** `A` maps a name to an IPv4 address, `AAAA` to IPv6, and `CNAME` makes a name an alias for another name. The **TTL** is how many seconds resolvers may cache the answer. Before a migration, lower the TTL (e.g. to 60s) a day ahead, so a rollback takes effect in a minute, not a day. `status: NXDOMAIN` = the name doesn't exist; `SERVFAIL` = the resolver couldn't get an answer (often broken DNSSEC or an unreachable nameserver).

```bash
dig api.example.com +short          # just the answers
dig @8.8.8.8 api.example.com        # ask a specific resolver (is it only *my* DNS?)
dig api.example.com +trace          # follow the delegation from the root
```

**TLS in one paragraph.** The server presents a certificate chain: leaf (your domain) → intermediate (e.g. Let's Encrypt `R11`) → root that clients already trust. Clients check the **name** (SAN must match the hostname), the **dates** (`NotBefore`/`NotAfter`) and the **chain**. Forgetting `-servername` (SNI) gets you the server's *default* cert, a classic false alarm. `Verify return code: 0 (ok)` is what you want; `10` = expired, `20/21` = incomplete chain, `62` = hostname mismatch.

```bash
openssl s_client -connect api.example.com:443 -servername api.example.com </dev/null
echo | openssl s_client -connect host:443 -servername host 2>/dev/null \
  | openssl x509 -noout -dates -subject -issuer   # just the useful bits
curl -v https://api.example.com/health            # DNS + TCP + TLS + HTTP in one go
```

**CIDR.** `10.20.0.0/22` = the first 22 bits are the network, the other 10 are hosts → 2¹⁰ = 1024 addresses, from `10.20.0.0` (network) to `10.20.3.255` (broadcast). Cloud VPCs reserve a few more addresses per subnet (AWS: 5). Size subnets for growth: Kubernetes pods can each take an IP, and resizing a subnet later is painful.

## Hands-on (10–15 min)
`captures/` holds real-format output of `dig`, `curl -v` and two `openssl s_client` runs, captured on 2026-11-06. First read them by eye and answer: what IP did curl connect to? Which cert is broken, and why?

Then complete the four functions in `exercise/netfacts.py` so its output matches `expected.txt` (the printing code is already written).

```bash
cd tracks/infra/1-beginner/004-networking-dns-and-tls
python3 exercise/netfacts.py captures   # see your output
./check.sh                              # compare with expected.txt

# Try the real tools on any site you like:
dig example.com; curl -v https://example.com -o /dev/null
echo | openssl s_client -connect example.com:443 -servername example.com 2>/dev/null | openssl x509 -noout -dates
```

Done = `PASS`. Use `expected.txt` to check your format, but compute every value from the captures.

## Check yourself
1. You moved `api.example.com` to a new load balancer 10 minutes ago. Half your users still hit the old one. What's the likely cause, and what should you have done beforehand?
2. `openssl s_client -connect 203.0.113.10:443` shows a certificate for `default.example.net`, yet browsers are fine. Why?
3. The `api.example.com` cert has 25 days left. Is that an incident?

<details>
<summary>Answers</summary>

1. DNS caching: resolvers keep the old answer until its TTL expires (and some ignore TTLs). Lower the TTL a day or more before the migration, and keep the old target running until traffic drains.
2. No `-servername`, so no SNI: the server returned its default certificate. Browsers always send SNI. Re-run with `-servername api.example.com`.
3. Not yet, but it's a warning. Let's Encrypt certs last 90 days and auto-renewal normally kicks in at ~30 days left, so 25 days suggests renewal is failing. Alert at ~21 days and investigate the renewal job now, not on day 0.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (layer-by-layer debugging, DNS and TTL, TLS, CIDR), each with a drill
- [How DNS works (Cloudflare)](https://www.cloudflare.com/learning/dns/what-is-dns/)
- [Julia Evans: How DNS works zine](https://wizardzines.com/zines/dns/)
- [Python `ipaddress` HOWTO](https://docs.python.org/3/howto/ipaddress.html)

## Next
→ [005 · Kubernetes basics on kind](../../2-intermediate/005-kubernetes-basics-on-kind/)
