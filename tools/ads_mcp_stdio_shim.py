"""Handle an early Antigravity discovery probe before starting a strict MCP server."""
import json
import subprocess
import sys


def first_message(source, output):
    for line in source:
        try:
            msg = json.loads(line)
        except (ValueError, UnicodeError):
            return line
        if not isinstance(msg, dict) or msg.get("method") != "server/discover":
            return line
        if "id" in msg:
            reply = {"jsonrpc": "2.0", "id": msg["id"],
                     "error": {"code": -32601, "message": "Method not found: server/discover"}}
            output.write(json.dumps(reply).encode() + b"\n")
            output.flush()
    return None


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit("Usage: ads_mcp_stdio_shim.py <server> [args...]")
    source = sys.stdin.buffer
    first = first_message(source, sys.stdout.buffer)
    if first is None:
        return 0
    # Child inherits stdout/stderr. Preserve any lines buffered alongside initialize.
    with subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE) as child:
        try:
            with child.stdin as stream:
                stream.write(first)
                stream.flush()
                for line in source:
                    stream.write(line)
                    stream.flush()
        except BrokenPipeError:
            return child.wait() or 1
        try:
            return child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            return child.wait() or 1


if __name__ == "__main__":
    raise SystemExit(main())
