# GFX100S V2.1 社区补丁

> [!IMPORTANT]
> **非官方社区项目，与富士胶片（Fujifilm）无关；仅供学习研究与个人非商业使用；使用风险自负。**
>
> **本项目不商用、不卖启动卡、不传播动画和音频。**

本仓库仅提供开源补丁源码与构建脚本，不包含任何富士官方固件文件；请使用者自行从富士官网获取 2.13 固件后在本地构建。

## V2.1.1 本地复现

**现在可以不读取旧版启动包，在本地重建 V2.1.1。** 在 Windows 上使用 GFX100S 官方 **2.12 和 2.13** 两个 DAT、此项目的源码和固定版本的公开上游依赖，重建的两个文件均与原发布版逐字节相同。无需下载 v24、v34 或 D34.2-R 成品。

**完整构建仍有两个预编译依赖。** 上游 FujiMod 提供的 XP4 加载器和快速读卡模板共 7,748 字节。它们不在本仓库中。完整构建还会使用上游的基础差分资源。严格限定为纯源码加两个 DAT 时，依赖仍不齐全。

- [按步骤复跑完整构建并核对 SHA-256](BUILD.md)
- 只验证 9 组 ARM 模块时，无需固件或上述两个组件，使用 `build.py modules`。
- `build.py audit` 校验本地 DAT 并复编模块。只给 2.13 时返回 2。两份 DAT 都匹配时返回 0，该模式不输出启动文件。
- 完整复现请使用 **main 分支**。历史标签保留发布时的源码快照。源码压缩包不能直接放入相机使用。

请在[富士 GFX100S 官方固件页面](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/)核对机型及版本，以官网实际提供的下载为准。请自行准备有权使用的旧版文件，勿上传固件、编译结果或启动卡内容。

### 提交前检查

在完整 Git 克隆中，运行 `python -I -B check_public.py` 检查暂存区和本地各引用可达的历史对象。该检查拒绝 BIN、DAT、压缩包、二进制内容及 LFS 指针。仍请人工审查源码来源与文字内容。

## V2.1 功能与源码

| 功能 | 研究内容 | 相关文件 |
| --- | --- | --- |
| 人脸与眼部对焦 | AF5 局部复检、侧脸补搜、R2 Lite 眼位候选与短时跟踪，沿用上游 KCF2 和 30 秒定时逻辑 | [advisory21.c](src/advisory21.c)、[side21.c](src/side21.c)、[carry21.inc](src/carry21.inc) |
| 胶片模拟 | REALA ACE（RA）与 FORTE CHROME（FC）的成像处理，关注取景预览和 JPEG 输出的一致性 | [compose.py](rebuild/compose.py) |
| 星芒、黑柔与柔焦 | 清晰度设为 `-3`、`-4`、`-5` 时，分别对应四线十字星芒、黑柔与柔焦 | [starburst_cross4.c](src/starburst_cross4.c)、[clarity_softglow.c](src/clarity_softglow.c) |
| 四档数码裁切 | Fn 键循环选择 80、60、40、24 MP 或关闭裁切，配合取景框线和拍后回显 | [crop_fn.S](src/crop_fn.S)、[crop_osd.c](src/crop_osd.c)、[crop_postview.c](src/crop_postview.c)、[crop_rsz.S](src/crop_rsz.S) |
| 镜头暗角校正 | 针对美科 GF 85mm F1.8 STM 的校正参数 | [lens_shading_meike85.c](src/lens_shading_meike85.c) |

这些功能仍处于社区实验阶段。请在测试前备份重要照片和设置，分别检查实时取景、机内回放和保存后的照片。

## 致谢

本项目基于 [xlxsui/gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware) 的 v34 工作，感谢上游作者提供 GFX100S 2.13 框架、RA/FC 胶片模拟、AF5、KCF2 和定时逻辑，也感谢参与测试与反馈的社区伙伴。
