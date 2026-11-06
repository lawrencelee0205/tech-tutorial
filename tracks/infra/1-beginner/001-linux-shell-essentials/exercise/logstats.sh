#!/usr/bin/env bash
# Summarize an access log. Usage: logstats.sh <logfile>
# Line format: IP - - [time] "METHOD PATH PROTO" STATUS BYTES DURATION_SECONDS
set -euo pipefail
log=${1:?usage: logstats.sh <logfile>}

# TODO: print "total_requests N"

# TODO: print "errors_5xx N"   (status is field 9 in awk)

# TODO: print "top_ips", then the 3 busiest IPs as "  IP COUNT",
#       most requests first, ties broken by IP ascending

# TODO: print "slowest_path PATH SECONDS" for the single slowest request (last field)
