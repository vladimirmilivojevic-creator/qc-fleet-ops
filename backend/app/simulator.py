"""Simulated hardware. This is the only part that would be replaced by real collectors
(ping/SSH checks, SNMP on switches and PDUs, the FPGA controller's status API).

Readings are deterministic: the same node and tick always give the same numbers, which keeps tests stable.
"""

import random
from dataclasses import dataclass

from app.models import Fault, Node

# Normal operating values per node kind: metric -> (typical value, random spread).
# Rack figures follow the data-center spec of a 19-inch trapped-ion system:
# room temperature 22.0 +/- 1.5 °C, humidity below 60 %, total power below 2 kW.
PROFILES: dict[str, dict[str, tuple[float, float]]] = {
    "control_pc": {"cpu_pct": (28, 9), "mem_pct": (46, 4), "disk_pct": (62, 0.2), "temp_c": (47, 2)},
    "fpga_controller": {"board_temp_c": (52, 1.5), "clock_locked": (1, 0)},
    "switch": {"port_errors": (1, 1), "uplink_mbps": (420, 80)},
    "pdu": {"power_w": (1650, 40), "inlet_temp_c": (22.0, 0.3), "humidity_pct": (41, 2)},
}

# Health check performed for each node kind (shown in the UI next to the result).
HEALTH_CHECKS = {
    "control_pc": "ping + SSH + systemd unit artiq_master",
    "fpga_controller": "ping + core device RPC",
    "switch": "ping + SNMP sysUpTime",
    "pdu": "ping + SNMP outlet status",
}


@dataclass
class Reading:
    up: bool
    latency_ms: float | None
    values: dict[str, float]


def read_node(node: Node, tick: int, faults: list[Fault]) -> Reading:
    """Health check result and metrics of one node at one tick."""
    rng = random.Random(f"{node.hostname}:{tick}")
    active = {f.kind: f for f in faults if f.node_id == node.id and f.start_tick <= tick < f.end_tick}

    if "unreachable" in active:
        return Reading(up=False, latency_ms=None, values={})

    values = {}
    for metric, (typical, spread) in PROFILES[node.kind].items():
        value = typical + (node.id % 7) * spread * 0.3 + rng.uniform(-spread, spread)
        values[metric] = round(max(value, 0), 2)

    if "clock_unlock" in active:
        values["clock_locked"] = 0
    if "overheat" in active:
        values["inlet_temp_c"] = round(24.4 + rng.uniform(0, 0.6), 2)  # cooling problem in the rack row
    if "port_flap" in active:
        bad_phase = ((tick - active["port_flap"].start_tick) // 3) % 2 == 0  # 3 checks bad, 3 checks good
        values["port_errors"] = 180 if bad_phase else 2

    return Reading(up=True, latency_ms=round(0.3 + rng.uniform(0, 0.4), 2), values=values)


# The "Start simulated outage" button: (system, node kind, fault, start offset, duration in ticks, label).
OUTAGE_SCENARIO = [
    ("qc-inn-02", "fpga_controller", "clock_unlock", 1, 24, "FPGA controller lost its 10 MHz reference clock"),
    ("qc-inn-02", "pdu", "overheat", 2, 30, "Rack row cooling problem: inlet temperature rising"),
    ("qc-inn-03", "switch", "port_flap", 0, 36, "Flaky uplink cable: port errors come and go"),
]
