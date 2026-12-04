import shutil
import subprocess
import re
from dataclasses import dataclass

from app.config import settings


COMMANDS: dict[str, tuple[str, ...]] = {
    "jobs_json": ("qstat", "-f", "-F", "json"),
    "jobs_text": ("qstat", "-f"),
    "queues_table": ("qstat", "-Q"),
    "queues_detail": ("qmgr", "-c", "list queue"),
    "server": ("qstat", "-Bf"),
    "nodes": ("pbsnodes", "-a"),
    "reservations": ("pbs_rstat", "-f"),
}


@dataclass
class CommandResult:
    operation: str
    command: tuple[str, ...]
    stdout: str
    stderr: str
    exit_code: int


class PBSCommandError(RuntimeError):
    def __init__(self, operation: str, message: str, *, exit_code: int | None = None, stderr: str = ""):
        self.operation = operation
        self.exit_code = exit_code
        self.stderr = _redact(stderr)
        detail = f"PBS operation '{operation}' failed: {message}"
        if self.stderr.strip():
            detail += f" ({self.stderr.strip()[:400]})"
        super().__init__(detail)


def _redact(text: str) -> str:
    text = re.sub(
        r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+",
        "Bearer [REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)\b(password|passwd|token|secret|authorization)\s*([:=])\s*([^\s,;]+)",
        r"\1\2[REDACTED]",
        text,
    )
    return text


class PBSCommandRunner:
    def __init__(self, timeout: float = settings.command_timeout):
        self.timeout = timeout

    def run(self, operation: str) -> CommandResult:
        if operation not in COMMANDS:
            raise ValueError(f"Unsupported PBS operation: {operation}")
        args = COMMANDS[operation]
        executable = shutil.which(args[0])
        if executable is None:
            raise PBSCommandError(operation, f"required client '{args[0]}' is not installed")
        command = (executable, *args[1:])
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PBSCommandError(operation, f"command timed out after {self.timeout:g}s") from exc
        except OSError as exc:
            raise PBSCommandError(operation, f"could not execute client: {exc}") from exc
        if result.returncode:
            raise PBSCommandError(
                operation,
                f"command exited with status {result.returncode}",
                exit_code=result.returncode,
                stderr=result.stderr,
            )
        return CommandResult(operation, command, result.stdout, result.stderr, result.returncode)
