import argparse
import re
import sys
import time
import urllib.error
import urllib.request
import subprocess


CLOUDFLARE_ERROR_RE = re.compile(r"error\\s*5(20|21|22)", re.IGNORECASE)


def check_url(url, timeout):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "bcc-cf-monitor/1.0"},
        method="GET",
    )
    start = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.getcode()
            headers = dict(response.getheaders())
            body = response.read(8192).decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        status = exc.code
        headers = dict(exc.headers or {})
        body = exc.read(8192).decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError) as exc:
        return {
            "ok": False,
            "error": f"DOWN: {exc}",
            "status": None,
            "elapsed_ms": int((time.time() - start) * 1000),
            "cf_ray": None,
        }

    elapsed_ms = int((time.time() - start) * 1000)
    cf_ray = headers.get("CF-RAY") or headers.get("Cf-Ray")
    cf_error = CLOUDFLARE_ERROR_RE.search(body or "") is not None
    is_5xx = status is not None and status >= 500
    ok = not (is_5xx or cf_error)
    reason = None
    if is_5xx:
        reason = f"HTTP {status}"
    elif cf_error:
        reason = "Cloudflare error 520/521/522 detected"

    return {
        "ok": ok,
        "error": reason,
        "status": status,
        "elapsed_ms": elapsed_ms,
        "cf_ray": cf_ray,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Check a URL for Cloudflare 5xx errors or downtime."
    )
    parser.add_argument(
        "url",
        nargs="?",
        default="https://bcc.wilgrafearriola.qzz.io/",
        help="URL to check (default: https://bcc.wilgrafearriola.qzz.io/)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="Request timeout in seconds (default: 10)",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Continuously monitor the URL.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=30,
        help="Seconds between checks when --watch is set (default: 30)",
    )
    parser.add_argument(
        "--restart-bat",
        default=r"C:\\Users\\TIR\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\start.bat",
        help="Path to start.bat to execute on FAIL/DOWN.",
    )
    args = parser.parse_args()

    def run_once():
        result = check_url(args.url, args.timeout)
        if result["ok"]:
            print(
                f"OK {args.url} status={result['status']} "
                f"elapsed_ms={result['elapsed_ms']} cf_ray={result['cf_ray'] or '-'}"
            )
            return 0
        if result["error"] and result["error"].startswith("DOWN"):
            print(
                f"DOWN {args.url} error={result['error']} "
                f"elapsed_ms={result['elapsed_ms']} cf_ray={result['cf_ray'] or '-'}"
            )
            subprocess.Popen(args.restart_bat, shell=True)
            return 2
        print(
            f"FAIL {args.url} reason={result['error']} status={result['status']} "
            f"elapsed_ms={result['elapsed_ms']} cf_ray={result['cf_ray'] or '-'}"
        )
        subprocess.Popen(args.restart_bat, shell=True)
        return 1

    if args.watch:
        while True:
            run_once()
            time.sleep(max(args.interval, 1))
    else:
        sys.exit(run_once())


if __name__ == "__main__":
    main()
