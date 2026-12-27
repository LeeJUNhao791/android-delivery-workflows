# Android 应用交付工作流

[English](README.md) · [上手 SOP](docs/getting-started.zh-CN.md) · [Android WebRTC 验收](docs/webrtc-native.zh-CN.md) · [摄像头实测](docs/webrtc-preview.zh-CN.md#用电脑摄像头测试) · [最新发布说明](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/latest)

[![main 分支 Android 交付 CI](https://github.com/LeeJUNhao791/android-delivery-workflows/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/android-delivery-workflows/actions/workflows/ci.yml)
[![最新版本](https://img.shields.io/github/v/release/LeeJUNhao791/android-delivery-workflows)](https://github.com/LeeJUNhao791/android-delivery-workflows/releases/latest)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

上传前检查签名后的 Android App Bundle，也可以验证 Kotlin 或 Flutter 应用的 WebRTC 播放与断流恢复。WebRTC 教程附 Pixel 4 XL 实测结果。

[离线探针输出文本](docs/assets/delivery-demo-transcript.txt) · [渲染脚本](examples/render_offline_demo.py) — *15 秒终端 GIF 由本地纯 Python 离线探针真实运行渲染（对自带降级日志运行 `upgrade.py diagnose`、`preflight.py` 畸形契约退出码 `2`、使用模拟 `.apks` 与桩检查器运行 `check_splits.py`，以及 102 项纯 Python 离线单元测试）。本 GIF 未执行真机、模拟器、JDK、`bundletool` 或 bash 元数据测试。*

![Android Delivery Workflows 15 秒离线 Python 探针演示](docs/assets/delivery-demo.gif)

![AAB 实际预检：6 项通过；同一个签名示例包因版本未递增被拦截](docs/assets/delivery-demo.png)

2026-11-26 对已编译、使用测试密钥签名的 PageProbe 诊断示例执行预检，将实际输出制作成静态可视化。本轮仅做离线 AAB 预检，设备运行和商店上传需另行验证。[复现命令、输入哈希与范围](docs/assets/demo.md)。

| 检查项 | 报告内容 |
| --- | --- |
| 包结构和应用信息 | 包名、`versionCode` 和 `versionName` |
| 上传签名 | 包内内容的签名和签名证书的 SHA-256 指纹 |
| 版本递增 | `versionCode` 是否高于你提供的上一版本 |
| 构建包追溯 | AAB 的 SHA-256 和你提供的源码提交 |

## 快速开始

面向 Agent 的离线交付流程见 [Android delivery skill](skills/android-delivery/SKILL.md)：按需串联 SDK 差异、APK/AAB 检查及明确请求的 MOCK，分别记录证据和退出状态。复制该技能不会安装外部工具，也不会开启真机执行。

准备签名后的 `.aab`、Python 3.11+、JDK 17 和 [bundletool 1.18.1 独立 JAR](https://github.com/google/bundletool/releases/tag/1.18.1)。将[发布配置模板](tools/aab-preflight/release.example.json)另存为 `release.json`，填入预期值。

```sh
python tools/aab-preflight/preflight.py candidate.aab --expect release.json --bundletool path/to/bundletool-all-1.18.1.jar
```

在 `build/preflight/report.md` 查看报告，自动化可以读取同目录的 `report.json`。退出码 `0` 表示通过，`1` 表示候选包被拦截，`2` 表示输入或环境有误。预检可以离线执行，应用商店上传和审核另行完成。

[构建 Kotlin 示例、复现重复版本，或把工作流接到自己的仓库](docs/getting-started.zh-CN.md)。

## APK 16 KB Action 示例

[跨仓库调用示例](examples/apk-16kb-action/README.md)固定 Android SDK Toolkit 的提交 SHA，在 Ubuntu 和 Windows 上调用 Action。合成输入验证通过、对齐失败、输入无效及无适用库四种结果，并在 Actions 摘要和 JSON 报告中展示单一候选、多个候选和未知 AAR 来源。

## 16 KB 运行证据

[运行证据协议与可复用 CI](docs/android-16kb-runtime.md)在 16 KB 模拟器中实际安装、启动并观察一个指定 JNI 事件。固定场景的 Luanti 设置页/返回键 UI 冒烟探测见 [Luanti UI 冒烟指南](docs/luanti-ui-smoke.md)（保留的截图需人工目视复核）。上述结果均与静态检查、ARM 真机验收分别记录。

## BLE 计数器示例

Kotlin 示例扫描 Windows BLE 外设，读取计数、订阅通知，并在断连后重试。查看 [BLE 验收 SOP](docs/ble-recovery.zh-CN.md)和[真机记录](docs/ble-evidence.md)。Pixel 4 XL 自动恢复订阅并在 11.643 秒内收到新通知。Kalama 首次连接返回 GATT 133。

## ADB 升级与安装诊断

构建同一个示例的两版 APK，检查覆盖安装后本地记录是否保留，并诊断低版本安装被拦截的原因。Kalama（Android 15）实测从版本 1 升到 2 后记录保留，降级安装被系统拦截。[ADB 升级验收 SOP](docs/adb-upgrade.zh-CN.md)

## WebRTC 弱网预览验收

用固定视频源跑正常、限速和断网恢复场景，记录首帧、接收端统计和恢复耗时。[上手 SOP](docs/webrtc-preview.zh-CN.md)

## 原生预览与 Flutter 桥接

用 Kotlin 调试页运行同一组 WebRTC 场景，也可通过 Flutter 平台通道启动原生接收页。[原生预览与桥接 SOP](docs/webrtc-native.zh-CN.md)

相关项目包括 [Android SDK Toolkit](https://github.com/LeeJUNhao791/android-sdk-toolkit) 的 SDK/JNI 交付、[AI App Regression](https://github.com/LeeJUNhao791/ai-app-regression) 的跨端回归，以及 [GLB Dimension Check](https://github.com/LeeJUNhao791/glb-dimension-check) 的静态 3D 尺寸检查。

[贡献指南](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md) · [安全策略](SECURITY.md) · [MIT 许可证](LICENSE)
