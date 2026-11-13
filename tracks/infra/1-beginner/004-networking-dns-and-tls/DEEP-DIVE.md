# 004 · Deep dive: Networking, DNS and TLS

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a new function in `exercise/netfacts.py`. Keep `./check.sh` passing (don't change the printed output), and check the new function with the `python3 -c` command the drill gives, run from the lesson folder.

Contents:
1. [Debugging a request layer by layer](#1-debugging-a-request-layer-by-layer)
2. [DNS records, resolution and TTL](#2-dns-records-resolution-and-ttl)
3. [TLS certificates, chains and SNI](#3-tls-certificates-chains-and-sni)
4. [CIDR and subnet planning](#4-cidr-and-subnet-planning)

---

## 1. Debugging a request layer by layer

### Read the error, find the layer
Most failures name their layer if you read the message carefully:

| Symptom | Layer | Usual causes |
|---|---|---|
| `Could not resolve host` / `NXDOMAIN` | DNS | typo, record missing, wrong resolver, private zone not visible from here |
| `Connection refused` | TCP | host reachable, but nothing listens on that port (or the app listens only on `127.0.0.1`) |
| Connection **timed out** | TCP / routing | a firewall or security group silently drops packets; wrong IP; no route |
| `SSL certificate problem: ...` | TLS | expired cert, missing intermediate, name mismatch |
| `HTTP 502` / `503` / `504` | HTTP via a proxy | the load balancer is fine, the app behind it isn't (down, not ready, too slow) |

"Refused" vs "timed out" is a big clue: refused means a machine answered (with a TCP reset), timed out means nothing answered at all.

### `curl` timings
`curl -w` prints per-phase timings, which shows *which* layer is slow:

```bash
curl -s -o /dev/null https://example.com -w '
dns      %{time_namelookup}
connect  %{time_connect}
tls      %{time_appconnect}
ttfb     %{time_starttransfer}
total    %{time_total}
status   %{http_code}
'
```

Each value is cumulative seconds since the start. A big gap between `tls` and `ttfb` means the server is slow to answer; a big `dns` means resolution is slow.

### Bypass DNS on purpose
To test one backend behind a load balancer, or a new server before you switch DNS, pin the name to an IP for a single request. SNI and the `Host` header still use the real name, so TLS verifies properly:

```bash
curl -v --resolve api.example.com:443:203.0.113.11 https://api.example.com/health
```

Don't use `curl https://203.0.113.11/` with `-k` for this: wrong name, no SNI, no verification, so you test something different from what users get.

### Other tools
```bash
nc -vz host 443           # TCP only: does anything accept connections?
ss -tlnp                  # on the server: what listens on which address and port
getent hosts api.example.com   # resolve like an application does (honours /etc/hosts)
```

`dig` talks to DNS servers directly and ignores `/etc/hosts` and the system's resolver configuration (nsswitch). Applications use the system resolver. When `dig` and your app disagree, compare with `getent hosts`.

**Drill:** add `parse_curl_tls(text)` returning `{"tls": ..., "san_ok": ...}`: the TLS version from the `* SSL connection using ...` line, and whether curl reported that the subjectAltName matched. Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import netfacts as n; print(n.parse_curl_tls(open("captures/curl-api.txt").read()))'` prints `{'tls': 'TLSv1.3', 'san_ok': True}`.

---

## 2. DNS records, resolution and TTL

### Record types you'll meet
| Type | Maps | Notes |
|---|---|---|
| `A` / `AAAA` | name → IPv4 / IPv6 | several records = clients pick among them |
| `CNAME` | name → another name | the resolver then looks up the target |
| `NS` | zone → its authoritative nameservers | delegation |
| `SOA` | zone metadata | includes the negative-caching TTL |
| `MX` | mail servers for a domain | |
| `TXT` | free text | domain verification, SPF, DKIM |
| `CAA` | which CAs may issue certificates for the name | a CA must check it before issuing |

### How a lookup travels
Your app asks a **stub resolver** (the OS), which asks a **recursive resolver** (your ISP, `1.1.1.1`, the cloud VPC resolver). On a cache miss, the recursive resolver walks the tree: a root server points to the `.com` servers, which point to `example.com`'s **authoritative** servers, which have the answer. Every answer comes with a TTL, and every layer may cache it. `dig +trace` shows the walk; plain `dig` shows what your resolver returns.

```bash
dig api.example.com +noall +answer      # only the answer section
dig @1.1.1.1 api.example.com +short     # ask one resolver; compare with another
dig example.com NS +short               # who is authoritative?
dig @<one of those NS> api.example.com  # ask the source of truth, no caches
```

### CNAME chains and the effective TTL
In the lesson's capture, `api.example.com` is a CNAME (TTL 300) to `api-lb...` whose A records have TTL 60. A resolver can cache each record for its own TTL. That's why `netfacts.py` reports the *smallest* TTL as the effective one: the answer can change after 60 seconds at most, for clients that respect TTLs.

CNAME rules that trip people up:
- A name with a CNAME can't have any other record. So the zone apex (`example.com` itself, which must have `SOA` and `NS`) can't be a CNAME. DNS providers offer non-standard workarounds (ALIAS records, "CNAME flattening", AWS Route 53 alias records).
- Every CNAME hop is another lookup, possibly another cache miss.

### TTL is a trade-off
| Low TTL (30–60s) | High TTL (hours) |
|---|---|
| fast failover and rollback | fewer queries, less latency on cache misses |
| more queries, more load on DNS | changes take hours to reach everyone |

Some clients and middleboxes ignore TTLs or impose a minimum, and long-running processes may cache a resolved IP forever (the JVM's DNS cache is a well-known case). Keep the old target serving for a while after any DNS change.

### Negative answers are cached too
An `NXDOMAIN` is cached for the negative TTL: the smaller of the SOA record's own TTL and the SOA's last field (`MINIMUM`), per RFC 2308. If you query a name *before* creating it (for example, a script checks whether it exists yet), resolvers remember "doesn't exist" for that long after you create it.

**Drill:** `parse_dig` crashes on an `NXDOMAIN` answer, because there is no ANSWER SECTION. Save this minimal sample as `/tmp/nx.txt` (or capture a real one with `dig nope.example.com`):

```
;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 5150

;; AUTHORITY SECTION:
example.com.		900	IN	SOA	ns1.example.com. hostmaster.example.com. 2026110601 7200 3600 1209600 300
```

Make `parse_dig` return `{'status': 'NXDOMAIN', 'cname': None, 'a': [], 'ttl': 300}` for it, where `ttl` is the negative TTL `min(900, 300)`. Check with `python3 -c 'import sys; sys.path.insert(0, "exercise"); import netfacts as n; print(n.parse_dig(open("/tmp/nx.txt").read()))'`, and confirm `./check.sh` still passes.

---

## 3. TLS certificates, chains and SNI

### What the client checks
1. **Chain:** the leaf is signed by an intermediate, which is signed by a root in the client's trust store. The *server* must send the intermediates; the root is already on the client.
2. **Name:** the hostname must match a `subjectAltName` entry. Modern clients ignore the subject's CN for this; a cert with only a CN fails in browsers.
3. **Dates:** now must be between `NotBefore` and `NotAfter`, for *every* certificate in the chain.
4. Optionally **revocation**, which clients handle inconsistently.

### SNI
One IP often serves many sites. The client sends the hostname in the **Server Name Indication** extension of the first handshake message, so the server knows which certificate to return. `openssl s_client` sends SNI when given `-servername` (recent OpenSSL versions also derive it from a hostname in `-connect`, but not from an IP). No SNI means you see the server's default certificate.

### `s_client` doesn't check the name by default
`Verify return code: 0 (ok)` means the chain and dates are fine. It does **not** mean the name matches unless you ask:

```bash
openssl s_client -connect api.example.com:443 -servername api.example.com \
  -verify_hostname api.example.com </dev/null
```

### Useful one-liners
```bash
# Every certificate the server sends (to spot a missing intermediate)
openssl s_client -connect host:443 -servername host -showcerts </dev/null

# Names on the leaf certificate
echo | openssl s_client -connect host:443 -servername host 2>/dev/null \
  | openssl x509 -noout -ext subjectAltName

# Exit code 1 if it expires within 21 days (21 * 86400 seconds): good for a cron alert
echo | openssl s_client -connect host:443 -servername host 2>/dev/null \
  | openssl x509 -noout -checkend 1814400
```

### "Works in the browser, fails in curl"
Browsers cache intermediates and can fetch a missing one using a URL in the certificate (AIA). curl, Python, Java and most server-side clients don't. A server that forgets to send its intermediate looks fine in Chrome and fails with verify code `20` or `21` everywhere else. Always test with a non-browser client.

### Certificate lifetimes are getting shorter
Let's Encrypt certificates last 90 days. Across the public web, the CA/Browser Forum (ballot SC-081) is lowering the maximum lifetime in steps, from 398 days to 47 days by 2029. The practical lesson: renewal must be automated (ACME clients like certbot, or cert-manager in Kubernetes) and monitored. A human calendar reminder doesn't scale to 47 days.

### TLS 1.2 vs 1.3
TLS 1.3 needs one round trip for a new handshake instead of two, removed old ciphers, and encrypts more of the handshake. The capture's `old.example.com` still negotiates TLS 1.2, which is still acceptable when configured with modern ciphers. TLS 1.0 and 1.1 are deprecated (RFC 8996) and should be disabled.

**Drill:** the intermediate expires too. Add `parse_chain(text)` returning a list of `(depth, cn, not_after_date)` for every certificate in the `Certificate chain` block. Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import netfacts as n; print(n.parse_chain(open("captures/s_client-api.txt").read()))'` prints `[(0, 'api.example.com', datetime.date(2026, 12, 1)), (1, 'R11', datetime.date(2027, 3, 12))]`. Bonus: return the earliest `not_after` in the chain, which is what an expiry alert should actually watch.

---

## 4. CIDR and subnet planning

### The arithmetic
An IPv4 address is 32 bits. `/n` fixes the first `n` bits; the rest are hosts: 2^(32−n) addresses.

| Prefix | Addresses | Typical use |
|---|---|---|
| `/32` | 1 | a single host (firewall rules) |
| `/28` | 16 | the smallest AWS subnet |
| `/24` | 256 | a classic small subnet |
| `/22` | 1,024 | the lesson's example |
| `/20` | 4,096 | a subnet with room for Kubernetes pods |
| `/16` | 65,536 | a whole VPC |

Each step of one bit doubles or halves the size. A `/22` splits into four `/24`s or sixteen `/26`s.

### Private ranges
RFC 1918 reserves `10.0.0.0/8`, `172.16.0.0/12` and `192.168.0.0/16` for private networks. `100.64.0.0/10` is for carrier-grade NAT, and some clouds let you use it for extra pod address space. `203.0.113.0/24` (used in the captures), `198.51.100.0/24` and `192.0.2.0/24` are reserved for documentation, so examples never point at a real host.

### Reserved addresses per subnet
The lesson's "usable = total − 2" (network and broadcast) is the textbook answer. Clouds reserve more:

| Cloud | Reserved per subnet |
|---|---|
| AWS | 5: the first four and the last |
| Azure | 5: the first four and the last |
| Google Cloud | 4 in each primary range |

### Plan for growth and for peering
- **Overlaps are forever.** Two VPCs with the same `10.0.0.0/16` can't be peered or connected by VPN without NAT. Keep a company-wide allocation table from day one.
- **Kubernetes eats IPs.** With the AWS VPC CNI, each pod takes a VPC address, so a `/24` per availability zone runs out fast. Leave room or use a separate pod range.
- **Resizing is painful.** Most clouds can't shrink or grow a subnet in place; you add a new one and migrate.

### Python's `ipaddress`
```python
import ipaddress
net = ipaddress.ip_network("10.20.0.0/22")
list(net.subnets(new_prefix=24))     # the four /24s
net.overlaps(ipaddress.ip_network("10.20.2.0/23"))   # True
ipaddress.ip_network("10.20.1.0/22")                 # ValueError: has host bits set
ipaddress.ip_network("10.20.1.0/22", strict=False)   # 10.20.0.0/22
```

`strict=False` is convenient, but the `ValueError` usually points to a real typo in a config file. Keep strict parsing for inputs you validate.

**Drill:** add `plan_subnets(cidr, new_prefix, reserved=5)` returning `[(subnet_str, usable), ...]`, with `usable` counted the AWS way. Check: `python3 -c 'import sys; sys.path.insert(0, "exercise"); import netfacts as n; print(n.plan_subnets("10.20.0.0/22", 24))'` prints four `/24`s with `251` usable each, and `len(n.plan_subnets("10.20.0.0/22", 26))` is `16`. Then add `overlaps(a, b)` and check that `10.20.0.0/22` overlaps `10.20.2.0/23` but not `10.20.4.0/24`.

---

## Further reading
- [RFC 1034: Domain names, concepts and facilities](https://www.rfc-editor.org/rfc/rfc1034)
- [RFC 2308: Negative caching of DNS queries](https://www.rfc-editor.org/rfc/rfc2308)
- [RFC 8446: TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446)
- [RFC 1918: Address allocation for private internets](https://www.rfc-editor.org/rfc/rfc1918)
- [curl man page](https://curl.se/docs/manpage.html)
- [OpenSSL s_client manual](https://docs.openssl.org/master/man1/openssl-s_client/)
- [Let's Encrypt: chains of trust](https://letsencrypt.org/certificates/)
- [Python `ipaddress` module](https://docs.python.org/3/library/ipaddress.html)
- [AWS: subnet CIDR blocks](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html)

Back to [the lesson](README.md).
