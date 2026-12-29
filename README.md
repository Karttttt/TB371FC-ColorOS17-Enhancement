# TB371FC · ColorOS 17 (Slate V2.4 / V2.5 / V2.6) 深度增强与 Bug 修复套件

适用于 **联想小新 Pad Pro 12.7 2023 骁龙版（TB371FC / SM8250 / spinel）** 刷入 **ColorOS 17 · Slate V2.4 / V2.5 / V2.6**（Android 17 / ACK 6.18.65 主线内核 / SukiSU-Nova）后的全套开源增强模块与底层疑难 Bug 修复方案。

> **免责声明**：本仓库仅包含开源 Magisk / SukiSU 模块、WebUI 控制面板与修复脚本，**不包含**任何闭源 ROM 镜像、厂商固件或个人备份文件。刷入模块前请确保已解锁 Bootloader 且做好数据备份，**切勿回锁 Bootloader**。

---

## 🙏 致谢与上游引用

本项目完全基于以下优秀上游作品构建与完善，向原作者致以诚挚感谢：

- **ColorOS 17 · Slate V2.4 / V2.5 / V2.6 移植 ROM 原作者**：酷安 **`@xiuyiqra`** / GitHub **[xiuyityer](https://github.com/xiuyityer)**（`TB371FC Port` / [xiuyityer.me](https://www.xiuyityer.me)）
  - 上游相关开源仓库：[xiuyityer/TB371FC-ColorOS17-Handoff](https://github.com/xiuyityer/TB371FC-ColorOS17-Handoff)、[xiuyityer/Skyward-TB371FC](https://github.com/xiuyityer/Skyward-TB371FC)
  - 完成了联想 TB371FC 向 **Android 17 + Linux 6.18.65 主线内核 + ColorOS 17** 的高质量移植，并在 Slate V2.4～V2.6 中持续实现了 5GHz Wi-Fi 满格校准、原厂真实 MAC 恢复、OPPO 互传 80MHz、D25 33W PD/PPS + 一加 18W QC 快充、perf2 内核级触控双 Boost、4K60 DP 投屏、小新触控笔三代适配、官方 `ath11k` 睡死修复与内置 Slate WebUI v2.7.4。
- **社区开源组件推荐搭配**：
  - [SukiSU-Ultra / SukiSU-Nova](https://github.com/SukiSU-Ultra/SukiSU-Ultra)（系统内置 Root 与 WebUI 框架）
  - [bindhosts](https://github.com/bindhosts/bindhosts) + [AdAway](https://github.com/AdAway/AdAway)（系统级无 VPN 去广告）
  - [Hail (雹)](https://github.com/aistra0528/Hail)（Root 模式冻结不常用国产 App，缓解 8GB 内存压力）
  - [LightningDSP](https://github.com/ThePBone/RootlessJamesDSP)（适配 JBL 四扬声器的音效增强方案）

---

## ✨ 相对原版 Slate V2.4 完善与修复的功能

在长期实测 Slate V2.4 过程中，定位并根治了两个影响日常使用的核心底层 Bug，并补齐了性能释放、内存调度、电池保护与可视化控制面板：

### 1. 根治微信/支付宝/QQ「扫一扫」固定卡死 10 秒（底层 `cameraserver` 修复）
- **问题现象**：打开微信扫一扫（`BaseScanUI`）等扫码页面时，主线程必然卡死约 **10.1 秒**并触发系统 ANR，之后相机画面才弹出。
- **根因定位**：通过抓取 ANR 堆栈、系统日志及反汇编 `/system_ext/lib64/libcsextimpl.so` 发现，ColorOS 17 相机拓展服务在扫码启动时会通过 `AServiceManager_getService()` 同步连接 OPPO 专属 HAL 服务 `vendor.oplus.hardware.sendextcamcmd.ISendExtCamCmdService/default`（TB371FC 无此服务），单次等待超时 5 秒、连调 2 次，导致每次硬卡 **10 秒**。
- **解决方案**：在 `tb371fc_c17_extreme_perf` 模块的 `post-fs-data.sh` 中通过 OverlayFS 挂载 `/odm/etc/camera/fwk_config.json`，启用 `libcsextimpl.so` 原生内置的跳过开关 `"isSkipSendOplusExtCamCmd": true`。
- **实测效果**：扫一扫秒开（< 0.6 秒首帧渲染），零新增 ANR，重启自动生效。

### 2. 根治微信公众号页面打开后微信彻底卡死（Mesa Turnip Vulkan 死锁修复）
- **问题现象**：在微信中打开公众号文章/信息流页面（`BizFlutterTLFlutterViewActivity`）时，微信界面完全卡死无响应（系统通知栏与上滑多任务仍流畅）。
- **根因定位**：通过读取卡死态 `/proc/<pid>/task/<tid>/stack` 内核栈与 ANR Trace 发现，微信启动探测到主线 Mesa Turnip 驱动（`/vendor/lib64/hw/vulkan.freedreno.so`）后，在 `flutter_vulkan_config` 中将 Flutter 渲染后端开启了 Vulkan 模式；但 Flutter `1.raster` 线程调用 `vulkan::driver::QueueSubmit` 时会在 6.18 内核的 `drm_syncobj_timeline_wait_ioctl`（`drm_syncobj_array_wait_timeout`）处永久死锁，阻塞主线程 `FlutterJNI.onSurfaceChanged`。
- **解决方案**：提供自动化脚本 [`tools/fix_wechat_flutter_vulkan.py`](tools/fix_wechat_flutter_vulkan.py)：
  1. 自动备份并精准修改 `/data/data/com.tencent.mm/files/mmkv/flutter_vulkan_config` 中的 `vulkan_test_result` 为 `0`，并严格按 MMKV 校验格式重算 `.crc` 中的 CRC32，使微信 Flutter 稳定回退到 Mesa OpenGL ES（`libEGL_mesa.so`），不再加载 `vulkan.freedreno.so`；
  2. 自动对微信主包、XWeb 及 195 MB Tinker 二级热更包（`tinker_classN.apk`）执行 `speed-profile` 原生 AOT 编译，消除纯解释执行造成的页面打开卡顿。

### 3. TB371FC 全能控制仪表盘 v2.2（SukiSU WebUI）
位于 [`modules/tb371fc_dashboard/`](modules/tb371fc_dashboard/)，直接在 SukiSU-Nova 模块页点「WebUI」打开：
- **实时充电功率表 & 曲线图**：读取 `mm8013` 电量计、`pm8150b-usb`、`tcpm-source-psy` 与 `smb1396-cp` 电荷泵节点，实时展示充电瓦数、峰值功率、PD/PPS 协议握手状态、电荷泵状态与电池健康度（循环次数 / 实际容量）。
- **可选护电池上限保护（v2.2 修复 V2.5 快充干扰）**：默认关闭限充、100% 保留原生满血快充；开启后支持 75% / 80% / 85% / 90% 自动上限，且改为**仅状态边缘触发**（未触发限流时零 sysfs 写入，避免干扰 V2.5 `SlateUSB`/`SlateICL`/`AICL` 协商或把电脑 USB 口拉压降）。
- **一键刷新率锁定**：支持 **自动 / 60 Hz / 120 Hz / 144 Hz 满血** 即时切换，重启自动恢复上次设定。
- **一键性能 / 均衡温控热切换**：无需重启即可在「极限性能（70℃+ / 关 `horae` / 低延迟 `uclamp`）」与「均衡省电（48℃ 原配温控 / 默认调度）」之间实时切换。
- **实时系统遥测与维护**：实时监控内存、6GB ZRAM 占用、CPU 超大核 / Adreno 650 GPU 频率及机身/CPU 温度；内置一键清理页面缓存与一键 `speed-profile` 编译所有第三方 App。

### 4. SM8250 极限性能释放 + 6GB zstd ZRAM + 6.18 EAS 跟手调度（v1.4 升级）
位于 [`modules/tb371fc_c17_extreme_perf/`](modules/tb371fc_c17_extreme_perf/)：
- **软件温控解锁（安全底线不碰）**：通过 `post-fs-data.sh` 绑定挂载定制 `thermal-engine.conf`，将 CPU/GPU 机身温控降频点提升至 70/75/80℃，停用 ColorOS `horae` 软件温控服务；**完整保留原版 `[BATTERY_CHARGING_CTL]` 电池充电保护与 110℃ 硬件过温熔断底线**。
- **8GB 内存极限优化**：将 ZRAM 从默认 4 GiB LZ4 扩容并切换为 **6 GiB `zstd`**，配套调优 `swappiness=85`、`page-cluster=0`、`vfs_cache_pressure=60` 等 VM 参数。
- **Linux 6.18 EAS 低延迟跟手优化（v1.4 新增）**：针对主线内核缺失高通 `IPerf` 触摸升频导致的点按发粘，开启 `top-app`/`display`/`foreground` 的 `uclamp.latency_sensitive=1` 并设置合理下限（`25% / 18% / 10%`，保持 `sched_pelt_multiplier=1` 默认以确保 6.18 调度器稳定性），息屏待机仍正常降回 300 MHz 深度休眠。
- **Overlay 安全清理 & 移除高风险挂载（v1.3 修复）**：每次开机挂载 `/odm/etc/camera` 前自动清理 `workdir`，并移除曾引发 `mmlistservice` 启动竞争的 `Multimedia_Daemon_List.xml` 挂载。

### 5. 全机后台日志洪峰与遥测耗电精修
- **根治 `drmhwc` 每秒 ~240 条日志刷屏**：通过 `persist.log.tag.drmhwc=E` 将每帧重复报错清零，`logd` CPU 占用降至 `0.0%`。
- **压制 `audioserver` 调试日志并关闭 OPPO 后台统计遥测**：将 `AudioBoost` / `AudioFlinger` / `AudioTrack` 等 `DEBUG` 日志级别降至 `W`/`E`，禁用 `ostatsd`、`ostats_pullerd` 与 `ostats_tpd`。

### 6. 防变砖与运行期黑屏睡死自救守卫（Bootloop Guard v1.2）
位于 [`modules/tb371fc_bootloop_guard/`](modules/tb371fc_bootloop_guard/)：
- **180 秒开机卡死超时守护（带 `sysrq-b` 兜底）**：即使遇到 Android Watchdog 只重启 `system_server` 而不重启内核的开机死循环，3 分钟未完成开机即自动强制重启（若普通关机卡死则自动走 `sysrq-b` 硬件复位）；连续 2 次开机失败，第 3 次启动阶段自动给其余模块写入 `disable` 救回。
- **运行期黑屏死锁自愈（v1.2 新增，针对 Slate V2.5 `ath11k` / `rtnl_lock` 睡死）**：零唤醒锁后台每 30 秒极轻量巡检（深度休眠时随 CPU 冻结，零额外耗电），一旦检测到 `PowerManagerService` 连续失联 ≥ 120 秒、`system_server` 连续重启 3 次、或 `android.system.suspend-service` 线程在 `rtnl_lock`/`pm_suspend` 卡死 `D` 状态 ≥ 120 秒，立即记录现场堆栈到 `/data/adb/bootloop_guard.log`、执行 `sync` 落盘，并通过 `sysrq`（`s → u → b`）绕过会卡死的关机流程直接触发硬件冷重启自愈（内置 10 分钟防循环冷却，且不误禁用其他模块）。

### 7. 根治 Slate V2.5 `ath11k` 驱动休眠/开关 Wi-Fi 死循环睡死（ARM64 内核模块热修）
> **V2.6 状态说明**：上游 **Slate V2.6 已在官方内核 `ath11k.ko` 中合入同等根治修复**（在 `memset` 之前新增 `TB371FC: detaching stale arvif before re-add`），因此 **V2.6 用户直接保留官方原版 `boot_a.img` 即可，无需再打此热修补丁**；本工具保留用于仍在运行 V2.5 的设备及逆向排查参考。
- **问题现象**：息屏待机（尤其是放包移动后）或手动开关 Wi-Fi 时，偶发 Wi-Fi 开关卡死无法打开、随后黑屏且长按电源键无响应、大核满载发热掉电。
- **根因定位**：通过现场抓取 NMI 内核栈、`/proc/<tid>/stack` 及反汇编 V2.5 `boot_a.img` 中的 `lib/modules/wlan/ath11k.ko` 确认：
  - V2.5 在 `ath11k_mac_op_add_interface()`（`+0x484`）新增了防重复挂载检查（`TB371FC: skip duplicate arvif %u in ar->arvifs`），但其位于 `memset(arvif, 0, 0x710)`（`+0x0f0`）和 `INIT_LIST_HEAD(&arvif->list)`（`+0x118/+0x124`）**之后**；
  - 当休眠冷恢复或开关 Wi-Fi 导致对仍在 `ar->arvifs` 链表中的 `arvif` 再次调用 `add_interface()` 时，`INIT_LIST_HEAD` 会先将 `arvif->list.next` 覆写为指向自身（1 节点自环），随后的 `+0x484` 查重又跳过 `list_add()`，将自环保留在 `ar->arvifs` 中；
  - 紧接着在 `+0x6d4` 调用 `ath11k_mac_txpower_recalc()`（`+0x34: ldr x9, [x9]`）遍历链表时陷入 **100% CPU 无限死循环** 并永久占死全局网络锁 `rtnl_lock`，进而连锁卡死 `wificond`、`wireguard`（`wg_pm_notification` → `autosuspend` 永久 `D` 状态）以及 `PowerManagerService`（Watchdog 无限杀 `system_server`）。
- **解决方案**：提供纯 Python 开源无损热修与打包工具（不分发闭源镜像或 `.ko`）：
  - [`tools/patch_ath11k_arvifs.py`](tools/patch_ath11k_arvifs.py)（**v2**）：在 `ath11k_mac_op_add_interface+0x0ec`（紧贴 `bl memset` **之前**）挂接 224 字节 ARM64 辅助函数（遵守 `paciasp`/`autiasp` 与 `ar->data_lock`），在 `memset` 破坏节点前安全遍历 `ar->arvifs`（带 64 步上限、全指针 `0xffff...` 合法性校验，同时拦截 `NULL`、`LIST_POISON1/2` 与自环）并对重复节点先执行 `list_del_init` 安全摘除；内置 10 组边界场景 ARM64 逐指令仿真自检。
  - [`tools/repack_boot_ath11k.py`](tools/repack_boot_ath11k.py)：仅替换 `boot_a.img` ramdisk 中的 `lib/modules/wlan/ath11k.ko`，内核、DTB 及全部其余 ramdisk 文件逐字节原样保留并执行回环校验。
- **实测效果**：刷入修复版 `boot_a` 后 ~14 秒正常启动，连续 5 轮 Wi-Fi 开关压测零卡死、`netd` 0% CPU、`autosuspend` 零 `D` 状态，5GHz Wi-Fi 6（`11ax`）与原厂 MAC 完整保留。

---

## 📦 目录结构

```text
TB371FC-ColorOS17-Enhancement/
├── README.md                              # 本说明文档
├── LICENSE                                # MIT 开源协议
├── build_all.py                           # 一键打包所有 SukiSU/Magisk 模块 zip 到 dist/
├── dist/                                  # 打包好的成品模块（可直接刷入）
│   ├── tb371fc-c17-extreme-perf-v1.4.zip  # 极限性能 + 6GB ZRAM + 6.18 EAS uclamp 跟手 + 扫一扫修复 + 日志静音
│   ├── tb371fc-dashboard-v2.2.zip         # 全能控制仪表盘 WebUI（实时功率表/零干扰可选限充/144Hz/温控切换）
│   └── tb371fc-bootloop-guard-v1.2.zip    # 开机卡米自救 + 运行期黑屏/ath11k 睡死 sysrq-b 自愈守卫
├── modules/                               # 各模块完整可读源码
│   ├── tb371fc_c17_extreme_perf/
│   ├── tb371fc_dashboard/
│   └── tb371fc_bootloop_guard/
└── tools/
    ├── fix_wechat_flutter_vulkan.py       # 微信 Flutter Vulkan 死锁一键修复 + Tinker AOT 编译脚本
    ├── patch_ath11k_arvifs.py             # Slate V2.5 ath11k.ko ar->arvifs 自环死锁 ARM64 热修脚本（含指令仿真自检）
    └── repack_boot_ath11k.py              # boot_a.img 仅替换 ath11k.ko 无损重打包与逐字节回环校验脚本
```

---

## 🚀 安装与使用指南

### 一、刷入 SukiSU 模块（推荐全部刷入）
1. 将 `dist/` 目录下的 3 个 `.zip` 文件传到平板（或自行运行 `python build_all.py` 重新打包）。
2. 打开 **SukiSU-Nova → 模块 → 从本地安装**，依次刷入：
   - `tb371fc-bootloop-guard-v1.2.zip`（建议先装：开机卡米自救 + 运行期黑屏/睡死 `sysrq-b` 自愈兜底）
   - `tb371fc-c17-extreme-perf-v1.4.zip`（含 6GB ZRAM + 温控释放 + 6.18 uclamp 跟手调度 + 扫码 10s 卡顿修复 + 日志静音）
   - `tb371fc-dashboard-v2.2.zip`（全能控制仪表盘 WebUI）
3. 重启平板后，在 SukiSU 模块页点击「**TB371FC 全能控制仪表盘**」的 **WebUI** 即可实时监控与调节。

### 二、修复微信公众号页面卡死（ADB + Root 一键执行）
> 需确保微信已登录并启动过一次（已生成 `flutter_vulkan_config`），且电脑已连接 ADB 并在 SukiSU 中临时授予 `Shell` Root 权限。

```bash
python tools/fix_wechat_flutter_vulkan.py
```
执行完成后脚本会自动重启微信并校验 `vulkan.freedreno.so` 已不再加载；完成后建议去 SukiSU 关闭 `Shell` 的 Root 授权以保日常安全。

---

## ⚠️ 注意事项
- **切勿回锁 Bootloader**：TB371FC 刷入第三方系统后回锁会直接硬砖。
- **模块兼容性**：`tb371fc_c17_extreme_perf` 中的 `thermal-engine.conf` 与 `fwk_config.json` 专为 **TB371FC + ColorOS 17 · Slate 6.18 内核** 验证，其他机型或内核请先核对 sysfs 节点与温控传感器名称后再使用。
- 若未来更新或重装微信后再次出现公众号页面卡死，重新运行一次 `python tools/fix_wechat_flutter_vulkan.py` 即可。
