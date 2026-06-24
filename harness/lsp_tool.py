"""Install a sandbox-local LSP helper for the shell-driven agent."""

from __future__ import annotations

import json
import shlex
from collections.abc import Awaitable
from dataclasses import dataclass

from harbor.environments.base import BaseEnvironment

TOOL_DIR = "/tmp/harness-tools"
TOOL_PATH = f"{TOOL_DIR}/harness-lsp"


@dataclass(frozen=True)
class LspToolInstallResult:
    status: str
    tool_path: str = TOOL_PATH
    message: str = ""


async def install_lsp_tool(environment: BaseEnvironment) -> LspToolInstallResult:
    """Install the harness-lsp helper inside the task sandbox."""
    script = lsp_tool_script()
    command = (
        f"mkdir -p {shlex.quote(TOOL_DIR)} && "
        f"cat > {shlex.quote(TOOL_PATH)} <<'PY'\n{script}\nPY\n"
        f"chmod +x {shlex.quote(TOOL_PATH)} && "
        f"ln -sf {shlex.quote(TOOL_PATH)} /usr/local/bin/harness-lsp 2>/dev/null || true\n"
        f"{shlex.quote(TOOL_PATH)} --self-test"
    )
    try:
        result = await _exec_environment(environment, command, timeout_sec=20)
    except Exception as exc:  # noqa: BLE001 - LSP is an optional affordance.
        return LspToolInstallResult(status="error", message=str(exc))
    if result.return_code != 0:
        message = "\n".join(part for part in [result.stdout, result.stderr] if part)
        return LspToolInstallResult(status="degraded", message=message.strip())
    return LspToolInstallResult(status="ok", message=(result.stdout or "").strip())


def lsp_tool_guidance(install_result: LspToolInstallResult | None = None) -> str:
    """Return prompt-ready usage guidance for the installed LSP helper."""
    status = install_result.status if install_result else "unknown"
    path = install_result.tool_path if install_result else TOOL_PATH
    return (
        "LSP tool guidance:\n"
        f"- `harness-lsp` is installed at `{path}` (status: {status}).\n"
        "- Use it when a task needs cross-file code understanding, type-aware navigation, "
        "API rename checks, or diagnostics beyond text search.\n"
        "- Available commands: `harness-lsp diagnostics [path]`, "
        "`harness-lsp symbols <file>`, `harness-lsp definition <file:line:col>`, "
        "`harness-lsp references <file:line:col>`, `harness-lsp hover <file:line:col>`.\n"
        "- If it reports `degraded`, fall back to targeted `rg`, compiler, type checker, "
        "or project test commands."
    )


