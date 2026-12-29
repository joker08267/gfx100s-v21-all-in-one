# GFX100S V2.1 社区补丁

> [!IMPORTANT]
> **非官方社区项目，与富士胶片（Fujifilm）无关；仅供学习研究与个人非商业使用；使用风险自负。**
>
> **本项目不商用、不卖启动卡、不传播动画和音频。**

本仓库仅提供开源补丁源码与构建脚本，不包含任何富士官方固件文件；请使用者自行从富士官网获取 2.13 固件后在本地构建。

## V2.1.2-rc.1 · 四档 JPEG 裁切修复（预发布）

修复使用 Fn 裁切后，手机或电脑仍将 JPEG 主图识别为约 100 MP 的问题。普通单张、L 尺寸、4∶3 是本次验证的目标。按下快门时记录该张的档位，后续按 Fn 改变下一张的取景框，不应改写正在处理的照片。主图裁切窗口、JPEG 编码尺寸及照片信息使用同一档位。

| Fn 档位 | JPEG 主图宽 × 高 | 实际像素 |
| --- | ---: | ---: |
| 关闭 | 11648 × 8736 | 101.76 MP |
| 80 MP | 10368 × 7776 | 80.62 MP |
| 60 MP | 8960 × 6720 | 60.21 MP |
| 40 MP | 7296 × 5472 | 39.92 MP |
| 24 MP | 5664 × 4248 | 24.06 MP |

保留公开版的取景框线、拍后回显、对焦、滤镜及诊断日志。这次只移植静态 JPEG 输出修复。没有加入实时取景放大，也没有改变 RAW 输出规则。全尺寸、其他比例和特殊模式请以实际成片为准。

> [!WARNING]
> **公开版组合仅在电脑验证。** 同一套裁切改动在另一套本地组合上拍出了上述五种尺寸，拍完 80 MP 再切 60 MP 时未复现卡死。样本有限，尚不能确认所有机内任务和缓冲区的时序都安全。请先备份照片，阅读[验证范围和限制](BUILD.md#验证范围和限制)。

## 从源码构建

`main` 默认构建 **V2.1.2-rc.1**。需要保留 V2.1.1 的原始输出时，在完整构建命令末尾加 `--legacy-v211`，并选择新的输出目录。

**现在可以不读取旧版启动包，在本地重建 V2.1.1。** 在 Windows 上使用 GFX100S 官方 **2.12 和 2.13** 两个 DAT、此项目的源码和固定版本的公开上游依赖，重建的两个文件均与原发布版逐字节相同。无需下载 v24、v34 或 D34.2-R 成品。

**完整构建仍有两个预编译依赖。** 上游 FujiMod 提供的 XP4 加载器和快速读卡模板共 7,748 字节。它们不在本仓库中。完整构建还会使用上游的基础差分资源。严格限定为纯源码加两个 DAT 时，依赖仍不齐全。

- [按步骤复跑完整构建并核对 SHA-256](BUILD.md)
- 只验证 10 组 ARM 模块时，无需固件或上述两个组件，使用 `build.py modules`。
- `build.py audit` 校验本地 DAT 并复编模块。只给 2.13 时返回 2。两份 DAT 都匹配时返回 0，该模式不输出启动文件。
- 本次复现请使用 **v2.1.2-rc.1** 标签或对应的 main 提交。旧标签保留发布时的源码快照。源码压缩包不能直接放入相机使用。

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
| 静态 JPEG 输出 | 按张记录档位，校验图像任务和缓冲区，按画质与像素数分开计算编码参数 | [crop_photo.S](src/crop_photo.S)、[crop_guard.S](src/crop_guard.S)、[crop_jpeg.py](rebuild/crop_jpeg.py) |
| 镜头暗角校正 | 针对美科 GF 85mm F1.8 STM 的校正参数 | [lens_shading_meike85.c](src/lens_shading_meike85.c) |

这些功能仍处于社区实验阶段。请在测试前备份重要照片和设置，分别检查实时取景、机内回放和保存后的照片。

## 致谢

感谢 [Zane0227/GFX100S-LiveCrop T7.1](https://github.com/Zane0227/GFX100S-LiveCrop/commit/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b) 的 JPEG 尺寸和画质参数处理代码。本项目沿用公开版四档尺寸及按键顺序，相关改编遵循 [GPL-2.0](LICENSES/GPL-2.0-only.txt)。

本项目基于 [xlxsui/gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware) 的 v34 工作，感谢上游作者提供 GFX100S 2.13 框架、RA/FC 胶片模拟、AF5、KCF2 和定时逻辑，也感谢参与测试与反馈的社区伙伴。
