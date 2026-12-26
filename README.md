# GFX100S V2.1 社区补丁

> [!IMPORTANT]
> **非官方社区项目，与富士胶片（Fujifilm）无关；仅供学习研究与个人非商业使用；使用风险自负。**
>
> **本项目不商用、不卖启动卡、不传播动画和音频。**

本仓库仅提供开源补丁源码与构建脚本，不包含任何富士官方固件文件；请使用者自行从富士官网获取 2.13 固件后在本地构建。

## 本地构建状态

适用机型为 **GFX100S**，目标固件为 **2.13**。请在[富士 GFX100S 官方固件页面](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/)核对机型和版本。请将官方固件和本地构建产物留在个人电脑上，不要随提交、议题或发布附件上传。

**当前公开文件还不足以独立完成构建。** 即使已取得 2.13 固件，仍需补齐下列项目依赖。下载 GitHub 的源码压缩包后，不能直接复制到 SD 卡使用。

| 公开脚本 | 用途 | 尚未随仓库提供的依赖举例 |
| --- | --- | --- |
| [compose.py](src/compose.py) | 组合补丁 | `package.py`、`af5/` |
| [pc_build.py](src/pc_build.py) | 本地构建与检查 | `gfx_sd.packing`、`log_trial`、`verify` |
| [verify_v20.py](src/verify_v20.py) | 离线验证 | `verify_v19_crop` |

## V2.1 功能与源码

| 功能 | 研究内容 | 相关文件 |
| --- | --- | --- |
| 人脸与眼部对焦 | AF5 局部复检、侧脸补搜、R2 Lite 眼位候选与短时跟踪，沿用上游 KCF2 和 30 秒定时逻辑 | [advisory21.c](src/advisory21.c)、[side21.c](src/side21.c)、[carry21.inc](src/carry21.inc) |
| 胶片模拟 | REALA ACE（RA）与 FORTE CHROME（FC）的成像处理，关注取景预览和 JPEG 输出的一致性 | [compose.py](src/compose.py) |
| 星芒、黑柔与柔焦 | 清晰度设为 `-3`、`-4`、`-5` 时，分别对应四线十字星芒、黑柔与柔焦 | [starburst_cross4.c](src/starburst_cross4.c)、[clarity_softglow.c](src/clarity_softglow.c) |
| 四档数码裁切 | Fn 键循环选择 80、60、40、24 MP 或关闭裁切，配合取景框线和拍后回显 | [crop_fn.S](src/crop_fn.S)、[crop_osd.c](src/crop_osd.c)、[crop_postview.c](src/crop_postview.c)、[crop_rsz.S](src/crop_rsz.S) |
| 镜头暗角校正 | 针对美科 GF 85mm F1.8 STM 的校正参数 | [lens_shading_meike85.c](src/lens_shading_meike85.c) |

这些功能仍处于社区实验阶段。请在测试前备份重要照片和设置，分别检查实时取景、机内回放和保存后的照片。

## 致谢

本项目基于 [xlxsui/gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware) 的 v34 工作，感谢上游作者提供 GFX100S 2.13 框架、RA/FC 胶片模拟、AF5、KCF2 和定时逻辑，也感谢参与测试与反馈的社区伙伴。