def lsp_tool_script() -> str:
    """Return the standalone Python script written into the sandbox."""
    return r'''#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlparse


REQUEST_TIMEOUT_SEC = 8.0


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--self-test":
        print(json.dumps({"status": "ok", "tool": "harness-lsp"}))
        return 0
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print_usage()
        return 0

    command = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else None
    root = find_project_root(Path.cwd())

    if command == "diagnostics":
        print_json(run_diagnostics(root, Path(target).resolve() if target else None))
        return 0

    if command not in {"symbols", "definition", "references", "hover"}:
        print_json({"status": "error", "error": f"unknown command: {command}"})
        return 2
    if not target:
        print_json({"status": "error", "error": f"{command} requires a file or file:line:col target"})
        return 2

    location = parse_location(target)
    language = detect_language(root, location["path"])
    server = language_server(language)
    if not server:
        print_json(degraded(language, root))
        return 0

    client = LspClient(server, root)
    try:
        client.start()
        client.initialize()
        if command == "symbols":
            result = client.request(
                "textDocument/documentSymbol",
                {"textDocument": {"uri": path_to_uri(location["path"])}},
            )
        else:
            params = {
                "textDocument": {"uri": path_to_uri(location["path"])},
                "position": {"line": location["line"] - 1, "character": location["col"] - 1},
            }
            if command == "references":
                params["context"] = {"includeDeclaration": True}
            result = client.request(f"textDocument/{command}", params)
        print_json({"status": "ok", "language": language, "server": server, "result": normalize(result)})
        return 0
    except Exception as exc:
        print_json({"status": "degraded", "language": language, "error": str(exc), **fallbacks(root)})
        return 0
    finally:
        client.stop()


def print_usage() -> None:
    print("Usage: harness-lsp diagnostics [path] | symbols <file> | definition|references|hover <file:line:col>")


def print_json(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def find_project_root(cwd: Path) -> Path:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True, stderr=subprocess.DEVNULL)
        return Path(out.strip()).resolve()
    except Exception:
        pass
    for parent in [cwd, *cwd.parents]:
        if any((parent / marker).exists() for marker in ["pyproject.toml", "package.json", "go.mod", "Cargo.toml"]):
            return parent
    return cwd


def detect_language(root: Path, path: Path | None) -> str:
    suffix = path.suffix if path else ""
    if suffix in {".py", ".pyi"} or (root / "pyproject.toml").exists():
        return "python"
    if suffix in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"} or (root / "package.json").exists():
        return "typescript"
    if suffix == ".go" or (root / "go.mod").exists():
        return "go"
    if suffix == ".rs" or (root / "Cargo.toml").exists():
        return "rust"
    return "unknown"


def language_server(language: str) -> list[str] | None:
    if language == "python" and shutil.which("pyright-langserver"):
        return ["pyright-langserver", "--stdio"]
    if language == "typescript" and shutil.which("typescript-language-server"):
        return ["typescript-language-server", "--stdio"]
    if language == "go" and shutil.which("gopls"):
        return ["gopls"]
    if language == "rust" and shutil.which("rust-analyzer"):
        return ["rust-analyzer"]
    return None


def run_diagnostics(root: Path, target: Path | None):
    language = detect_language(root, target)
    if language == "python" and shutil.which("pyright"):
        return run_command(["pyright", "--outputjson", str(target or root)], root)
    if language == "typescript":
        if shutil.which("tsc"):
            return run_command(["tsc", "--noEmit", "--pretty", "false"], root)
        if shutil.which("npx"):
            return run_command(["npx", "tsc", "--noEmit", "--pretty", "false"], root)
    if language == "go" and shutil.which("go"):
        return run_command(["go", "test", "./..."], root)
    if language == "rust" and shutil.which("cargo"):
        return run_command(["cargo", "check"], root)
    return degraded(language, root)


def run_command(args: list[str], root: Path):
    proc = subprocess.run(args, cwd=root, text=True, capture_output=True, timeout=30, check=False)
    return {
        "status": "ok" if proc.returncode == 0 else "diagnostics_failed",
        "command": args,
        "return_code": proc.returncode,
        "stdout": proc.stdout[-8000:],
        "stderr": proc.stderr[-8000:],
    }


def degraded(language: str, root: Path):
    return {"status": "degraded", "language": language, **fallbacks(root)}


def fallbacks(root: Path):
    commands = ["rg --files", "rg '<symbol-or-error>' ."]
    if (root / "pyproject.toml").exists():
        commands.extend(["python -m py_compile <file.py>", "pytest <target>"])
    if (root / "package.json").exists():
        commands.extend(["npm run", "npx tsc --noEmit"])
    if (root / "go.mod").exists():
        commands.append("go test ./...")
    if (root / "Cargo.toml").exists():
        commands.append("cargo check")
    return {"fallback_commands": commands}


def parse_location(raw: str):
    path_text = raw
    line = 1
    col = 1
    parts = raw.rsplit(":", 2)
    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
        path_text, line_text, col_text = parts
        line = max(1, int(line_text))
        col = max(1, int(col_text))
    return {"path": Path(path_text).resolve(), "line": line, "col": col}


def path_to_uri(path: Path) -> str:
    return "file://" + quote(str(path))


def uri_to_path(uri: str) -> str:
    parsed = urlparse(uri)
    return unquote(parsed.path)


def normalize(value):
    if isinstance(value, dict):
        if "uri" in value:
            value = dict(value)
            value["path"] = uri_to_path(value["uri"])
        return {key: normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    return value


class LspClient:
    def __init__(self, server: list[str], root: Path):
        self.server = server
        self.root = root
        self.proc = None
        self.next_id = 1

    def start(self):
        self.proc = subprocess.Popen(
            self.server,
            cwd=self.root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def stop(self):
        if not self.proc:
            return
        try:
            self.notify("shutdown", None)
            self.proc.terminate()
            self.proc.wait(timeout=1)
        except Exception:
            self.proc.kill()

    def initialize(self):
        self.request(
            "initialize",
            {
                "processId": os.getpid(),
                "rootUri": path_to_uri(self.root),
                "capabilities": {},
            },
        )
        self.notify("initialized", {})

    def notify(self, method: str, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params):
        request_id = self.next_id
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.time() + REQUEST_TIMEOUT_SEC
        while time.time() < deadline:
            message = self._read_message(deadline)
            if not message:
                continue
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result")
        raise TimeoutError(f"LSP request timed out: {method}")

    def _send(self, payload):
        body = json.dumps(payload).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        self.proc.stdin.write(header + body)
        self.proc.stdin.flush()

    def _read_message(self, deadline: float):
        header = b""
        while b"\r\n\r\n" not in header and time.time() < deadline:
            ready, _, _ = select.select([self.proc.stdout], [], [], max(0.0, deadline - time.time()))
            if not ready:
                return None
            chunk = self.proc.stdout.read(1)
            if not chunk:
                return None
            header += chunk
        length = None
        for line in header.decode("ascii", errors="replace").split("\r\n"):
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1].strip())
        if length is None:
            return None
        body = b""
        while len(body) < length and time.time() < deadline:
            ready, _, _ = select.select([self.proc.stdout], [], [], max(0.0, deadline - time.time()))
            if not ready:
                return None
            body += self.proc.stdout.read(length - len(body))
        if len(body) != length:
            return None
        return json.loads(body.decode("utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())
'''


async def _exec_environment(environment: BaseEnvironment, command: str, *, timeout_sec: int):
    result = environment.exec(command, timeout_sec=timeout_sec)
    if isinstance(result, Awaitable):
        return await result
    return result
