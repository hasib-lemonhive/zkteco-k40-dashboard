#!/usr/bin/env python3
"""
ZKTeco Network Scanner
Scans the local network subnet(s) for active ZKTeco devices on port 4370.
"""

from concurrent.futures import ThreadPoolExecutor
import ipaddress
import re
import socket
import subprocess
import sys
import time

try:
    from zk import ZK
except ImportError:
    ZK = None


def get_local_ips():
    """Detects active IPv4 addresses on local network interfaces."""
    ips = set()
    try:
        if sys.platform == "win32":
            out = subprocess.check_output("ipconfig", text=True)
            for match in re.finditer(r"IPv4 Address[.\s]+:\s*([\d.]+)", out):
                ip = match.group(1).strip()
                if not ip.startswith("127."):
                    ips.add(ip)
        else:
            out = subprocess.check_output("ifconfig", text=True)
            for match in re.finditer(r"inet\s+([\d.]+)", out):
                ip = match.group(1).strip()
                if not ip.startswith("127.") and not ip.startswith("169.254."):
                    ips.add(ip)
    except Exception:
        pass

    # Fallback via UDP socket connection
    if not ips:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                ips.add(ip)
        except Exception:
            pass

    return sorted(list(ips))


def check_port(ip, port=4370, timeout=0.35):
    """Quickly tests if port 4370 is open on a given IP."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        res = s.connect_ex((ip, port))
        s.close()
        return res == 0
    except Exception:
        return False


def verify_zk_device(ip, port=4370):
    """Attempts ZK protocol handshake to retrieve device info."""
    if ZK is None:
        return {"ip": ip, "port": port, "verified": False}

    try:
        zk = ZK(ip, port=port, timeout=3, force_udp=False)
        conn = zk.connect()
        conn.read_sizes()
        info = {
            "ip": ip,
            "port": port,
            "verified": True,
            "device_name": conn.get_device_name() or "ZKTeco Device",
            "serial_number": conn.get_serialnumber() or "N/A",
            "firmware": conn.get_firmware_version() or "N/A",
            "mac": conn.get_mac() or "N/A",
            "records": conn.records or 0,
            "users": conn.users or 0,
            "fingers": conn.fingers or 0,
        }
        conn.disconnect()
        return info
    except Exception:
        # Retry with force_udp if TCP failed
        try:
            zk = ZK(ip, port=port, timeout=3, force_udp=True)
            conn = zk.connect()
            conn.read_sizes()
            info = {
                "ip": ip,
                "port": port,
                "verified": True,
                "device_name": conn.get_device_name() or "ZKTeco Device",
                "serial_number": conn.get_serialnumber() or "N/A",
                "firmware": conn.get_firmware_version() or "N/A",
                "mac": conn.get_mac() or "N/A",
                "records": conn.records or 0,
                "users": conn.users or 0,
                "fingers": conn.fingers or 0,
            }
            conn.disconnect()
            return info
        except Exception:
            return {"ip": ip, "port": port, "verified": False}


def scan_subnet(base_subnet, port=4370, max_workers=60):
    """Scans all 254 host addresses in a /24 subnet."""
    print(f"[*] Scanning subnet {base_subnet} on port {port}...")
    try:
        net = ipaddress.ip_network(base_subnet, strict=False)
        ips = [str(ip) for ip in net.hosts()]
    except Exception as e:
        print(f"[!] Invalid subnet: {e}")
        return []

    responsive_ips = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(check_port, ip, port): ip for ip in ips}
        for future in futures:
            ip = futures[future]
            try:
                if future.result():
                    responsive_ips.append(ip)
            except Exception:
                pass

    return responsive_ips


def main():
    print("=" * 60)
    print("        ZKTeco Network Device Finder")
    print("=" * 60)

    # 1. Determine subnets to scan
    subnets_to_scan = []

    if len(sys.argv) > 1:
        # Custom subnet passed by user, e.g. python find_zkteco.py 192.168.1.0/24
        for arg in sys.argv[1:]:
            if "/" not in arg:
                parts = arg.split(".")
                if len(parts) >= 3:
                    arg = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
            subnets_to_scan.append(arg)
    else:
        # Auto-detect local subnet(s)
        local_ips = get_local_ips()
        if local_ips:
            print(f"[+] Detected local machine IP(s): {', '.join(local_ips)}")
            for ip in local_ips:
                parts = ip.split(".")
                subnets_to_scan.append(f"{parts[0]}.{parts[1]}.{parts[2]}.0/24")
        else:
            print("[!] Could not auto-detect local IP. Defaulting to common subnets.")
            subnets_to_scan = ["192.168.1.0/24", "192.168.0.0/24", "192.168.10.0/24"]

    # Remove duplicates
    subnets_to_scan = list(dict.fromkeys(subnets_to_scan))

    start_time = time.time()
    found_devices = []

    for subnet in subnets_to_scan:
        responsive_ips = scan_subnet(subnet)
        for ip in responsive_ips:
            print(f"[+] Open port 4370 found at {ip}! Verifying ZKTeco protocol...")
            info = verify_zk_device(ip)
            found_devices.append(info)

    elapsed = round(time.time() - start_time, 2)
    print("\n" + "=" * 60)
    print(f"Scan finished in {elapsed}s.")
    print("=" * 60)

    if not found_devices:
        print("\n[!] No ZKTeco devices were found on the scanned subnet(s).")
        print("\nTroubleshooting Tips:")
        print("1. Ensure the K40 device is powered on and connected to the same Wi-Fi/router.")
        print("2. Check the physical device screen:")
        print("   -> Press 'M/OK' on the device keypad")
        print("   -> Go to 'Comm.' -> 'Ethernet'")
        print("   -> Check the IP Address and Gateway configured on the device.")
        print("3. If the device is on a different subnet, run:")
        print("   python find_zkteco.py <subnet>   (e.g., python find_zkteco.py 192.168.10.0/24)")
    else:
        print(f"\n[🎉] Found {len(found_devices)} responsive device(s):\n")
        for d in found_devices:
            print(f"  • IP Address    : {d['ip']}:{d['port']}")
            if d.get("verified"):
                print(f"    Device Model  : {d['device_name']}")
                print(f"    Serial Number : {d['serial_number']}")
                print(f"    Firmware      : {d['firmware']}")
                print(f"    MAC Address   : {d['mac']}")
                print(f"    Users Enrolled: {d['users']}")
                print(f"    Records Stored: {d['records']}")
            else:
                print("    Notice        : Port 4370 open, but ZK handshake could not be completed.")
            print("-" * 60)

        print("\nTo use this device in your dashboard:")
        print(f"Update K40_IP = \"{found_devices[0]['ip']}\" in sync_k40.py and dashboard/app.py")


if __name__ == "__main__":
    main()
