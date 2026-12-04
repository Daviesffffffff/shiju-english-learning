import argparse
import ipaddress
from pathlib import Path
from urllib.parse import urlsplit

parser = argparse.ArgumentParser()
parser.add_argument("--upload-size", action="store_true")
args = parser.parse_args()
config = Path(__file__).resolve().parents[1] / ".env"
if not config.exists():
    parser.error("copy .env.example to .env first")
values = {}
for line in config.read_text(encoding="utf-8-sig").splitlines():
    key, sep, value = line.partition("=")
    if sep and key.strip() in {"PUBLIC_BASE_URL", "MAX_UPLOAD_MB"}:
        values[key.strip()] = value.strip().strip("'\"")
if args.upload_size:
    try:
        size = int(values.get("MAX_UPLOAD_MB", "20"))
        if not 1 <= size <= 500:
            raise ValueError
    except ValueError:
        parser.error("MAX_UPLOAD_MB must be 1 to 500")
    print(size + 1)
else:
    try:
        base = urlsplit(values.get("PUBLIC_BASE_URL", ""))
        ip = ipaddress.IPv4Address(base.hostname)
        if base.scheme != "https" or base.netloc != str(ip) or base.path not in {"", "/"} or base.query or base.fragment:
            raise ValueError
        if not ip.is_global or ip.is_multicast:
            raise ValueError
    except ValueError:
        parser.error("PUBLIC_BASE_URL must be https:// followed by the actual fixed public IPv4")
    print(ip)
