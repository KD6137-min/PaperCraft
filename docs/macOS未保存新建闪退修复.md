# macOS 未保存时新建闪退

核对日期：2026-12-06。

## 原因与复现

本机三份 `答题卡生成器-2026-12-06-*.ips` 报告均为 SIGSEGV，调用栈经过
`QWebEnginePagePrivate::didRunJavaScript`、PySide 的 `runJavaScript` 结果转换、
`PySide::qStringToPyUnicode` 和 `QUtf8::convertFromUnicode`。

原生菜单通过 `runJavaScript` 执行编辑命令，并直接回传 JavaScript 布尔值。
在当前 Apple Silicon / PySide6 6.7.3 环境中，这条结果转换路径会发生内存访问错误。
源码已有异步确认弹窗的工作区改动，但仅使用该改动仍可复现退出码 139；
新报告 `Python-2026-12-06-171333.ips` 的顶部调用栈与用户的 App 崩溃一致。

## 修复

- `desktop/app.py` 将菜单命令结果转换成 JSON 文本后回传，再明确比较 `'true'`。
- “新手引导”入口采用相同处理；拒绝操作时的 `'false'` 不能按非空字符串当作成功。
- 保留当前编辑器已有的异步确认弹窗，取消或 Esc 保留编辑，确认新建先写恢复草稿。
- 新增真实 WebEngine 回归 `desktop/unsaved_smoke.py`，接入 macOS 和通用桌面打包验收。

## 验证

- 修复前同一条原生“新建”测试触发 SIGSEGV；修复后源码验收通过。
- 验收覆盖取消新建、Esc、确认新建、草稿写入失败、打开项目取消，检查内容、历史和草稿。
- 同时检查原生命令和引导返回成功/失败两种值，并保留 PDF 及字体验收。
- 相关 Python 回归 23 项通过，JavaScript 草稿、历史和工具栏回归 16 项通过。
- 源码结果：`build/unsaved-new-source-fixed/results.json`。
- 本地 App/DMG 使用 `./build_macos.sh --skip-tests` 重建；脚本仍执行完整的 macOS 打包版 smoke。
- 打包版 10 项检查全部通过：`build/macos-frozen-smoke-3EW2oI/results.json`；App 签名校验和 DMG 校验通过。

本次没有发布更新清单、上传云端或替换 Applications 内的安装。
