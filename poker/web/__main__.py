import argparse
import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Run the Texas Hold'em web server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload")
    args = parser.parse_args()

    print(f"Starting Texas Hold'em web table at http://{args.host}:{args.port}")
    print("Default admin login: username='admin', password='admin123' (override via POKER_ADMIN_USER / POKER_ADMIN_PASSWORD)")
    uvicorn.run(
        "poker.web.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
