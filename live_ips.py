#!/usr/bin/env python3
import argparse
import ipaddress
import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


DEFAULT_INPUT = "IPs.txt"
DEFAULT_OUTPUT = "live_ips.txt"


def parse_targets(input_file: Path):
    targets = []
    seen = set()

    for line_no, raw_line in enumerate(input_file.read_text().splitlines(), start=1):
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue

        try:
            if "/" in line:
                network = ipaddress.ip_network(line, strict=False)
                hosts = network.hosts()
                if network.version == 4 and network.prefixlen == 32:
                    hosts = [network.network_address]
                elif network.version == 6 and network.prefixlen == 128:
                    hosts = [network.network_address]
            else:
                hosts = [ipaddress.ip_address(line)]
        except ValueError as exc:
            print(f"[!] Skipping invalid entry on line {line_no}: {line} ({exc})")
            continue

        for host in hosts:
            host_text = str(host)
            if host_text not in seen:
                seen.add(host_text)
                targets.append(host_text)

    return targets


def ping_host(host: str, timeout_ms: int) -> bool:
    system = platform.system().lower()

    if system == "windows":
        command = ["ping", "-n", "1", "-w", str(timeout_ms), host]
    else:
        timeout_seconds = max(1, int((timeout_ms + 999) / 1000))
        command = ["ping", "-c", "1", "-W", str(timeout_seconds), host]

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=(timeout_ms / 1000) + 1,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False

    return result.returncode == 0


def find_live_hosts(targets, workers: int, timeout_ms: int):
    live_hosts = []

    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_host = {
            executor.submit(ping_host, host, timeout_ms): host for host in targets
        }

        for future in as_completed(future_to_host):
            host = future_to_host[future]
            try:
                if future.result():
                    print(f"[+] Live: {host}")
                    live_hosts.append(ipaddress.ip_address(host))
            except Exception as exc:
                print(f"[!] Error checking {host}: {exc}")

    return [str(host) for host in sorted(live_hosts)]


def main():
    parser = argparse.ArgumentParser(
        description="Read IPs/subnets from Ips.txt and write live IPs to live_ips.txt."
    )
    parser.add_argument(
        "-i", "--input", default=DEFAULT_INPUT, help=f"Input file (default: {DEFAULT_INPUT})"
    )
    parser.add_argument(
        "-o",
        "--output",
        default=DEFAULT_OUTPUT,
        help=f"Output file for live IPs (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=int,
        default=1000,
        help="Ping timeout per host in milliseconds (default: 1000)",
    )
    parser.add_argument(
        "-w",
        "--workers",
        type=int,
        default=100,
        help="Number of parallel ping workers (default: 100)",
    )
    args = parser.parse_args()

    input_file = Path(args.input)
    output_file = Path(args.output)

    if not input_file.exists():
        raise SystemExit(f"[!] Input file not found: {input_file}")

    targets = parse_targets(input_file)
    if not targets:
        output_file.write_text("")
        print("[!] No valid targets found.")
        return

    print(f"[*] Checking {len(targets)} target(s)...")
    live_hosts = find_live_hosts(targets, max(1, args.workers), max(100, args.timeout))
    output_file.write_text("\n".join(live_hosts) + ("\n" if live_hosts else ""))

    print(f"[*] Done. Found {len(live_hosts)} live host(s).")
    print(f"[*] Results written to: {output_file}")


if __name__ == "__main__":
    main()
