#!/usr/bin/env bash
# Summarize an access log. Usage: logstats.sh <logfile>
# Line format: IP - - [time] "METHOD PATH PROTO" STATUS BYTES DURATION_SECONDS
set -euo pipefail
log=${1:?usage: logstats.sh <logfile>}

echo "total_requests $(wc -l < "$log")"

echo "errors_5xx $(awk '$9 >= 500' "$log" | wc -l)"

echo "top_ips"
awk '{print $1}' "$log" | sort | uniq -c | sort -k1,1nr -k2,2 | head -3 \
  | awk '{print "  " $2 " " $1}'

echo "slowest_path $(awk '{print $NF, $7}' "$log" | sort -k1,1nr | head -1 | awk '{print $2 " " $1}')"
