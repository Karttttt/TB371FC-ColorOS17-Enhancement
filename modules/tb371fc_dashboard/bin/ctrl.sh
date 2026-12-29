#!/system/bin/sh
CFG="/data/adb/tb371fc_dashboard.conf"
EXTREME_CONF="/data/adb/modules/tb371fc_c17_extreme_perf/system/vendor/etc/thermal-engine.conf"
USB_ICL="/sys/class/power_supply/pm8150b-usb/input_current_limit"
PPS_EN="/sys/module/tb371fc_smb1396_pps/parameters/enable"
BAT="/sys/class/power_supply/mm8013"
USB="/sys/class/power_supply/pm8150b-usb"
CP="/sys/class/power_supply/smb1396-cp"

rd() { [ -r "$1" ] && cat "$1" 2>/dev/null | tr -d '\r\n' || echo ""; }
rnum() {
  v=$(rd "$1")
  case "$v" in
    ''|*[!0-9-]*) echo "0" ;;
    *) echo "$v" ;;
  esac
}
esc() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }

# Defaults (CHG_GUARD=0 by default to let V2.5 native QC/PD/PPS negotiation run untouched)
CHG_GUARD=0
CHG_MAX=80
CHG_MANUAL_COOL=0
CHG_THROTTLED=0
PERF_MODE="extreme"
FPS_MODE="auto"

load_cfg() {
  [ -f "$CFG" ] && . "$CFG" 2>/dev/null || true
}

save_cfg() {
  cat <<EOF > "$CFG"
CHG_GUARD=$CHG_GUARD
CHG_MAX=$CHG_MAX
CHG_MANUAL_COOL=$CHG_MANUAL_COOL
CHG_THROTTLED=$CHG_THROTTLED
PERF_MODE=$PERF_MODE
FPS_MODE=$FPS_MODE
EOF
}

throttle_on() {
  [ -w "$PPS_EN" ] && echo N > "$PPS_EN" 2>/dev/null || true
  [ -w "$USB_ICL" ] && echo 500000 > "$USB_ICL" 2>/dev/null || true
  if [ "$CHG_THROTTLED" != "1" ]; then
    CHG_THROTTLED=1
    save_cfg
  fi
}

throttle_off() {
  force="$1"
  # Edge-triggered only: never spam USB_ICL / PPS_EN when already unthrottled (avoids
  # overriding PC USB 500mA negotiation or fighting V2.5 SlateICL/AICL on fast chargers).
  if [ "$CHG_THROTTLED" = "1" ] || [ "$force" = "force" ]; then
    [ -w "$PPS_EN" ] && echo Y > "$PPS_EN" 2>/dev/null || true
    cmax=$(rnum "$USB/current_max")
    [ "$cmax" -lt 500000 ] && cmax=500000
    [ "$cmax" -gt 3000000 ] && cmax=3000000
    [ -w "$USB_ICL" ] && echo "$cmax" > "$USB_ICL" 2>/dev/null || true
    if [ "$CHG_THROTTLED" != "0" ]; then
      CHG_THROTTLED=0
      save_cfg
    fi
  fi
}

apply_charge_guard_once() {
  load_cfg
  cap=$(rnum "$BAT/capacity")
  if [ "$CHG_MANUAL_COOL" = "1" ]; then
    throttle_on
  elif [ "$CHG_GUARD" = "1" ]; then
    resume=$((CHG_MAX - 5))
    if [ "$cap" -ge "$CHG_MAX" ]; then
      # Always re-enforce when >= CHG_MAX (handles charger replug reset)
      throttle_on
    elif [ "$cap" -le "$resume" ]; then
      throttle_off
    elif [ "$CHG_THROTTLED" = "1" ]; then
      # In hysteresis band (resume < cap < CHG_MAX): keep throttled if already triggered
      throttle_on
    fi
  else
    throttle_off
  fi
}

