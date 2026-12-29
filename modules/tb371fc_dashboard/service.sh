#!/system/bin/sh
MODDIR="${0%/*}"
CTRL="$MODDIR/bin/ctrl.sh"
CFG="/data/adb/tb371fc_dashboard.conf"
PID_FILE="/data/adb/.charge_meter.pid"

if [ -f "$PID_FILE" ]; then
  OLD_PID=$(cat "$PID_FILE" 2>/dev/null)
  case "$OLD_PID" in
    ''|*[!0-9]*) ;;
    *) [ -d "/proc/$OLD_PID" ] && kill "$OLD_PID" 2>/dev/null ;;
  esac
fi

(
  while [ "$(getprop sys.boot_completed)" != "1" ]; do
    sleep 3
  done
  sleep 8
  # Apply saved FPS once on boot
  if [ -f "$CFG" ]; then
    . "$CFG" 2>/dev/null || true
    [ -n "$FPS_MODE" ] && [ "$FPS_MODE" != "auto" ] && sh "$CTRL" set_fps "$FPS_MODE" >/dev/null 2>&1 || true
  fi
  # Zero-interference charge guard watcher:
  # When CHG_GUARD=0 & CHG_MANUAL_COOL=0 & CHG_THROTTLED=0, sleeps 30s with ZERO sysfs writes
  # so V2.5 SlateUSB/SlateICL/PPS charger negotiation runs 100% natively.
  while true; do
    CHG_GUARD=0; CHG_MANUAL_COOL=0; CHG_THROTTLED=0
    [ -f "$CFG" ] && . "$CFG" 2>/dev/null || true
    if [ "$CHG_GUARD" = "1" ] || [ "$CHG_MANUAL_COOL" = "1" ] || [ "$CHG_THROTTLED" = "1" ]; then
      sh "$CTRL" guard_tick >/dev/null 2>&1 || true
      sleep 10
    else
      sleep 30
    fi
  done
) </dev/null >/dev/null 2>&1 &
echo $! > "$PID_FILE"
