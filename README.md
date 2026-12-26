# GFX100S V2.1 社区补丁

> [!IMPORTANT]
> **非官方社区项目，与富士胶片（Fujifilm）无关；仅供学习研究与个人非商业使用；使用风险自负。**
>
> **本项目不商用、不卖启动卡、不传播动画和音频。**

本仓库仅提供开源补丁源码与构建脚本，不包含任何富士官方固件文件；请使用者自行从富士官网获取 2.13 固件后在本地构建。

## 本地构建状态

**可从源码编译并链接 9 组 ARM 模块。仅有官方 2.13 固件时，无法生成完整的 SD 启动文件。** 上游 v34 的应用区还依赖 2.12，旧打包器也需要前序版本的产物。[构建范围、核验结果与源码来源](BUILD.md)列出了已验证项目和缺失输入。

请在[富士 GFX100S 官方固件页面](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/)核对机型和版本。官方固件和构建产物只保存在本地。请勿上传到仓库、议题或发布附件。GitHub 自动生成的源码包不能直接放入相机使用。

### Windows 复跑

准备 Python 3.9 或更高版本和 Android NDK r27d（Clang 18.0.4，含 LLD）。在仓库根目录打开 PowerShell。下面的示例使用环境变量 `ANDROID_NDK_HOME` 指向 NDK 根目录，虚拟环境放在仓库外。

```powershell
$envDir = Join-Path $env:LOCALAPPDATA 'gfx21-python'
python -m venv $envDir
$py = Join-Path $envDir 'Scripts\python.exe'
$clang = Join-Path $env:ANDROID_NDK_HOME 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang.exe'
& $py -m pip install -r requirements.txt
& $py -X utf8 -I -B build.py modules --clang $clang
```

模块检查在临时目录运行，成功时返回 0 并打印各段摘要。要核对完整构建的输入，请把示例路径换成本地 2.13 文件的位置。

```powershell
& $py -X utf8 -I -B build.py audit --clang $clang --firmware 'C:\firmware\GXUP0004.DAT'
```

`audit` 会校验整份 DAT 的长度和 SHA-256，复跑模块构建并核对上游的输入要求。单独提供 2.13 时预期返回 2，报告缺少的输入以及 `sd_image_built: false`。固件校验失败或编译失败会返回 1。该命令不会生成可启动镜像。

### 提交前检查

在完整 Git 克隆中，运行 `python -I -B check_public.py` 检查暂存区和本地各引用可达的历史对象。该检查拒绝 BIN、DAT、压缩包、二进制内容及 LFS 指针。仍请人工审查源码来源与文字内容。

## V2.1 功能与源码

| 功能 | 研究内容 | 相关文件 |
| --- | --- | --- |
| 人脸与眼部对焦 | AF5 局部复检、侧脸补搜、R2 Lite 眼位候选与短时跟踪，沿用上游 KCF2 和 30 秒定时逻辑 | [advisory21.c](src/advisory21.c)、[side21.c](src/side21.c)、[carry21.inc](src/carry21.inc) |
| 胶片模拟 | REALA ACE（RA）与 FORTE CHROME（FC）的成像处理，关注取景预览和 JPEG 输出的一致性 | [compose.py](legacy/compose.py) |
| 星芒、黑柔与柔焦 | 清晰度设为 `-3`、`-4`、`-5` 时，分别对应四线十字星芒、黑柔与柔焦 | [starburst_cross4.c](src/starburst_cross4.c)、[clarity_softglow.c](src/clarity_softglow.c) |
| 四档数码裁切 | Fn 键循环选择 80、60、40、24 MP 或关闭裁切，配合取景框线和拍后回显 | [crop_fn.S](src/crop_fn.S)、[crop_osd.c](src/crop_osd.c)、[crop_postview.c](src/crop_postview.c)、[crop_rsz.S](src/crop_rsz.S) |
| 镜头暗角校正 | 针对美科 GF 85mm F1.8 STM 的校正参数 | [lens_shading_meike85.c](src/lens_shading_meike85.c) |

这些功能仍处于社区实验阶段。请在测试前备份重要照片和设置，分别检查实时取景、机内回放和保存后的照片。

## 致谢

本项目基于 [xlxsui/gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware) 的 v34 工作，感谢上游作者提供 GFX100S 2.13 框架、RA/FC 胶片模拟、AF5、KCF2 和定时逻辑，也感谢参与测试与反馈的社区伙伴。
