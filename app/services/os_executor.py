"""Cross-platform OS script executor for user provisioning and deprovisioning."""

import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_SCRIPTS_DIR = BASE_DIR / "scripts"
DEFAULT_TIMEOUT_SECONDS = 30

ExecutionAction = Literal["provision", "deprovision"]
ExecutionStatus = Literal["SIMULATED", "SUCCESS", "FAILED"]


class ExecutionResult(BaseModel):
    """Structured outcome of an OS user lifecycle script execution."""

    success: bool
    dry_run: bool
    status: ExecutionStatus
    os_type: str
    action: ExecutionAction
    script_path: str
    command: list[str]
    command_str: str
    returncode: int
    stdout: str
    stderr: str


def is_dry_run(override: bool | None = None) -> bool:
    """Return effective DRY_RUN flag from override or environment variable."""
    if override is not None:
        return override
    return os.getenv("DRY_RUN", "True").strip().lower() in ("true", "1", "yes", "on")


def detect_os(os_override: str | None = None) -> str:
    """Detect host operating system name (Windows, Linux, Darwin, etc.)."""
    if os_override:
        return os_override
    return platform.system()


def _validate_param(value: str, field_name: str, allow_empty: bool = False) -> str:
    """Reject empty required inputs or control characters in script parameters."""
    cleaned = value.strip()
    if not allow_empty and not cleaned:
        raise ValueError(f"Parameter '{field_name}' must not be empty.")
    if any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        raise ValueError(f"Parameter '{field_name}' contains invalid control characters.")
    return cleaned


def _format_command(command: list[str], os_type: str) -> str:
    """Format a command list into a readable shell command string."""
    if os_type == "Windows":
        return subprocess.list2cmdline(command)
    return shlex.join(command)


def _build_command(
    action: ExecutionAction,
    username: str,
    full_name: str,
    group_name: str,
    os_type: str,
    scripts_dir: Path,
    remove_group_only: bool = False,
) -> tuple[Path, list[str]]:
    """Resolve script path and build the OS-specific subprocess argument list."""
    script_stem = "provision_user" if action == "provision" else "deprovision_user"

    if os_type == "Windows":
        script_path = scripts_dir / f"{script_stem}.ps1"
        shell_bin = shutil.which("powershell") or shutil.which("pwsh") or "powershell.exe"
        command = [
            shell_bin,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-Username",
            username,
            "-FullName",
            full_name,
            "-GroupName",
            group_name,
        ]
        if action == "deprovision" and remove_group_only:
            command.append("-RemoveGroupOnly")
        return script_path, command

    if os_type in ("Linux", "Darwin"):
        script_path = scripts_dir / f"{script_stem}.sh"
        bash_bin = shutil.which("bash") or "/bin/bash"
        command = [
            bash_bin,
            str(script_path),
            "--username",
            username,
            "--full-name",
            full_name,
            "--group-name",
            group_name,
        ]
        if action == "deprovision" and remove_group_only:
            command.append("--remove-group-only")
        return script_path, command

    raise OSError(f"Unsupported host operating system: {os_type}")


def execute_lifecycle_script(
    action: ExecutionAction,
    username: str,
    full_name: str = "",
    group_name: str = "",
    *,
    remove_group_only: bool = False,
    dry_run: bool | None = None,
    scripts_dir: Path | None = None,
    os_override: str | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> ExecutionResult:
    """Execute or simulate the OS provisioning/deprovisioning script cleanly."""
    clean_user = _validate_param(username, "username")
    clean_full_name = _validate_param(full_name, "full_name", allow_empty=True)
    clean_group = _validate_param(group_name, "group_name", allow_empty=True)

    effective_dry_run = is_dry_run(dry_run)
    os_type = detect_os(os_override)
    target_scripts_dir = scripts_dir or DEFAULT_SCRIPTS_DIR

    try:
        script_path, command = _build_command(
            action=action,
            username=clean_user,
            full_name=clean_full_name,
            group_name=clean_group,
            os_type=os_type,
            scripts_dir=target_scripts_dir,
            remove_group_only=remove_group_only,
        )
    except OSError as exc:
        return ExecutionResult(
            success=False,
            dry_run=effective_dry_run,
            status="FAILED",
            os_type=os_type,
            action=action,
            script_path="",
            command=[],
            command_str="",
            returncode=-1,
            stdout="",
            stderr=str(exc),
        )

    command_str = _format_command(command, os_type)

    if effective_dry_run:
        simulated_lines = [
            f"[DRY-RUN] Simulated '{action}' execution on {os_type}.",
            f"[DRY-RUN] Target user='{clean_user}', full_name='{clean_full_name or clean_user}', group='{clean_group or '<none>'}'.",
            f"[DRY-RUN] Command: {command_str}",
        ]
        return ExecutionResult(
            success=True,
            dry_run=True,
            status="SIMULATED",
            os_type=os_type,
            action=action,
            script_path=str(script_path),
            command=command,
            command_str=command_str,
            returncode=0,
            stdout="\n".join(simulated_lines),
            stderr="",
        )

    if not script_path.is_file():
        return ExecutionResult(
            success=False,
            dry_run=False,
            status="FAILED",
            os_type=os_type,
            action=action,
            script_path=str(script_path),
            command=command,
            command_str=command_str,
            returncode=-1,
            stdout="",
            stderr=f"Script file not found: {script_path}",
        )

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        succeeded = completed.returncode == 0
        return ExecutionResult(
            success=succeeded,
            dry_run=False,
            status="SUCCESS" if succeeded else "FAILED",
            os_type=os_type,
            action=action,
            script_path=str(script_path),
            command=command,
            command_str=command_str,
            returncode=completed.returncode,
            stdout=completed.stdout.strip(),
            stderr=completed.stderr.strip(),
        )
    except subprocess.TimeoutExpired as exc:
        return ExecutionResult(
            success=False,
            dry_run=False,
            status="FAILED",
            os_type=os_type,
            action=action,
            script_path=str(script_path),
            command=command,
            command_str=command_str,
            returncode=-1,
            stdout=(exc.stdout or "").strip() if isinstance(exc.stdout, str) else "",
            stderr=f"Script execution timed out after {timeout_seconds} seconds.",
        )
    except OSError as exc:
        return ExecutionResult(
            success=False,
            dry_run=False,
            status="FAILED",
            os_type=os_type,
            action=action,
            script_path=str(script_path),
            command=command,
            command_str=command_str,
            returncode=-1,
            stdout="",
            stderr=f"Failed to launch subprocess: {exc}",
        )


def provision_user(
    username: str,
    full_name: str,
    group_name: str,
    *,
    dry_run: bool | None = None,
    scripts_dir: Path | None = None,
) -> ExecutionResult:
    """Provision a user account and assign OS group membership."""
    return execute_lifecycle_script(
        action="provision",
        username=username,
        full_name=full_name,
        group_name=group_name,
        dry_run=dry_run,
        scripts_dir=scripts_dir,
    )


def deprovision_user(
    username: str,
    full_name: str = "",
    group_name: str = "",
    *,
    remove_group_only: bool = False,
    dry_run: bool | None = None,
    scripts_dir: Path | None = None,
) -> ExecutionResult:
    """Deprovision a user account or revoke OS group membership."""
    return execute_lifecycle_script(
        action="deprovision",
        username=username,
        full_name=full_name,
        group_name=group_name,
        remove_group_only=remove_group_only,
        dry_run=dry_run,
        scripts_dir=scripts_dir,
    )
