"""Connection-burst test for the mqtt_synlimit kernel module.

Opens many TCP connections to the broker port all at once and
counts how many succeed vs. time out. Run it against OUR OWN VM only.

    # terminal 1: a test listener (only if Mosquitto is not running on 8883)
    python3 tests/syn_burst.py --serve --port 8883
    # terminal 2: the burst
    python3 tests/syn_burst.py --host 127.0.0.1 --port 8883 --count 50
    python3 tests/syn_burst.py --host ::1 --port 8883 --count 50   # IPv6

Expected:
  module NOT loaded -> 50 connected, 0 blocked
  module loaded     -> about max_syn (10) connected, the rest dropped,
                       and `dmesg | grep mqtt_synlimit` shows a DROP line
"""
import argparse
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor


def serve(port):
    # Large backlog so the listener itself never refuses a burst.
    # Dual-stack: one socket accepts both IPv4 and IPv6 (::1) connections.
    srv = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    srv.bind(("::", port))
    srv.listen(256)
    print(f"test listener on port {port}, Ctrl+C to stop")
    try:
        while True:
            conn, _ = srv.accept()
            conn.close()
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()


def burst(host, port, count, timeout):
    # All threads wait at a barrier, then connect at the same moment, so the
    # whole burst lands inside one rate-limit window.
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    barrier = threading.Barrier(count)

    def attempt(_):
        s = socket.socket(family, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            barrier.wait()
            s.connect((host, port))
            return "connected"
        except socket.timeout:
            # No answer at all: the SYN was silently dropped (kernel module).
            return "dropped"
        except ConnectionRefusedError:
            # The host answered with RST: nothing is listening on the port.
            return "refused"
        except OSError:
            return "other"
        finally:
            s.close()

    start = time.time()
    with ThreadPoolExecutor(max_workers=count) as pool:
        results = list(pool.map(attempt, range(count)))
    n = {k: results.count(k) for k in ("connected", "dropped", "refused", "other")}
    print(f"{count} attempts in {time.time() - start:.2f}s: "
          f"{n['connected']} connected, {n['dropped']} dropped (timed out)"
          + (f", {n['refused']} refused" if n["refused"] else "")
          + (f", {n['other']} other errors" if n["other"] else ""))
    if n["refused"]:
        print("  note: 'refused' means no listener on that port/address - not the kernel module")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--serve", action="store_true", help="run a test listener instead")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8883)
    p.add_argument("--count", type=int, default=50)
    p.add_argument("--timeout", type=float, default=0.5)
    a = p.parse_args()
    if a.serve:
        serve(a.port)
    else:
        burst(a.host, a.port, a.count, a.timeout)


if __name__ == "__main__":
    main()
