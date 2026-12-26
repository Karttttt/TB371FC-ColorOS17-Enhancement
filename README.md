# TB371FC · ColorOS 17 (Slate V2.4) 深度增强与 Bug 修复套件

适用于 **联想小新 Pad Pro 12.7 2023 骁龙版（TB371FC / SM8250 / spinel）** 刷入 **ColorOS 17 · Slate V2.4**（Android 17 / ACK 6.18.65 主线内核 / SukiSU-Nova）后的全套开源增强模块与底层疑难 Bug 修复方案。

> **免责声明**：本仓库仅包含开源 Magisk / SukiSU 模块、WebUI 控制面板与修复脚本，**不包含**任何闭源 ROM 镜像、厂商固件或个人备份文件。刷入模块前请确保已解锁 Bootloader 且做好数据备份，**切勿回锁 Bootloader**。

---

## 🙏 致谢与上游引用

本项目完全基于以下优秀上游作品构建与完善，向原作者致以诚挚感谢：

- **ColorOS 17 · Slate V2.4 移植 ROM 原作者**：酷安 **`@xiuyiqra`** / GitHub **[xiuyityer](https://github.com/xiuyityer)**（`TB371FC Port` / [xiuyityer.me](https://www.xiuyityer.me)）
  - 上游相关开源仓库：[xiuyityer/TB371FC-ColorOS17-Handoff](https://github.com/xiuyityer/TB371FC-ColorOS17-Handoff)、[xiuyityer/Skyward-TB371FC](https://github.com/xiuyityer/Skyward-TB371FC)
  - 完成了联想 TB371FC 向 **Android 17 + Linux 6.18.65 主线内核 + ColorOS 17** 的高质量移植，并在 Slate V2.4 中实现了 5GHz Wi-Fi 满格校准、原厂真实 MAC 恢复、OPPO 互传 80MHz、A/B 槽位自动标记、DPU 硬件合成（Q12）、PD/PPS 35W 快充、HDR10+ 解码与内置 Slate WebUI v2.7.1。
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

### 3. TB371FC 全能控制仪表盘 v2.0（SukiSU WebUI）
位于 [`modules/tb371fc_dashboard/`](modules/tb371fc_dashboard/)，直接在 SukiSU-Nova 模块页点「WebUI」打开：
- **实时充电功率表 & 曲线图**：读取 `mm8013` 电量计、`pm8150b-usb`、`tcpm-source-psy` 与 `smb1396-cp` 电荷泵节点，实时展示充电瓦数、峰值功率、PD/PPS 协议握手状态、电荷泵状态与电池健康度（循环次数 / 实际容量）。
- **护电池上限保护 + 边玩边充低热限流**：支持 75% / 80% / 85% / 90% 自动电量上限（后台每 30 秒轻量巡检，达阈值自动限流至 `500mA` 极低热涓流，掉电 5% 自动恢复快充），并提供一键「边玩边充 500mA 低热限流」开关。
- **一键刷新率锁定**：支持 **自动 / 60 Hz / 120 Hz / 144 Hz 满血** 即时切换，重启自动恢复上次设定。
- **一键性能 / 均衡温控热切换**：无需重启即可在「极限性能（70℃+ / 关 `horae`）」与「均衡省电（48℃ 原配温控）」之间实时切换。
- **实时系统遥测与维护**：实时监控内存、6GB ZRAM 占用、CPU 超大核 / Adreno 650 GPU 频率及机身/CPU 温度；内置一键清理页面缓存与一键 `speed-profile` 编译所有第三方 App。

### 4. SM8250 极限性能释放 + 6GB zstd ZRAM + 保留安全底线
位于 [`modules/tb371fc_c17_extreme_perf/`](modules/tb371fc_c17_extreme_perf/)：
- **软件温控解锁（安全底线不碰）**：通过 `post-fs-data.sh` 绑定挂载定制 `thermal-engine.conf`，将 CPU/GPU 机身温控降频点提升至 70/75/80℃，停用 ColorOS `horae` 软件温控服务；**完整保留原版 `[BATTERY_CHARGING_CTL]` 电池充电保护与 110℃ 硬件过温熔断底线**。
- **8GB 内存极限优化**：将 ZRAM 从默认 4 GiB LZ4 扩容并切换为 **6 GiB `zstd`**，配套调优 `swappiness=85`、`page-cluster=0`、`vfs_cache_pressure=60` 等 VM 参数。
- **响应调优**：调整 SM8250 `schedutil/rate_limit_us=500`、6.18 主线 `3d00000.gpu/polling_interval=10` 与 UFS 预读/关 iostats。

### 5. 全机后台日志洪峰与遥测耗电精修（v1.2 新增）
- **根治 `drmhwc` 每秒 ~240 条日志刷屏**：Slate V2.4 下 `hwc3-service.drm` 每帧持续输出 `Encountered multiple cursor planes for CRTC 93`，导致 `logd` 长期占用 CPU；通过 `persist.log.tag.drmhwc=E` 将其清零，`logd` 占用降至 `0.0%`。
- **压制 `audioserver` AudioBoost / 调试日志刷屏**：动态在开机阶段对 `/system_ext/etc/Multimedia_Daemon_List.xml` 绑定挂载补丁，关闭 `audioBoostEnable` 与 `audioUadUxEnable`，并将默认遗留的 `AudioBoost` / `AudioFlinger` / `AudioTrack` 等 `DEBUG` 日志级别降至 `W`/`E`。
- **关闭 OPPO 后台统计遥测守护进程**：禁用 `ostatsd`、`ostats_pullerd` 与 `ostats_tpd`。

### 6. 防变砖模块保护（Bootloop Guard）
位于 [`modules/tb371fc_bootloop_guard/`](modules/tb371fc_bootloop_guard/)：
- 若连续 2 次开机未能到达 `sys.boot_completed=1`，第 3 次启动阶段自动给其余所有模块写入 `disable` 标记并重启救回，正常开机 10 秒后自动清零计数。

---

## 📦 目录结构

```text
TB371FC-ColorOS17-Enhancement/
├── README.md                              # 本说明文档
├── LICENSE                                # MIT 开源协议
├── build_all.py                           # 一键打包所有 SukiSU/Magisk 模块 zip 到 dist/
├── dist/                                  # 打包好的成品模块（可直接刷入）
│   ├── tb371fc-c17-extreme-perf-v1.2.zip  # 极限性能 + 6GB ZRAM + 扫一扫 10s 卡顿修复 + 后台日志/遥测精修
│   ├── tb371fc-dashboard-v2.0.zip         # 全能控制仪表盘 WebUI（功率表/限充/144Hz/温控切换）
│   └── tb371fc-bootloop-guard-v1.0.zip    # 开机卡米自动禁用模块保护
├── modules/                               # 各模块完整可读源码
│   ├── tb371fc_c17_extreme_perf/
│   ├── tb371fc_dashboard/
│   └── tb371fc_bootloop_guard/
└── tools/
    └── fix_wechat_flutter_vulkan.py       # 微信 Flutter Vulkan 死锁一键修复 + Tinker AOT 编译脚本
```

---

## 🚀 安装与使用指南

### 一、刷入 SukiSU 模块（推荐全部刷入）
1. 将 `dist/` 目录下的 3 个 `.zip` 文件传到平板（或自行运行 `python build_all.py` 重新打包）。
2. 打开 **SukiSU-Nova → 模块 → 从本地安装**，依次刷入：
   - `tb371fc-bootloop-guard-v1.0.zip`（建议先装防卡米兜底）
   - `tb371fc-c17-extreme-perf-v1.2.zip`（含 6GB ZRAM + 温控释放 + 扫码 10s 卡顿修复 + 后台日志/遥测精修）
   - `tb371fc-dashboard-v2.0.zip`（全能控制仪表盘 WebUI）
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
