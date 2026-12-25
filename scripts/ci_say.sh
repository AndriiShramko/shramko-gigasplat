#!/usr/bin/env bash
# Runs a command; when it fails, the end of its output also stands on the page of the pull request, where everybody and every agent can read it.
"$@" 2>&1 | tee /tmp/said.txt
code=${PIPESTATUS[0]}
if [ "$code" -ne 0 ]; then
  said=$(tail -c 3500 /tmp/said.txt | sed 's/%/%25/g; s/\r/%0D/g' | awk '{printf "%s%%0A", $0}')
  echo "::error title=What to fix::$said"
fi
exit "$code"
