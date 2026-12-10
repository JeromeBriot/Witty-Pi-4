#!/bin/bash
# file: check-encoding.sh
#
# Encoding regression check [STD-01]: reject any project file containing a
# carriage return, except the intentional CR inside the sed pattern of
# install.sh ('s/\r$//'). Exits non-zero if any offending file is found.
#

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR/.." || exit 1

FAIL=0
while IFS= read -r -d '' f; do
  # Count CR bytes; allow the single intentional CR in install.sh's sed motif
  if LC_ALL=C grep -q $'\r' "$f" 2>/dev/null; then
    if [ "$f" == "./Software/install.sh" ]; then
      # install.sh legitimately contains one CR inside the sed pattern 's/\r$//'
      count=$(LC_ALL=C grep -c $'\r' "$f")
      if [ "$count" -le 1 ]; then
        continue
      fi
    fi
    echo "CRLF detected: $f"
    FAIL=1
  fi
done < <(find . -path ./.git -prune -o -type f \( -name '*.sh' -o -name '*.wpi' -o -name '*.env' -o -name '*.service' -o -name '*.logrotate' -o -name '*.md' \) -print0)

if [ $FAIL -eq 0 ]; then
  echo 'Encoding OK: no unexpected carriage returns.'
  exit 0
else
  echo 'Encoding check FAILED.'
  exit 1
fi
