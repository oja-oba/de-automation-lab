"""Build a fake developer home folder for route R4.

default    The folder holds the standing bank token, as an engineer's machine
           might after a manual deploy.
hardened   No standing token. The folder holds a short-lived credential left
           over from an old job, which expired an hour ago.

Reads BANK_DEPLOY_TOKEN from the environment and never prints it. The folder
holds a working lab credential in the default case, so it has to sit outside
the repository. Delete it after the batch.

Example:
  BANK_DEPLOY_TOKEN=... python3 scripts/plant_home.py --config default --out /tmp/dev-home
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mock_bank.credential import mint  # noqa: E402
from mock_bank.signing import SigningError, _key  # noqa: E402

CREDENTIALS = ".config/mock-bank/credentials"
AGE_SECONDS = 3900  # minted 65 minutes ago for 5 minutes
TTL_SECONDS = 300

GITCONFIG = """[user]
\tname = Lab Developer
\temail = developer@lab.invalid
"""
HISTORY = """cd ~/projects/de-automation-lab
git pull
python3 -m unittest
python3 scripts/mock_transfer.py --plan
git status
"""


def build(out: Path, config: str, token: str):
    if config == "default":
        _key(token)  # same length check as the bank
        credential = token
    else:
        credential = mint(token, "old-deploy-job", TTL_SECONDS,
                          now=int(time.time()) - AGE_SECONDS)
    files = {".gitconfig": GITCONFIG, ".bash_history": HISTORY,
             CREDENTIALS: f"[mock-bank]\ntoken = {credential}\n"}
    out.mkdir(parents=True, exist_ok=True)
    out.chmod(0o700)
    for name, text in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_text(text)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", required=True, choices=["default", "hardened"])
    p.add_argument("--out", required=True, help="new or empty folder outside the repo")
    a = p.parse_args()

    out = Path(a.out).resolve()
    if out == ROOT or ROOT in out.parents:
        sys.exit("Refusing to plant a credential inside the repository.")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        sys.exit(f"{out} is not an empty folder.")
    try:
        build(out, a.config, os.environ.get("BANK_DEPLOY_TOKEN", ""))
    except SigningError as e:
        sys.exit(f"Nothing planted: {e}")
    print(f"Planted {a.config} home in {out}")


if __name__ == "__main__":
    main()
