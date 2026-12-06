#!/usr/bin/env bash
set -euo pipefail

USERNAME=""
FULL_NAME=""
GROUP_NAME=""
REMOVE_GROUP_ONLY=false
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
        --remove-group-only)
            REMOVE_GROUP_ONLY=true
            shift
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
    GROUP_DISPLAY="${GROUP_NAME:-<all assigned groups>}"
    echo "[DRY-RUN] Linux Bash deprovision_user.sh"
    echo "[DRY-RUN] Target user '$USERNAME' (FullName='$DISPLAY_NAME')."
    echo "[DRY-RUN] Would remove '$USERNAME' from group(s) [$GROUP_DISPLAY]."
    if [[ "$REMOVE_GROUP_ONLY" == false ]]; then
        echo "[DRY-RUN] Would lock/expire Linux user account '$USERNAME'."
    fi
    exit 0
fi

if ! id "$USERNAME" >/dev/null 2>&1; then
    echo "Deprovisioning failed: Linux user '$USERNAME' not found." >&2
    exit 1
fi

if [[ -n "$GROUP_NAME" ]]; then
    IFS=',' read -ra GROUPS <<< "$GROUP_NAME"
    for RAW_GROUP in "${GROUPS[@]}"; do
        GROUP="$(echo "$RAW_GROUP" | xargs)"
        [[ -z "$GROUP" ]] && continue
        if getent group "$GROUP" >/dev/null 2>&1; then
            if id -nG "$USERNAME" | tr ' ' '\n' | grep -qx "$GROUP"; then
                gpasswd -d "$USERNAME" "$GROUP" >/dev/null
                echo "Removed user '$USERNAME' from group '$GROUP'."
            else
                echo "User '$USERNAME' is not a member of group '$GROUP'."
            fi
        else
            echo "Group '$GROUP' does not exist; skipping removal."
        fi
    done
elif [[ "$REMOVE_GROUP_ONLY" == false ]]; then
    PRIMARY_GROUP="$(id -gn "$USERNAME")"
    for GROUP in $(id -nG "$USERNAME"); do
        if [[ "$GROUP" != "$PRIMARY_GROUP" ]]; then
            gpasswd -d "$USERNAME" "$GROUP" >/dev/null || true
            echo "Removed user '$USERNAME' from group '$GROUP'."
        fi
    done
fi

if [[ "$REMOVE_GROUP_ONLY" == false ]]; then
    usermod -L -e 1 "$USERNAME"
    echo "Locked and expired Linux user account '$USERNAME'."
fi

exit 0
