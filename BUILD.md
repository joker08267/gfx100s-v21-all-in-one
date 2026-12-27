# V2.1.1 本地构建与核验

## 本次验证范围

在 Windows x64 上测试了 Python 3.12、Android NDK r27d（Clang 18.0.4 和 LLD）及 [requirements-full.txt](requirements-full.txt) 指定的包。脚本只在电脑上运行，生成新的本地目录，不安装到相机或存储卡。

| 构建输入 | 作用 |
| --- | --- |
| GFX100S 官方 2.13 DAT | 原版构建使用的启动区及部分区段 |
| GFX100S 官方 2.12 DAT | v34 依赖的应用区。仅有 2.13 时无法替代 |
| 本仓库 main 分支 | V2.1 补丁、诊断源码、30 秒定时、KCF2、快速启动 V2 压缩与验证脚本 |
| [上游 v34 指定提交](https://github.com/xlxsui/gfx100s-firmware/tree/376993ac59a0c110d66ab6cfbac26f9d9ee96d07) | 公开源码、配置、基础差分资源和两个预编译模板，按[依赖清单](rebuild/v34.lock.json)校验 |

**仍未达到所有组件从源码生成的条件。** [FujiMod 的 XP4 组件说明](https://github.com/justjake/fujimod/blob/07f3c76c2e6ddebb0a88cb598a91351057fea13c/crates/recovery/README.md)及 v34 使用了两份已编译模板。当前可核验的公开输入中没有完整的模板生成源码。主仓库不保存这两个文件，也不保存官方固件或构建产物。

- `sd-boot-v1-xp4-loader.generated.bin` 为 2,572 字节。
- `sd-boot-v1-xp4-sd-card-fast-read.generated.bin` 为 5,176 字节。
- `assets/v25/baseline-edits.json.gz` 是上游压缩的基础差分表，也属于外部输入。
- `packed_stage.S` 在本地编译、链接、提取并校验，生成的 256 字节模块不需要预先下载。

## Windows 复跑

在 **main 分支根目录**打开 PowerShell。将 `ANDROID_NDK_HOME` 指向 NDK r27d，示例的 DAT 路径替换成本地文件。选择一个位于代码仓库和存储卡以外的工作位置。不要使用旧版压缩包作为输入。使用过的依赖目录可以重复使用，输出目录必须是新目录。

### 1. 准备独立环境

```powershell
$work = Join-Path $env:LOCALAPPDATA 'gfx-v211'
$py = Join-Path $work 'env\Scripts\python.exe'
$clang = Join-Path $env:ANDROID_NDK_HOME 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang.exe'
$fw212 = 'C:\firmware\GFX100S_2.12_GXUP0004.DAT'
$fw213 = 'C:\firmware\GFX100S_2.13_GXUP0004.DAT'
$deps = Join-Path $work 'v34-376993a'
$out = Join-Path $work 'result-001'
python -m venv (Join-Path $work 'env')
& $py -m pip install -r requirements-full.txt
```

如只复编独立模块，可改用 `requirements.txt`，运行下列第一条命令即可。第二条命令额外检查 DAT。校验值来自项目的本地参考记录，不代表厂商数字签名。

```powershell
& $py -X utf8 -I -B build.py modules --clang $clang
& $py -X utf8 -I -B build.py audit --clang $clang --native-dat $fw212 --firmware $fw213
```

### 2. 单独取得上游依赖

这一步需要联网。下载器只向 GitHub 请求清单指定的 55 个文件，逐项核对 SHA-256，不下载任何旧版启动包。下载器不接收本地固件路径。如果已持有该提交的完整依赖，可直接把 `$deps` 指向对应目录，文件须保持 Git 原始行尾。

```powershell
& $py -X utf8 -I -B fetch_v34.py --dest $deps --allow-upstream-templates
```

### 3. 离线完整构建

```powershell
& $py -X utf8 -I -B build.py full --clang $clang --native-dat $fw212 --firmware $fw213 --upstream $deps --allow-upstream-templates --output $out
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $out 'FFINIT.BIN'),(Join-Path $out 'FFBOOT.BIN')
```

脚本先校验两份 DAT 和全部上游输入，在临时目录重编带 D34.2-R 日志的 v34 基线。随后在内存中应用原有的 30 秒定时、KCF2 和 V2.1 补丁，重新打包并执行快速启动 V2 压缩。旧成品在这个流程中没有输入路径。旧版摘要只用于校验。

## 预期结果

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `FFINIT.BIN` | 41,096 | `2d3442e3aec2a88d549827915a45275b600b502ad6f858ac91db928433011368` |
| `FFBOOT.BIN` | 19,787,776 | `2e1269acc5529325d0d092bd3b488229fb48a1dee4d387ea05dee5698b9f8591` |

完整构建在写文件前检查目标摘要，写入后再次读回。目录中的 `report.json` 记录输入摘要、使用的模板、基线摘要、区域检查和模拟器结果。未授权使用模板、输入版本错误、依赖被修改、已存在的输出目录或禁用 Python 断言都会阻止完整构建。

本次电脑复现与本地留存的两个原发布文件逐字节相同。离线模拟恢复了 78,839,808 字节的应用映像，并通过单比特损坏拒收测试。这些检查验证复现结果，不代表新增功能、速度提升或实机安全认证。请勿上传输出目录。

## 可以复跑的检查

独立模块检查模式的构建入口 [build.py](build.py) 调用 [src/package.py](src/package.py)。它用 Clang 和 LLD 生成临时 ARM ELF，检查未解析符号、内存范围、模型布局及历史记录。临时文件在检查后清理。脚本不联网，不操作存储卡，不读取旧版启动包。

| 模块 | 与 V2.1 原构建记录的比较 |
| --- | --- |
| 裁切缩放、取景框、回显、柔光、美科暗角校正、十字星芒 | 比较各自的 `.text` 段 SHA-256 |
| AF5 | 比较两个加载段的文件大小和内存大小 |
| R2 Lite 与眼部流程 | 比较代码 11,040 字节、补搜 914 字节、工作区 2,624 字节。另校验训练所得排序树的编译结果 |
| 裁切按键 | 比较三个代码段的大小 |

[参考记录](src/reference.json) 仅保留原工程的摘要和大小。历史记录没有覆盖全部模块的逐字节校验。链接检查不能证明机内内存独占、对焦效果或启动安全。

## 代码和模型来源

- 完整构建使用 [rebuild/](rebuild/) 的组合、压缩和校验代码。[legacy/](legacy/) 保留旧版流程用于对照。它不在构建路径中。

- [AF5 及侧脸辅助代码](https://github.com/joker08267/gfx100s-lens-adapter-edition/tree/5642ec433186ffcf6546273d2cdd56d6adfcedce/src)与该版使用的源码逐文件核对。AF5 包含模型参数，R2 Lite 复用其中的推理函数。
- [v34 眼部基础代码](https://github.com/xlxsui/gfx100s-firmware/tree/376993ac59a0c110d66ab6cfbac26f9d9ee96d07/src/eye_search)包含重采样与眼部补搜。这里的补搜文件带有本项目 D34.2-R 诊断改动。`ranker.inc` 将上游训练得到的 12 棵眼部排序树按特征、阈值、子节点及分数列出，保持可读、可检查。
- [GPL-2.0 文本](LICENSES/GPL-2.0-only.txt)随上述上游代码提供。项目维护者遵循自用研究、不销售启动卡的发布原则，第三方代码保留各自的许可和署名。
