#!/usr/bin/env python3
"""Install an extracted standalone bundle in a test HOME and drive its own MCP binary."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from mcp_test_client import invoke
from client_config import server_name
from package_release import verify
from setup_runtime import ROOT, atomic_json, corpus, bundled_python
from verify_protocol_matrix import Pipe


DEFAULT_ARCHIVE = ROOT / "dist" / (
    "ads_mcp_bridge-windows-x86_64.zip" if os.name == "nt" else "ads_mcp_bridge-standalone.tar.gz"
)


def extract_package(archive: Path, destination: Path) -> Path:
    """Unpack a locally built release into a fresh directory, preserving tar modes."""
    destination.mkdir()
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as bundle:
            seen = set()
            for member in bundle.infolist():
                # ZIP extraction silently rewrites some paths on Windows. Reject
                # ambiguous members before relying on the extracted checksums.
                name = member.filename.removesuffix("/")
                kind = stat.S_IFMT(member.external_attr >> 16)
                invalid_path = any(not part or part.endswith((" ", ".")) for part in name.split("/"))
                if (member.orig_filename != member.filename or invalid_path
                        or any(char in name for char in '\\:*?"<>|')
                        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                        or name.casefold() in seen):
                    raise ValueError(f"Invalid or duplicate ZIP member: {member.filename}")
                seen.add(name.casefold())
            bundle.extractall(destination)
    else:
        with tarfile.open(archive) as bundle:
            bundle.extractall(destination, filter="data")
    packages = list(destination.iterdir())
    if len(packages) != 1 or not packages[0].is_dir() or packages[0].is_symlink():
        raise RuntimeError("The archive must contain exactly one package directory")
    return packages[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE,
                        help="trusted local ZIP or tar.gz (defaults to this platform's release)")
    parser.add_argument("--ads-root", type=Path, required=True)
    parser.add_argument("--install-timeout", type=int, default=900 if os.name == "nt" else 120,
                        help="seconds per installation including local HTML indexing")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    if args.install_timeout <= 0:
        parser.error("--install-timeout must be positive")
    ads = args.ads_root.expanduser().resolve()
    stamp, _ = corpus.ads_version_of(ads)
    artifacts = ROOT / "work/engineering"
    artifacts.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="package-", dir=artifacts))
    home = directory / "home"
    home.mkdir()
    report = {"ads_root": str(ads), "ads_version": stamp, "test_directory": str(directory),
              "archive": args.archive.name}
    pipe = None
    status = 1
    try:
        report["archive_sha256"] = hashlib.sha256(args.archive.read_bytes()).hexdigest()
        package = extract_package(args.archive, directory / "unpacked")
        verify(package)
        if (package / "corpus").exists() or (package / "internal-notes").exists():
            raise RuntimeError("This check requires a standalone package without official documentation")
        registry = home / "hpeesof/config/eesof_addons.xml"
        registry.parent.mkdir(parents=True)
        registry.write_text('<EESof_Addons><!-- keep this comment -->'
                            '<Addon Name="unrelated" FilePath="keep.py" Enabled="0" Vendor="keep"/>'
                            '</EESof_Addons>')
        env = dict(os.environ)
        for key in tuple(env):
            if key.startswith("ADS_MCP_") or key == "_ADS_MCP_WORKER_SCRIPT":
                env.pop(key, None)
        if os.name == "nt":
            # Prevent a developer's profile, PYTHONPATH or locale from supplying
            # files that are missing from the standalone Windows package.
            env.pop("PYTHONPATH", None)
            env.pop("PYTHONHOME", None)
            env.update(HOME=str(home), USERPROFILE=str(home), PYTHONNOUSERSITE="1", PYTHONUTF8="1")
        setup = [sys.executable, str(package / "tools/setup_runtime.py"),
                 "--home", str(home), "--ads-root", str(ads)]
        for attempt in (1, 2):
            with (directory / f"install-{attempt}.log").open("w") as log:
                subprocess.run([*setup, "--require-remote"], env=env, cwd=package,
                               stdout=log, stderr=subprocess.STDOUT, check=True, timeout=args.install_timeout)
        configuration_path = home / f".config/ads-mcp/mcp-{stamp}.json"
        configuration = json.loads(configuration_path.read_text(encoding="utf-8"))
        server = configuration["mcpServers"][server_name(f"ads-{stamp}")]
        expected_python = str(bundled_python(ads))
        if server["env"]["ADS_MCP_PYTHON"] != expected_python:
            raise AssertionError("The installed configuration does not use this ADS's bundled Python")
        receipt = json.loads((home / f".config/ads-mcp/setup-{stamp}.json").read_text(encoding="utf-8"))
        report["documentation"] = receipt["documentation"]
        if receipt["documentation"]["backend"] == "index" and not receipt["documentation"]["reused"]:
            raise AssertionError("Reinstall rebuilt an unchanged documentation index")
        worker_cwd = directory / "worker"
        worker_cwd.mkdir()
        env.update(server["env"])
        env["ADS_MCP_WORKER_CWD"] = str(worker_cwd)
        pipe = Pipe([server["command"], *server["args"]], env, "extracted-package", cwd=package)
        handshake = pipe.initialize()
        if "result" not in handshake:
            raise RuntimeError(f"Package handshake failed: {handshake.get('error')}")
        tools = pipe.request("tools/list").get("result", {}).get("tools", [])
        expected = json.loads((ROOT / "tests/golden/tools_list.json").read_text(encoding="utf-8"))
        report["tools"] = sorted(tool["name"] for tool in tools)
        if report["tools"] != sorted(tool["name"] for tool in expected["tools"]):
            raise AssertionError("Packaged MCP tool names differ from the public contract")
        report["initialization"] = invoke(pipe, "start_local_session")
        execution = invoke(pipe, "execute_python", {"code":
            "import json, rpyc; print(json.dumps({'kernel': str(de.version()), 'rpyc': rpyc.__file__}))"})
        if not execution.get("success"):
            raise RuntimeError(execution.get("error", str(execution)))
        loaded = json.loads(execution["stdout"].splitlines()[-1])
        if loaded["kernel"] != stamp.split(".", 1)[0]:
            raise AssertionError("The packaged worker loaded a different ADS build")
        if not Path(loaded["rpyc"]).is_relative_to(package / "dependencies"):
            raise AssertionError("The package did not use its bundled public transport dependency")
        report["runtime"] = loaded
        if not invoke(pipe, "get_docs", {"path": ""}):
            raise AssertionError("The installed documentation index is empty")
        if not invoke(pipe, "search_docs", {"query": "workspace"}):
            raise AssertionError("The installed documentation search returned nothing")
        pipe.close()
        pipe = None
        configuration["mcpServers"]["unrelated"] = {"command": "preserve-this-server"}
        atomic_json(configuration_path, configuration)
        with (directory / "uninstall.log").open("w") as log:
            subprocess.run([sys.executable, str(package / "tools/setup_runtime.py"), "uninstall",
                            "--ads-root", str(ads), "--home", str(home)], env=env, cwd=package,
                           stdout=log, stderr=subprocess.STDOUT, timeout=30, check=True)
        remaining = json.loads(configuration_path.read_text(encoding="utf-8"))
        if remaining != {"mcpServers": {"unrelated": {"command": "preserve-this-server"}}}:
            raise AssertionError("Uninstall did not preserve an unrelated MCP server")
        addons = ET.parse(registry).getroot().findall("Addon")
        if len(addons) != 1 or addons[0].get("Name") != "unrelated" or addons[0].get("Vendor") != "keep":
            raise AssertionError("Uninstall did not preserve the pre-existing addon")
        report.update(status="PASS", python=expected_python, uninstall="unrelated settings preserved")
        status = 0
    except Exception as error:
        report.update(status="FAIL", error=f"{type(error).__name__}: {error}")
    finally:
        if pipe:
            pipe.close()
        atomic_json(artifacts / f"package-{stamp}.json", report)
        print(json.dumps(report, indent=2))
        if status == 0 and not args.keep:
            shutil.rmtree(directory)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
