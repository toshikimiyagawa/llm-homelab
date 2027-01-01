#!/usr/bin/env bash
# Writes llm-homelab host status as node-exporter textfile metrics (issue #146).
#   llm_homelab_reboot_required          1 if a reboot is pending
#   llm_homelab_nvidia_driver_mismatch   1 if the loaded NVIDIA kernel module
#                                        differs from the installed module or
#                                        the userspace NVML library
# Inputs are overridable via environment variables for testing.
set -u

PROC_NVIDIA_VERSION="${PROC_NVIDIA_VERSION:-/proc/driver/nvidia/version}"
REBOOT_REQUIRED_FILE="${REBOOT_REQUIRED_FILE:-/var/run/reboot-required}"
TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/node_exporter/textfile_collector}"
MODINFO_VERSION_CMD="${MODINFO_VERSION_CMD:-modinfo -F version nvidia}"
NVML_LIB_GLOB="${NVML_LIB_GLOB:-/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.*.*}"
OUTPUT="${TEXTFILE_DIR}/llm_homelab_host_status.prom"

reboot_required=0
[ -e "$REBOOT_REQUIRED_FILE" ] && reboot_required=1

loaded=""
if [ -r "$PROC_NVIDIA_VERSION" ]; then
  loaded="$(awk 'NR == 1 { for (i = 1; i <= NF; i++) if ($i ~ /^[0-9]+\.[0-9]+(\.[0-9]+)*$/) { print $i; exit } }' "$PROC_NVIDIA_VERSION")"
fi

installed_module="$(bash -c "$MODINFO_VERSION_CMD" 2>/dev/null | head -n 1)"

userspace=""
# shellcheck disable=SC2086
for lib in $NVML_LIB_GLOB; do
  [ -e "$lib" ] || continue
  userspace="$(basename "$lib" | sed 's/^libnvidia-ml\.so\.//')"
done
userspace="$(printf '%s\n' "$userspace" | sort -V | tail -n 1)"

mismatch=0
if [ -z "$loaded" ] || [ "$loaded" != "$installed_module" ] || [ "$loaded" != "$userspace" ]; then
  mismatch=1
fi

mkdir -p "$TEXTFILE_DIR"
tmp="$(mktemp "${TEXTFILE_DIR}/.llm_homelab_host_status.XXXXXX")"
cat > "$tmp" <<METRICS
# HELP llm_homelab_reboot_required Whether the host has a pending reboot (/var/run/reboot-required).
# TYPE llm_homelab_reboot_required gauge
llm_homelab_reboot_required ${reboot_required}
# HELP llm_homelab_nvidia_driver_mismatch Whether the loaded NVIDIA kernel module differs from the installed module or userspace library.
# TYPE llm_homelab_nvidia_driver_mismatch gauge
llm_homelab_nvidia_driver_mismatch{loaded="${loaded}",installed_module="${installed_module}",userspace="${userspace}"} ${mismatch}
METRICS
chmod 0644 "$tmp"
mv -f "$tmp" "$OUTPUT"
