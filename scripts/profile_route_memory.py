"""Measure app worker RSS at startup and during repeated/parallel route requests."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def working_set_mib() -> float:
    if sys.platform == "win32":
        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        psapi = ctypes.WinDLL("psapi")
        kernel = ctypes.WinDLL("kernel32")
        handle = kernel.OpenProcess(0x0400 | 0x0010, False, os.getpid())
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            raise OSError("GetProcessMemoryInfo failed")
        return counters.WorkingSetSize / (1024 * 1024)
    statm = Path("/proc/self/statm")
    if statm.exists():
        resident_pages = int(statm.read_text().split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    try:
        import psutil  # optional helper for non-Windows platforms
        return psutil.Process().memory_info().rss / (1024 * 1024)
    except ImportError as exc:
        raise RuntimeError("RSS sampling requires Windows process APIs, /proc, or optional psutil") from exc


def main() -> None:
    samples: list[float] = []
    stop = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            try:
                samples.append(working_set_mib())
            except Exception:
                pass
            stop.wait(0.025)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    startup_start = time.perf_counter()
    import app as webapp
    startup_seconds = time.perf_counter() - startup_start
    startup_rss = working_set_mib()

    places = {
        "Gopeshwar": (30.4182, 79.3321), "Auli": (30.5378, 79.5657),
        "Pokhari": (30.3826, 79.2126), "Karnaprayag": (30.2618, 79.2182),
        "Joshimath": (30.5556, 79.5613), "Chamoli": (30.4036, 79.3306),
        "Gairsain": (30.0546, 79.2900), "Nandprayag": (30.3279, 79.3214),
        "Nandanagar": (30.25848, 79.44812),
    }
    pairs = [
        ("Gopeshwar", "Auli"), ("Pokhari", "Karnaprayag"),
        ("Joshimath", "Chamoli"), ("Karnaprayag", "Gairsain"),
        ("Chamoli", "Gopeshwar"), ("Nandprayag", "Nandanagar"),
    ]
    route_statuses = []
    client = webapp.app.test_client()
    for _ in range(2):
        for source_name, destination_name in pairs:
            source, destination = places[source_name], places[destination_name]
            response = client.post("/api/find-route", json={
                "source_lat": source[0], "source_lon": source[1],
                "dest_lat": destination[0], "dest_lon": destination[1], "lambda": 0.5,
            })
            route_statuses.append(response.status_code)
            if response.status_code != 200:
                raise RuntimeError(f"Route request failed: {source_name} to {destination_name}: {response.get_json()}")

    concurrent_start = threading.Barrier(2)

    def concurrent_route() -> int:
        source, destination = places["Gopeshwar"], places["Auli"]
        with webapp.app.test_client() as parallel_client:
            concurrent_start.wait(timeout=10)
            return parallel_client.post("/api/find-route", json={
                "source_lat": source[0], "source_lon": source[1],
                "dest_lat": destination[0], "dest_lon": destination[1], "lambda": 0.5,
            }).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        concurrent_statuses = list(pool.map(lambda _: concurrent_route(), range(2)))
    stop.set()
    sampler.join(timeout=2)

    result = {
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "measurement": "local process resident working set (MiB); not Render production telemetry",
        "platform": sys.platform,
        "startup_seconds": round(startup_seconds, 2),
        "startup_rss_mib": round(startup_rss, 1),
        "peak_rss_mib": round(max(samples + [working_set_mib()]), 1),
        "final_rss_mib": round(working_set_mib(), 1),
        "graph_nodes": webapp.ROAD_GRAPH.number_of_nodes(),
        "graph_edges": webapp.ROAD_GRAPH.number_of_edges(),
        "retained_clipped_road_feature_cache": hasattr(webapp, "DISTRICT_ROADS_DATA"),
        "request_weight_mutation_fields_present": any(
            any(key in edge for key in ("weight", "risk_cost"))
            for _, _, edge in webapp.ROAD_GRAPH.edges(data=True)
        ),
        "sequential_route_requests": len(route_statuses),
        "sequential_route_http_statuses": route_statuses,
        "controlled_parallel_route_http_statuses": concurrent_statuses,
    }
    output_path = ROOT / "reports" / "route-memory-profile.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
