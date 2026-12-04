#!/usr/bin/env python3
"""Ansible dynamic inventory: the quantum computer nodes come from the Fleet Ops API.

    export FLEET_OPS_URL=https://fleet-ops.dc.local
    export FLEET_OPS_USER=viewer@fleet.demo FLEET_OPS_PASSWORD=...
    ansible-inventory --graph

Groups: control_pcs, fpga_controllers, switches, pdus, production, lab, and one group
per system (qc_inn_01, ...). Host variables: ansible_host, qc_system, node_kind,
current_version. Without FLEET_OPS_URL the inventory is empty, so syntax checks in CI
work without a running API.
"""

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

EMPTY = {"_meta": {"hostvars": {}}}
TIMEOUT = 30


def login(base: str, user: str, password: str) -> str:
    body = urllib.parse.urlencode({"username": user, "password": password}).encode()
    with urllib.request.urlopen(f"{base}/api/auth/login", data=body, timeout=TIMEOUT) as response:
        return json.load(response)["access_token"]


def fetch_inventory(base: str, token: str) -> dict:
    request = urllib.request.Request(f"{base}/api/inventory/ansible", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.load(response)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true", help="print the whole inventory (default)")
    parser.add_argument("--host", help="host variables; they are already in _meta, so this is empty")
    args = parser.parse_args()

    if args.host:
        print("{}")
        return 0

    base = os.environ.get("FLEET_OPS_URL", "").rstrip("/")
    if not base:
        print("fleet_ops.py: FLEET_OPS_URL is not set, returning an empty inventory", file=sys.stderr)
        print(json.dumps(EMPTY))
        return 0

    try:
        token = login(base, os.environ["FLEET_OPS_USER"], os.environ["FLEET_OPS_PASSWORD"])
        inventory = fetch_inventory(base, token)
    except KeyError as missing:
        print(f"fleet_ops.py: environment variable {missing} is not set", file=sys.stderr)
        return 1
    except OSError as error:  # URLError and HTTPError are OSErrors
        print(f"fleet_ops.py: cannot read the inventory from {base}: {error}", file=sys.stderr)
        return 1

    print(json.dumps(inventory, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
