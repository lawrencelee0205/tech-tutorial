"""Pull the facts you need during an incident out of dig / curl -v / openssl s_client.

Usage: python3 netfacts.py <captures dir>
Open the files in ../captures/ first and find each fact by eye, then automate it.
Hint: the `re` and `ipaddress` modules do most of the work.
"""

import ipaddress  # noqa: F401
import re  # noqa: F401
import sys
from datetime import date, datetime  # noqa: F401
from pathlib import Path

TODAY = date(2026, 11, 6)  # the day the captures were taken


def parse_dig(text):
    """-> {"status": str, "cname": str|None, "a": [ip, ...] sorted, "ttl": int}

    status: from the ->>HEADER<<- line (NOERROR, NXDOMAIN, SERVFAIL...)
    cname:  the CNAME target from the ANSWER SECTION, without the trailing dot
    a:      the A record IPs, sorted
    ttl:    the *smallest* TTL in the ANSWER SECTION (how long a resolver may cache it)
    """
    # TODO
    return {}


def parse_curl(text):
    """-> {"ip": str, "http_version": str, "status": int}

    ip: from "* Connected to HOST (IP) port 443"; http_version and status from "< HTTP/x NNN"
    """
    # TODO
    return {}


def parse_s_client(text):
    """-> {"protocol": str, "issuer_cn": str, "not_after": date, "verify": str}

    protocol:  from "New, TLSv1.x, Cipher is ..."
    issuer_cn: the CN in the "issuer=" line
    not_after: the leaf certificate's NotAfter as a datetime.date (first NotAfter in the chain)
    verify:    the text in brackets of the last "Verify return code: N (text)" line
    """
    # TODO
    return {}


def subnet_facts(cidr):
    """-> {"network": str, "broadcast": str, "usable": int}

    usable = addresses minus network and broadcast address
    """
    # TODO
    return {}


def contains(cidr, ip):
    # TODO: True if ip is inside cidr
    return False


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
