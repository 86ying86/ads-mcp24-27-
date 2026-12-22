"""Check or explicitly restore private DACLs for the current ADS user."""
import argparse
import os
from pathlib import Path
import stat
import sys


def inspect_keys(directory: Path, repair: bool = False) -> int:
    import windows_security as security

    security.check_owner(directory)
    if not directory.is_dir():
        raise NotADirectoryError(directory)
    files = list(directory.iterdir())
    for path in files:
        security.check_owner(path)
        info = path.lstat()
        if path.suffix != ".key" or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PermissionError("Unexpected entry or linked file in session key directory")
    for path in [directory, *files]:
        if repair:
            security.restrict(path, directory=path == directory)
        else:
            security.verify(path)
    return len(files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repair", action="store_true", help="restore owner and SYSTEM access only")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Windows only")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compat/ads_mcp_repl"))
    try:
        count = inspect_keys(Path.home() / "hpeesof/de/sessions/keys", args.repair)
    except OSError as error:
        print(f"Session ACL check failed: {error}", file=sys.stderr)
        return 1
    print(f"Private session directory verified, {count} key file(s) checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
