# Windows Codex 接手提示词

请在 Windows 上接手 PaperCraft（答题卡生成器），完成本机验收、生成可交付的 Windows EXE 安装器，并在现有发布凭据可用时更新云端 Windows 下载与签名更新清单。请直接执行，遇到失败继续定位修复；只有缺少无法自行取得的凭据或必要信息时才向我说明具体阻塞。

## 已完成的工作与事实

- 仓库：`https://github.com/KD6137-min/PaperCraft`，分支 `main`。交接时应用版本为 `1.1.1`，最新代码提交为 `9193923`，已推送。请拉取最新 main，交接文档可能位于后续提交。
- macOS 的“编辑后未保存，点击新建闪退”已修复。堆栈指向 PySide6 6.7.3 的 `runJavaScript` 布尔值转换；共享原生入口现在回传 JSON 文本，并明确判断 `'true'` / `'false'`。编辑器使用异步确认框，取消/Esc 保留编辑，确认替换前保存恢复草稿，草稿失败则保留原文档。
- Windows 和 Mac 使用共享的 `desktop/app.py`、`web/static/`，上述修复已经进入 Windows 构建。旧 Windows EXE 没有这些改动，但尚未证明旧 Windows 必然出现与 Mac 相同的 SIGSEGV，请准确区分风险和实测结论。
- **Windows CI 已全绿，安装器已生成，不要把它当作仍未解决的构建失败。** 成功运行：<https://github.com/KD6137-min/PaperCraft/actions/runs/47669450184>，构建源码提交 `9193923`。
- 已通过 JavaScript/Python 测试，以及启动冻结 EXE 的完整原生 smoke，含未保存新建取消、Esc、确认、草稿写入失败、打开取消、原生回调成功/失败、保存、撤销重做、PDF 和关闭。
- CI 安装包为 `dist/releases/1.1.1/answer-card-1.1.1-windows-x64.exe`。产物入口：<https://github.com/KD6137-min/PaperCraft/actions/runs/47669450184/artifacts/15996890773>。ZIP 约 446 MB，内含程序目录、安装器、验收结果和日志；可先查看 ZIP 路径再提取所需文件。
- CI 使用 `build_installer.ps1 -Unsigned`，main 构建不等于正式 tag 构建。该包尚未完成本机安装/升级验收，也没有签名更新清单；不能直接宣称正式发布完成。
- 云端网页、Mac DMG 已是 1.1.1；交接时 Windows 云端下载仍为 1.1.0，Windows 更新清单没有替换。

## 本轮验收相关改动

不要重复调查下面已解决的问题：

1. `3069429`：构建失败时输出 `results.json` 和日志；工作流始终上传失败报告。
2. `325ec00`：无显示器模式下动画逐帧位移检查不可靠；改为验证动画配置、暂停/恢复及系统“减少动态效果”。
3. `9193923`：后续“打开无主观题项目”用例忘记处理新增的未保存确认框，现已明确等待并确认。

此前失败属于上述验收问题，修正后完整 CI 已通过。不要删掉 `desktop/unsaved_smoke.py` 的关键回归，也不要通过跳过 smoke 来完成发布。

## 先读这些文件

- `docs/macOS未保存新建闪退修复.md`
- `docs/安装版更新与发行.md`
- `docs/安装目录与旧版迁移验收.md`
- `docs/发行记录-1.1.1.md`、`docs/发行记录-1.1.0.md`
- `build_desktop.ps1`、`build_installer.ps1`
- `desktop/unsaved_smoke.py`、`desktop/smoke.py`
- `tools/check_organized_installer.py`、`tools/check_windows_upgrade.py`、`tools/check_windows_rollback.py`
- 若发布云端，另读 `docs/无感发布操作说明.md`。

## 执行步骤

### 1. 同步并确认本机环境

先检查 Git 工作区和本机运行中的应用，保留已有修改与教师文档。工作区干净时拉取 main；有修改则用隔离 worktree 接手，避免强制覆盖。确认包含 `9193923` 或其后续修复。

使用 Windows Python 3.11、项目开发依赖、Node 和已核验的 Inno Setup 6 编译器。优先复用已有 `.venv-win`。PowerShell 中逐条执行并检查退出码：

```powershell
git status --short --branch
git fetch origin
git pull --ff-only origin main
& .\.venv-win\Scripts\python.exe -m pip install -r requirements-dev.txt
```

没有虚拟环境时先用可用的 Python 3.11 创建；不要假设 Mac 的路径、SSH 配置或凭据在 Windows 上存在。