apply_perf_mode() {
  mode="$1"
  if [ "$mode" = "balanced" ]; then
    PERF_MODE="balanced"
    umount /vendor/etc/thermal-engine.conf 2>/dev/null || true
    stop thermal-engine 2>/dev/null || true
    start thermal-engine 2>/dev/null || true
    resetprop persist.sys.horae.enable 1 2>/dev/null || true
    start horae 2>/dev/null || true
    for p in /sys/devices/system/cpu/cpufreq/policy*; do
      [ -w "$p/schedutil/rate_limit_us" ] && echo 2000 > "$p/schedutil/rate_limit_us" 2>/dev/null || true
    done
    [ -w /sys/class/devfreq/3d00000.gpu/polling_interval ] && echo 40 > /sys/class/devfreq/3d00000.gpu/polling_interval 2>/dev/null || true
    echo 0 > /dev/cpuctl/top-app/cpu.uclamp.latency_sensitive 2>/dev/null || true
    echo 8 > /dev/cpuctl/top-app/cpu.uclamp.min 2>/dev/null || true
    echo 0 > /dev/cpuctl/display/cpu.uclamp.latency_sensitive 2>/dev/null || true
    echo 6 > /dev/cpuctl/display/cpu.uclamp.min 2>/dev/null || true
    echo 0 > /dev/cpuctl/foreground/cpu.uclamp.latency_sensitive 2>/dev/null || true
    echo 0 > /dev/cpuctl/foreground/cpu.uclamp.min 2>/dev/null || true
  else
    PERF_MODE="extreme"
    if [ -f "$EXTREME_CONF" ]; then
      umount /vendor/etc/thermal-engine.conf 2>/dev/null || true
      chmod 0644 "$EXTREME_CONF"
      chcon u:object_r:vendor_configs_file:s0 "$EXTREME_CONF" 2>/dev/null || true
      mount -o bind "$EXTREME_CONF" /vendor/etc/thermal-engine.conf 2>/dev/null || true
    fi
    stop horae 2>/dev/null || true
    resetprop persist.sys.horae.enable 0 2>/dev/null || true
    stop thermal-engine 2>/dev/null || true
    start thermal-engine 2>/dev/null || true
    for p in /sys/devices/system/cpu/cpufreq/policy*; do
      maxf=$(rd "$p/cpuinfo_max_freq")
      [ -n "$maxf" ] && [ -w "$p/scaling_max_freq" ] && echo "$maxf" > "$p/scaling_max_freq" 2>/dev/null || true
      [ -w "$p/schedutil/rate_limit_us" ] && echo 500 > "$p/schedutil/rate_limit_us" 2>/dev/null || true
    done
    [ -w /sys/class/devfreq/3d00000.gpu/max_freq ] && echo 670000000 > /sys/class/devfreq/3d00000.gpu/max_freq 2>/dev/null || true
    [ -w /sys/class/devfreq/3d00000.gpu/polling_interval ] && echo 10 > /sys/class/devfreq/3d00000.gpu/polling_interval 2>/dev/null || true
    echo 1 > /dev/cpuctl/top-app/cpu.uclamp.latency_sensitive 2>/dev/null || true
    echo 25 > /dev/cpuctl/top-app/cpu.uclamp.min 2>/dev/null || true
    echo 1 > /dev/cpuctl/display/cpu.uclamp.latency_sensitive 2>/dev/null || true
    echo 18 > /dev/cpuctl/display/cpu.uclamp.min 2>/dev/null || true
    echo 1 > /dev/cpuctl/foreground/cpu.uclamp.latency_sensitive 2>/dev/null || true
    echo 10 > /dev/cpuctl/foreground/cpu.uclamp.min 2>/dev/null || true
  fi
  save_cfg
}

apply_fps() {
  case "$1" in
    60)
      FPS_MODE="60"
      settings put system min_refresh_rate 60.0
      settings put system peak_refresh_rate 60.0
      ;;
    120)
      FPS_MODE="120"
      settings put system min_refresh_rate 120.0
      settings put system peak_refresh_rate 120.0
      ;;
    144)
      FPS_MODE="144"
      settings put system min_refresh_rate 144.0
      settings put system peak_refresh_rate 144.0
      ;;
    *)
      FPS_MODE="auto"
      settings delete system min_refresh_rate >/dev/null 2>&1 || true
      settings put system peak_refresh_rate 185.0
      ;;
  esac
  save_cfg
}

