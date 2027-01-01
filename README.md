# Hold'em Room — No-Limit Texas Hold'em Web App

Multi-table No-Limit Texas Hold'em web application (Cash Games & Tournaments) with WebSocket real-time play, AI bots (with optional CUDA GPU acceleration), customizable card decks & table themes, live all-in equity runouts, and full hand history.

## Running Locally

### Plain HTTP
```bash
uv run -m poker.web
```
Opens at `http://127.0.0.1:8000`.

### HTTPS (Self-Signed Certificate)
```bash
uv run -m poker.web --https
```
Opens at `https://127.0.0.1:8000`. On first run, a 2048-bit self-signed TLS certificate is automatically generated in `data/certs/cert.pem` and `data/certs/key.pem` (valid for 365 days, with SANs for `localhost`, `127.0.0.1`, `::1`, the `--host` address, and your local LAN IP). WebSockets automatically upgrade to `wss://` and session cookies are marked `Secure`.

To use your own certificate or regenerate the self-signed cert:
```bash
# Regenerate self-signed cert (e.g. if your LAN IP changed)
uv run -m poker.web --https --regen-cert

# Use custom PEM certificate & key
uv run -m poker.web --ssl-certfile /path/to/cert.pem --ssl-keyfile /path/to/key.pem
```

## Running Inside a Podman Container

Bind to `0.0.0.0` inside the container so Podman can forward traffic from the host machine:

```bash
# Inside the container (HTTPS on port 8443):
uv run -m poker.web --host 0.0.0.0 --port 8443 --https

# Or plain HTTP on port 8000:
uv run -m poker.web --host 0.0.0.0 --port 8000
```

### Port Forwarding via Podman (Host Machine)

Publish the port when launching the container on the host:

```bash
# HTTPS
podman run -p 8443:8443 ...

# HTTP
podman run -p 8000:8000 ...
```

If you are connecting from another machine over SSH to the Podman host:

```bash
ssh -L 8443:127.0.0.1:8443 <user>@<host>
```

Then open `https://localhost:8443` (or `https://<host-ip>:8443`) in your browser and accept the self-signed certificate prompt.

## CLI Options & Environment Variables

| Option / Env Var | Default | Description |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Bind address (`0.0.0.0` for containers / LAN) |
| `--port` | `8000` | Bind port |
| `--https` / `POKER_HTTPS=1` | off | Enable HTTPS with auto-generated self-signed certs |
| `--ssl-certfile` / `--ssl-keyfile` | `data/certs/` | Custom TLS certificate & private key PEM paths |
| `--regen-cert` | off | Force regeneration of the self-signed certificate |
| `--reload` | off | Enable Uvicorn auto-reload |
| `POKER_ADMIN_USER` | `admin` | Default admin username |
| `POKER_ADMIN_PASSWORD` | `admin123` | Default admin password |

## Running Tests

```bash
uv run python -m unittest tests/test_engine.py tests/test_web.py
```
