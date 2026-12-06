#!/usr/bin/env bash
set -euo pipefail

USERNAME=""
FULL_NAME=""
GROUP_NAME=""
DRY_RUN=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --username)
            USERNAME="${2:-}"
            shift 2
            ;;
        --full-name)
            FULL_NAME="${2:-}"
            shift 2
            ;;
        --group-name)
            GROUP_NAME="${2:-}"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        *)
            echo "Unknown parameter: $1" >&2
            exit 2
            ;;
    esac
done

if [[ -z "$USERNAME" ]]; then
    echo "Error: --username is required." >&2
    exit 2
fi

DISPLAY_NAME="${FULL_NAME:-$USERNAME}"

if [[ "$DRY_RUN" == true ]]; then
    GROUP_DISPLAY="${GROUP_NAME:-<none>}"
    echo "[DRY-RUN] Linux Bash provision_user.sh"
    echo "[DRY-RUN] Would ensure Linux user '$USERNAME' (FullName='$DISPLAY_NAME') exists and is unlocked."
    echo "[DRY-RUN] Would ensure Linux group(s) [$GROUP_DISPLAY] exist and add '$USERNAME' as member."
    exit 0
fi

if ! id "$USERNAME" >/dev/null 2>&1; then
    useradd -m -c "$DISPLAY_NAME" "$USERNAME"
    echo "Created Linux user '$USERNAME' ($DISPLAY_NAME)."
else
    usermod -U "$USERNAME" >/dev/null 2>&1 || true
    echo "Linux user '$USERNAME' already exists and is active."
fi

if [[ -n "$GROUP_NAME" ]]; then
    IFS=',' read -ra GROUPS <<< "$GROUP_NAME"
    for RAW_GROUP in "${GROUPS[@]}"; do
        GROUP="$(echo "$RAW_GROUP" | xargs)"
        [[ -z "$GROUP" ]] && continue
        if ! getent group "$GROUP" >/dev/null 2>&1; then
            groupadd "$GROUP"
            echo "Created Linux group '$GROUP'."
        fi
        usermod -aG "$GROUP" "$USERNAME"
        echo "Added user '$USERNAME' to group '$GROUP'."
    done
fi

exit 0
