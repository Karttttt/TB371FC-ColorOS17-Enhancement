#!/system/bin/sh
LOG="/data/adb/tb371fc_c17_perf.log"
w() { [ -w "$2" ] && echo "$1" > "$2" 2>/dev/null || true; }

(
  while [ "$(getprop sys.boot_completed)" != "1" ]; do
    sleep 2
  done
  sleep 5
  echo "$(date) starting TB371FC ColorOS 17 Extreme Perf" > "$LOG"

  # 1. Stop ColorOS software thermal throttle daemon (horae)
  stop horae 2>/dev/null || true
  resetprop persist.sys.horae.enable 0 2>/dev/null || true

  # 2. Expand ZRAM from 4 GiB lz4 -> 6 GiB zstd (with lz4 fallback)
  if [ -e /dev/block/zram0 ]; then
    swapoff /dev/block/zram0 2>/dev/null || true
    echo 1 > /sys/block/zram0/reset 2>/dev/null || true
    if ! echo zstd > /sys/block/zram0/comp_algorithm 2>/dev/null; then
      echo lz4 > /sys/block/zram0/comp_algorithm 2>/dev/null || true
    fi
    echo 6442450944 > /sys/block/zram0/disksize 2>/dev/null || true
    mkswap /dev/block/zram0 >/dev/null 2>&1 || true
    swapon /dev/block/zram0 -p 32758 2>/dev/null || swapon /dev/block/zram0 2>/dev/null || true
    echo "zram: size=$(cat /sys/block/zram0/disksize 2>/dev/null) alg=$(cat /sys/block/zram0/comp_algorithm 2>/dev/null)" >> "$LOG"
  fi

  # 3. VM memory tuning for 8GB RAM + 6GB zstd ZRAM
  w 85  /proc/sys/vm/swappiness
  w 0   /proc/sys/vm/page-cluster
  w 60  /proc/sys/vm/vfs_cache_pressure
  w 125 /proc/sys/vm/watermark_scale_factor
  w 25  /proc/sys/vm/dirty_ratio
  w 10  /proc/sys/vm/dirty_background_ratio

  # 4. CPU schedutil fast ramp-up + ensure max frequency unlocked
  for p in /sys/devices/system/cpu/cpufreq/policy*; do
    [ -d "$p" ] || continue
    maxf=$(cat "$p/cpuinfo_max_freq" 2>/dev/null)
    [ -n "$maxf" ] && w "$maxf" "$p/scaling_max_freq"
    w 500 "$p/schedutil/rate_limit_us"
  done

  # 5. Adreno 650 GPU (6.18 mainline devfreq) fast polling + max freq
  if [ -d /sys/class/devfreq/3d00000.gpu ]; then
    w 670000000 /sys/class/devfreq/3d00000.gpu/max_freq
    w 10 /sys/class/devfreq/3d00000.gpu/polling_interval
  fi

  # 6. UFS storage read-ahead & low overhead
  for q in /sys/block/sd*/queue; do
    [ -d "$q" ] || continue
    w 256 "$q/read_ahead_kb"
    w 0   "$q/iostats"
  done

  # 7. Touch & UI responsiveness (Linux 6.18 EAS uclamp + latency_sensitive)
  # Compensates for missing QTI IPerf touch-boost without preventing idle 300MHz deep sleep.
  # Keep sched_pelt_multiplier at kernel default (1) for maximum 6.18 scheduler stability.
  w 1  /dev/cpuctl/top-app/cpu.uclamp.latency_sensitive
  w 25 /dev/cpuctl/top-app/cpu.uclamp.min
  w 1  /dev/cpuctl/display/cpu.uclamp.latency_sensitive
  w 18 /dev/cpuctl/display/cpu.uclamp.min
  w 1  /dev/cpuctl/foreground/cpu.uclamp.latency_sensitive
  w 10 /dev/cpuctl/foreground/cpu.uclamp.min

  echo "$(date) applied successfully" >> "$LOG"
) </dev/null >/dev/null 2>&1 &
