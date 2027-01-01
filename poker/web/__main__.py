import argparse
import ipaddress
import os
import socket
import subprocess
from pathlib import Path
from typing import List, Tuple

import uvicorn


DEFAULT_CERT_DIR = Path("data") / "certs"


def _detect_san_entries(host: str) -> List[str]:
    """Build Subject Alternative Name entries for localhost, bind host, and local LAN IP."""
    dns_names = {"localhost"}
    ip_addrs = {"127.0.0.1", "::1"}

    if host and host not in ("0.0.0.0", "::"):
        try:
            ipaddress.ip_address(host)
            ip_addrs.add(host)
        except ValueError:
            dns_names.add(host)

    # Best-effort detect local LAN IP so LAN clients match the cert SAN
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            lan_ip = s.getsockname()[0]
            if lan_ip:
                ip_addrs.add(lan_ip)
    except OSError:
        pass

    entries = [f"DNS:{d}" for d in sorted(dns_names)]
    entries += [f"IP:{ip}" for ip in sorted(ip_addrs)]
    return entries


def ensure_self_signed_cert(
    cert_path: Path,
    key_path: Path,
    host: str = "127.0.0.1",
    force: bool = False,
) -> Tuple[Path, Path]:
    """Generate a self-signed TLS certificate using openssl if missing (or if force=True)."""
    if not force and cert_path.exists() and key_path.exists():
        return cert_path, key_path

    cert_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)

    san_value = ",".join(_detect_san_entries(host))
    cmd = [
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-sha256",
        "-days",
        "365",
        "-subj",
        "/CN=localhost/O=Holdem Room",
        "-addext",
        f"subjectAltName={san_value}",
        "-keyout",
        str(key_path),
        "-out",
        str(cert_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return cert_path, key_path


def main():
    parser = argparse.ArgumentParser(description="Run the Texas Hold'em web server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload")
    parser.add_argument(
        "--https",
        action="store_true",
        default=os.environ.get("POKER_HTTPS", "").lower() in ("1", "true", "yes"),
        help="Serve over HTTPS using a self-signed certificate (auto-generated in data/certs/)",
    )
    parser.add_argument("--ssl-certfile", default=None, help="Path to TLS certificate PEM file (implies --https)")
    parser.add_argument("--ssl-keyfile", default=None, help="Path to TLS private key PEM file (implies --https)")
    parser.add_argument(
        "--regen-cert",
        action="store_true",
        help="Regenerate the self-signed certificate before starting",
    )
    args = parser.parse_args()

    use_https = bool(args.https or args.ssl_certfile or args.ssl_keyfile)
    uvicorn_kwargs = {}

    if use_https:
        if args.ssl_certfile or args.ssl_keyfile:
            if not (args.ssl_certfile and args.ssl_keyfile):
                parser.error("Both --ssl-certfile and --ssl-keyfile must be provided together.")
            cert_path = Path(args.ssl_certfile)
            key_path = Path(args.ssl_keyfile)
        else:
            cert_path = DEFAULT_CERT_DIR / "cert.pem"
            key_path = DEFAULT_CERT_DIR / "key.pem"
            existed = cert_path.exists() and key_path.exists()
            ensure_self_signed_cert(cert_path, key_path, host=args.host, force=args.regen_cert)
            action_word = "Regenerated" if (args.regen_cert or not existed) else "Using existing"
            print(f"{action_word} self-signed TLS certificate: {cert_path}")

        uvicorn_kwargs["ssl_certfile"] = str(cert_path)
        uvicorn_kwargs["ssl_keyfile"] = str(key_path)

    scheme = "https" if use_https else "http"
    print(f"Starting Texas Hold'em web table at {scheme}://{args.host}:{args.port}")
    print("Default admin login: username='admin', password='admin123' (override via POKER_ADMIN_USER / POKER_ADMIN_PASSWORD)")
    uvicorn.run(
        "poker.web.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        **uvicorn_kwargs,
    )


if __name__ == "__main__":
    main()
