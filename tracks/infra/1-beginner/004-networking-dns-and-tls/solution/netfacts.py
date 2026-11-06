"""Pull the facts you need during an incident out of dig / curl -v / openssl s_client.

Usage: python3 netfacts.py <captures dir>
"""

import ipaddress
import re
import sys
from datetime import date, datetime
from pathlib import Path

TODAY = date(2026, 11, 6)  # the day the captures were taken


def parse_dig(text):
    """-> {"status": str, "cname": str|None, "a": [ip, ...] sorted, "ttl": int}"""
    status = re.search(r"status: (\w+)", text).group(1)
    cname, a, ttls = None, [], []
    in_answer = False
    for line in text.splitlines():
        if line.startswith(";; ANSWER SECTION"):
            in_answer = True
            continue
        if in_answer:
            if not line.strip():
                break
            name, ttl, _cls, rtype, value = line.split()
            ttls.append(int(ttl))
            if rtype == "CNAME":
                cname = value.rstrip(".")
            elif rtype == "A":
                a.append(value)
    # A resolver may cache the answer for as long as its *shortest* TTL.
    return {"status": status, "cname": cname,
            "a": sorted(a, key=ipaddress.ip_address), "ttl": min(ttls)}


def parse_curl(text):
    """-> {"ip": str, "http_version": str, "status": int}"""
    ip = re.search(r"^\* Connected to \S+ \(([^)]+)\)", text, re.M).group(1)
    version, status = re.search(r"^< (HTTP/[\d.]+) (\d{3})", text, re.M).groups()
    return {"ip": ip, "http_version": version, "status": int(status)}


def parse_s_client(text):
    """-> {"protocol": str, "issuer_cn": str, "not_after": date, "verify": str}"""
    protocol = re.search(r"^New, (TLSv[\d.]+),", text, re.M).group(1)
    issuer_cn = re.search(r"^issuer=.*CN = (.+)$", text, re.M).group(1).strip()
    # The first NotAfter in the chain belongs to the leaf (depth 0) certificate.
    raw = re.search(r"NotAfter: (\w{3} +\d+ [\d:]+ \d{4}) GMT", text).group(1)
    not_after = datetime.strptime(" ".join(raw.split()), "%b %d %H:%M:%S %Y").date()
    verify = re.findall(r"Verify return code: \d+ \((.+)\)", text)[-1]
    return {"protocol": protocol, "issuer_cn": issuer_cn, "not_after": not_after, "verify": verify}


def subnet_facts(cidr):
    """-> {"network": str, "broadcast": str, "usable": int}"""
    net = ipaddress.ip_network(cidr)
    return {"network": str(net.network_address),
            "broadcast": str(net.broadcast_address),
            "usable": net.num_addresses - 2}


def contains(cidr, ip):
    return ipaddress.ip_address(ip) in ipaddress.ip_network(cidr)


# ---- output (no changes needed below) -------------------------------------
def main(captures):
    d = parse_dig((captures / "dig-api.txt").read_text())
    print("== dns api.example.com")
    print("status", d.get("status"))
    print("cname", d.get("cname"))
    print("a_records", " ".join(d.get("a") or []))
    print("effective_ttl", d.get("ttl"))

    c = parse_curl((captures / "curl-api.txt").read_text())
    print("== http")
    print("connected_ip", c.get("ip"))
    print("http_version", c.get("http_version"))
    print("status", c.get("status"))

    for host in ("api", "old"):
        t = parse_s_client((captures / f"s_client-{host}.txt").read_text())
        print(f"== tls {host}.example.com")
        print("protocol", t.get("protocol"))
        print("issuer_cn", t.get("issuer_cn"))
        na = t.get("not_after")
        print("not_after", na)
        print("days_left", (na - TODAY).days if na else None)
        print("verify", t.get("verify"))

    cidr = "10.20.0.0/22"
    s = subnet_facts(cidr)
    print(f"== subnet {cidr}")
    print("network", s.get("network"))
    print("broadcast", s.get("broadcast"))
    print("usable_hosts", s.get("usable"))
    for ip in ("10.20.3.7", "10.20.4.1"):
        print("contains", ip, "yes" if contains(cidr, ip) else "no")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