print_status() {
  load_cfg
  TCPM=$(ls -d /sys/class/power_supply/tcpm-source-psy-* 2>/dev/null | head -n 1)

  bat_status=$(rd "$BAT/status")
  bat_cap=$(rnum "$BAT/capacity")
  bat_uv=$(rnum "$BAT/voltage_now")
  bat_ua=$(rnum "$BAT/current_now")
  bat_temp=$(rnum "$BAT/temp")
  bat_cycles=$(rnum "$BAT/cycle_count")
  bat_full=$(rnum "$BAT/charge_full")
  bat_design=$(rnum "$BAT/charge_full_design")
  bat_ttf=$(rnum "$BAT/time_to_full_avg")

  usb_online=$(rnum "$USB/online")
  usb_status=$(rd "$USB/status")
  usb_type=$(rd "$USB/usb_type")
  usb_uv=$(rnum "$USB/voltage_now")
  usb_ua=$(rnum "$USB/current_now")
  usb_vmax=$(rnum "$USB/voltage_max")
  usb_imax=$(rnum "$USB/current_max")
  usb_icl=$(rnum "$USB/input_current_limit")

  cp_online=$(rnum "$CP/online")
  cp_status=$(rd "$CP/status")
  cp_uv=$(rnum "$CP/voltage_now")
  cp_imax=$(rnum "$CP/current_max")
  pps_en=$(rd "$PPS_EN")
  [ -z "$pps_en" ] && pps_en="Y"

  if [ -n "$TCPM" ]; then
    tcpm_online=$(rnum "$TCPM/online")
    tcpm_type=$(rd "$TCPM/usb_type")
    tcpm_uv=$(rnum "$TCPM/voltage_now")
    tcpm_vmax=$(rnum "$TCPM/voltage_max")
    tcpm_imax=$(rnum "$TCPM/current_max")
  else
    tcpm_online=0; tcpm_type=""; tcpm_uv=0; tcpm_vmax=0; tcpm_imax=0
  fi

  skin_temp=$(rnum /sys/class/thermal/thermal_zone52/temp)
  cpu_temp=$(rnum /sys/class/thermal/thermal_zone26/temp)

  mem_total=$(awk '/^MemTotal:/{print $2*1024}' /proc/meminfo 2>/dev/null || echo 0)
  mem_avail=$(awk '/^MemAvailable:/{print $2*1024}' /proc/meminfo 2>/dev/null || echo 0)
  swap_total=$(awk '/^SwapTotal:/{print $2*1024}' /proc/meminfo 2>/dev/null || echo 0)
  swap_free=$(awk '/^SwapFree:/{print $2*1024}' /proc/meminfo 2>/dev/null || echo 0)

  c0=$(rnum /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq)
  c4=$(rnum /sys/devices/system/cpu/cpufreq/policy4/scaling_cur_freq)
  c7=$(rnum /sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq)
  c7m=$(rnum /sys/devices/system/cpu/cpufreq/policy7/scaling_max_freq)
  gpuc=$(rnum /sys/class/devfreq/3d00000.gpu/cur_freq)
  gpum=$(rnum /sys/class/devfreq/3d00000.gpu/max_freq)

  live_fps=$(dumpsys display 2>/dev/null | grep -m1 "renderFrameRate " | sed 's/.*renderFrameRate \([0-9.]*\).*/\1/' || echo "0")
  case "$live_fps" in ''|*[!0-9.]*) live_fps="0" ;; esac

  horae_svc=$(getprop init.svc.horae 2>/dev/null)

  printf '{"bat":{"status":"%s","cap":%s,"uv":%s,"ua":%s,"temp":%s,"cycles":%s,"full":%s,"design":%s,"ttf":%s},"usb":{"online":%s,"status":"%s","type":"%s","uv":%s,"ua":%s,"vmax":%s,"imax":%s,"icl":%s},"cp":{"online":%s,"status":"%s","uv":%s,"imax":%s,"pps_en":"%s"},"tcpm":{"online":%s,"type":"%s","uv":%s,"vmax":%s,"imax":%s},"therm":{"skin":%s,"cpu":%s},"sys":{"mem_total":%s,"mem_avail":%s,"swap_total":%s,"swap_free":%s,"c0":%s,"c4":%s,"c7":%s,"c7m":%s,"gpuc":%s,"gpum":%s,"live_fps":%s,"horae":"%s"},"cfg":{"chg_guard":%s,"chg_max":%s,"chg_manual_cool":%s,"chg_throttled":%s,"perf_mode":"%s","fps_mode":"%s"}}\n' \
    "$(esc "$bat_status")" "$bat_cap" "$bat_uv" "$bat_ua" "$bat_temp" "$bat_cycles" "$bat_full" "$bat_design" "$bat_ttf" \
    "$usb_online" "$(esc "$usb_status")" "$(esc "$usb_type")" "$usb_uv" "$usb_ua" "$usb_vmax" "$usb_imax" "$usb_icl" \
    "$cp_online" "$(esc "$cp_status")" "$cp_uv" "$cp_imax" "$(esc "$pps_en")" \
    "$tcpm_online" "$(esc "$tcpm_type")" "$tcpm_uv" "$tcpm_vmax" "$tcpm_imax" \
    "$skin_temp" "$cpu_temp" \
    "$mem_total" "$mem_avail" "$swap_total" "$swap_free" "$c0" "$c4" "$c7" "$c7m" "$gpuc" "$gpum" "$live_fps" "$(esc "$horae_svc")" \
    "$CHG_GUARD" "$CHG_MAX" "$CHG_MANUAL_COOL" "$CHG_THROTTLED" "$(esc "$PERF_MODE")" "$(esc "$FPS_MODE")"
}

load_cfg
case "$1" in
  status)
    print_status
    ;;
  set_chg_guard)
    CHG_GUARD="${2:-0}"
    save_cfg
    if [ "$CHG_GUARD" = "0" ] && [ "$CHG_MANUAL_COOL" != "1" ]; then
      throttle_off force
    else
      apply_charge_guard_once
    fi
    print_status
    ;;
  set_chg_max)
    case "$2" in 75|80|85|90) CHG_MAX="$2"; CHG_GUARD=1 ;; esac
    save_cfg
    apply_charge_guard_once
    print_status
    ;;
  set_chg_cool)
    CHG_MANUAL_COOL="${2:-0}"
    save_cfg
    if [ "$CHG_MANUAL_COOL" = "0" ] && [ "$CHG_GUARD" != "1" ]; then
      throttle_off force
    else
      apply_charge_guard_once
    fi
    print_status
    ;;
  set_perf)
    apply_perf_mode "$2"
    print_status
    ;;
  set_fps)
    apply_fps "$2"
    print_status
    ;;
  drop_caches)
    sync
    echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
    print_status
    ;;
  aot_user)
    for pkg in $(pm list packages -3 | cut -d: -f2); do
      cmd package compile -m speed-profile "$pkg" >/dev/null 2>&1 || true
    done
    print_status
    ;;
  guard_tick)
    apply_charge_guard_once
    ;;
  *)
    print_status
    ;;
esac
