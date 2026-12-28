#!/system/bin/sh
# TB371FC Bootloop Guard v1.2 — Boot-clear + Runtime Deadlock Self-Recovery
# Zero wakelock: sleeps in 30s intervals (freezes during deep sleep = 0% battery overhead).
# Recovers from:
#   1) Runtime system_server / PowerManagerService Watchdog death loop (>=120s dead or 3 restarts)
#   2) Kernel autosuspend D-state deadlock on rtnl_lock / pm_suspend (e.g. ath11k_mac_txpower_recalc)
# Uses sync + sysrq(s->u->b) to bypass device_shutdown() which would otherwise hang on rtnl_lock.

LOG_FILE="/data/adb/bootloop_guard.log"
COUNT_FILE="/data/adb/.bootloop_guard_count"
PID_FILE="/data/adb/.runtime_guard.pid"
LAST_TS_FILE="/data/adb/.runtime_guard_last_ts"

# Replace any prior runtime guard instance (allows live reload without reboot)
if [ -f "$PID_FILE" ]; then
  OLD_PID=$(cat "$PID_FILE" 2>/dev/null)
  case "$OLD_PID" in
    ''|*[!0-9]*) ;;
    *) [ -d "/proc/$OLD_PID" ] && kill "$OLD_PID" 2>/dev/null ;;
  esac
fi

trim_log() {
  [ -f "$LOG_FILE" ] || return
  lines=$(wc -l < "$LOG_FILE" 2>/dev/null)
  case "$lines" in
    ''|*[!0-9]*) return ;;
  esac
  if [ "$lines" -gt 200 ]; then
    tail -n 100 "$LOG_FILE" > "${LOG_FILE}.tmp" 2>/dev/null && mv "${LOG_FILE}.tmp" "$LOG_FILE"
  fi
}

check_suspend_deadlock() {
  susp_pid=$(pidof android.system.suspend-service 2>/dev/null | awk '{print $1}')
  [ -n "$susp_pid" ] || return 1
  for t in /proc/"$susp_pid"/task/*; do
    [ -r "$t/status" ] || continue
    if grep -q '^State:[[:space:]]*D' "$t/status" 2>/dev/null; then
      if grep -qE 'rtnl_lock|pm_suspend' "$t/stack" 2>/dev/null; then
        return 0
      fi
    fi
  done
  return 1
}

do_runtime_recovery() {
  reason="$1"
  now=$(date +%s 2>/dev/null)
  case "$now" in ''|*[!0-9]*) now=0 ;; esac

  last_ts=0
  [ -f "$LAST_TS_FILE" ] && last_ts=$(cat "$LAST_TS_FILE" 2>/dev/null)
  case "$last_ts" in ''|*[!0-9]*) last_ts=0 ;; esac

  # 10-minute cooldown prevents any possible reboot storm
  if [ "$now" -gt 0 ] && [ "$last_ts" -gt 0 ] && [ "$now" -ge "$last_ts" ] && [ $((now - last_ts)) -lt 600 ]; then
    echo "$(date) runtime-guard SKIP ($reason): cooldown active ($((now - last_ts))s < 600s)" >> "$LOG_FILE"
    trim_log
    sync
    exit 0
  fi

  [ "$now" -gt 0 ] && echo "$now" > "$LAST_TS_FILE"

  cap=$(cat /sys/class/power_supply/mm8013/capacity 2>/dev/null)
  up=$(uptime 2>/dev/null)
  ss_now=$(pidof system_server 2>/dev/null)
  susp_now=$(pidof android.system.suspend-service 2>/dev/null | awk '{print $1}')

  {
    echo "========================================"
    echo "$(date) runtime-guard TRIGGERED: $reason"
    echo "battery=${cap:-?}% | uptime=$up | system_server=${ss_now:-none}"
    if [ -n "$susp_now" ]; then
      for t in /proc/"$susp_now"/task/*; do
        [ -r "$t/status" ] || continue
        if grep -q '^State:[[:space:]]*D' "$t/status" 2>/dev/null; then
          tname=$(awk '/^Name:/{print $2}' "$t/status" 2>/dev/null)
          echo "suspend D-state tid=$(basename "$t") ($tname):"
          head -n 6 "$t/stack" 2>/dev/null
        fi
      done
    fi
  } >> "$LOG_FILE"
  trim_log

  # Flush filesystem cleanly, then trigger sysrq-b emergency hardware reboot
  # (bypasses device_shutdown() which deadlocks when ath11k holds rtnl_lock)
  timeout 5 sync 2>/dev/null || sync
  echo 1 > /proc/sys/kernel/sysrq 2>/dev/null
  echo s > /proc/sysrq-trigger 2>/dev/null
  sleep 1
  echo u > /proc/sysrq-trigger 2>/dev/null
  sleep 1
  echo b > /proc/sysrq-trigger 2>/dev/null
  sleep 3
  /system/bin/reboot
  exit 0
}

(
  # Phase 1: Wait for boot completion & clear bootloop counter
  while [ "$(getprop sys.boot_completed)" != "1" ]; do
    sleep 2
  done
  sleep 10
  echo 0 > "$COUNT_FILE"
  sync

  # Phase 2: Grace period before runtime monitoring
  sleep 50

  DEAD_STREAK=0
  RESTART_STREAK=0
  SUSP_STREAK=0
  HEALTHY_STREAK=0
  LAST_SS_PID=$(pidof system_server 2>/dev/null | awk '{print $1}')

  while true; do
    sleep 30

    ss_pid=$(pidof system_server 2>/dev/null | awk '{print $1}')
    pwr_ok=0
    if [ -n "$ss_pid" ] && timeout 5 service check power 2>/dev/null | grep -q "Service power: found"; then
      pwr_ok=1
    fi

    susp_hung=0
    if check_suspend_deadlock; then
      susp_hung=1
    fi

    if [ "$pwr_ok" -eq 0 ]; then
      DEAD_STREAK=$((DEAD_STREAK + 1))
      HEALTHY_STREAK=0
    else
      DEAD_STREAK=0
    fi

    if [ -n "$ss_pid" ] && [ -n "$LAST_SS_PID" ] && [ "$ss_pid" != "$LAST_SS_PID" ]; then
      RESTART_STREAK=$((RESTART_STREAK + 1))
      HEALTHY_STREAK=0
    fi
    [ -n "$ss_pid" ] && LAST_SS_PID="$ss_pid"

    if [ "$susp_hung" -eq 1 ]; then
      SUSP_STREAK=$((SUSP_STREAK + 1))
      HEALTHY_STREAK=0
    else
      SUSP_STREAK=0
    fi

    if [ "$pwr_ok" -eq 1 ] && [ "$susp_hung" -eq 0 ]; then
      HEALTHY_STREAK=$((HEALTHY_STREAK + 1))
      if [ "$HEALTHY_STREAK" -ge 4 ]; then
        RESTART_STREAK=0
      fi
    fi

    if [ "$DEAD_STREAK" -ge 4 ]; then
      do_runtime_recovery "power_service_dead_${DEAD_STREAK}x30s"
    elif [ "$RESTART_STREAK" -ge 3 ]; then
      do_runtime_recovery "system_server_crashloop_${RESTART_STREAK}x"
    elif [ "$SUSP_STREAK" -ge 4 ]; then
      do_runtime_recovery "autosuspend_rtnl_deadlock_${SUSP_STREAK}x30s"
    fi
  done
) </dev/null >/dev/null 2>&1 &
echo $! > "$PID_FILE"