### 2. 在真实窗口复核修复

启动源码版或已验证的 CI 程序，用原生“文件 → 新建”入口测试：修改课程名后新建，分别取消、按 Esc、确认。取消后文字及撤销历史保留；确认后新文档清空、旧内容可在草稿恢复。再测未保存时打开文件取消、撤销重做、保存到中文路径、导出 PDF、关闭保护及重新打开。

运行现有 `--smoke-test` 自动覆盖草稿写入失败、布尔回调两种结果等场景。每次使用全新隔离目录。不要把重复执行已有测试当成进度；已通过的同一提交可复用 CI 报告，本机重点补真实窗口和安装/升级路径。

### 3. 构建并验收安装器

如需重建，使用项目脚本构建共享网页编辑器客户端，不要误打包旧 Widgets 界面：

```powershell
node --test tests/*.test.mjs
& .\.venv-win\Scripts\python.exe -m pytest
.\build_desktop.ps1 -Python .\.venv-win\Scripts\python.exe -SkipTests
.\build_installer.ps1 -Python .\.venv-win\Scripts\python.exe -Unsigned
```

上面 `-SkipTests` 仅因为前两条已经执行；必须保留冻结 EXE 的 smoke。`-Unsigned` 产物仅用于这一阶段的安装验收。

优先使用 `tools/check_organized_installer.py` 验收 Layout=2：独立安装目录、同路径重装、教师文件保留、卸载与旧便携版迁移。运行前检查其固定编译器路径和 `build/installer-baseline/` 基线是否存在。该脚本使用隔离 AppId 和快捷方式；保留这种隔离，不要拿生产安装做可丢弃测试。

升级/回退脚本可能仍含 1.0.0→1.1.0 或旧平铺目录假设。先阅读并适配实际的 1.1.0→目标版本及 Layout=2，再在隔离环境执行。不要把旧报告或单纯重装冒充此次升级/回退验收。

### 4. 正式版本与签名

发行私钥应在原 Windows 开发机当前用户的 `%LOCALAPPDATA%/PaperCraftRelease/signing-key.dpapi`，绑定机器和账户。请检查文件是否存在，并使用 `tools.release_signing` 验证签名能力。Mac 上没有这把私钥；交接时 GitHub 仓库未列出可用的签名 secret。

不要输出、提交或上传私钥/服务器密码，不要调用 `init` 重新生成信任根来绕过缺失密钥。若私钥不存在或无法解密，完成其他验收并交付测试包，明确报告签名阻塞；不要把未签名清单发布到自动更新入口。

正式打包前核对远端 tags、云端已有版本资产与版本号。若 1.1.1 尚无冲突，按既有发行规则固定干净源码提交及对应 tag，再重建，使包内 `版本信息.json` 的 `release: true`、`dirty: false`、commit 与 tag 一致。已有 tag/版本资产不得移动或覆盖；若需要新版本，先核对各平台版本关系并记录原因。

在版本确定、验收通过且已有私钥可用后，执行不带 `-Unsigned` 的安装器构建，生成匹配的 `stable.json`；用客户端内置公钥验证，并核对安装器版本、大小与 SHA-256。Ed25519 更新签名不等于 Windows Authenticode，不能宣称没有 SmartScreen 提示。

### 5. 云端 Windows 发布

服务器为 `47.109.153.33`，入口为 `https://47.109.153.33/answer-card/`。优先查本机现有 SSH 配置；`papercraft-cloud` 别名仅确认在 Mac 上配置过。没有连接凭据时只报告此阻塞，不要从聊天日志提取或传播密码。

按现有发行文档发布 Windows 版本化安装器，校验完整 SHA-256 和大小后，再原子切换 `answer-card-windows.exe` 与 `answer-card-updates/stable.json`。备份旧指向，验证公网下载/Range、版本与清单签名。本轮修改 Windows 下载即可；网页、Mac 包和服务器上其他应用不需要重新部署。

## 最终交付

给我实际可取的 EXE 安装器路径（若已发布则给下载链接）、版本、SHA-256、源码提交、签名状态和验收结果文件位置。分别说明“程序回归通过”“安装/升级通过”“云端更新完成”各自的事实。记录仍未完成的项目及具体原因。

如有修复，提交并推送；更新发行/验收文档。任务结束时说明 Git 工作区和分支状态。完成已经具备条件的工作后再汇报，不要只停在建议或计划。
