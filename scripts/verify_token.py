"""Verify a bot token with getMe. Token comes from STDIN only.

Usage:  python3 scripts/verify_token.py < token.txt
The token is never written to disk, never printed, never logged.
Prints only the bot's username and id (or the failure reason).
"""

import json
import sys
import urllib.request


def main() -> int:
    token = sys.stdin.readline().strip()
    if not token:
        print("FAILED: no token on stdin")
        return 1
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/getMe", method="GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
    except Exception as exc:  # network / HTTP error
        print(f"FAILED: {exc}")
        return 1
    if not data.get("ok"):
        print(f"FAILED: {data.get('description', 'unknown error')}")
        return 1
    user = data["result"]
    print(
        f"OK username=@{user.get('username')} id={user.get('id')} "
        f"first_name={user.get('first_name')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
