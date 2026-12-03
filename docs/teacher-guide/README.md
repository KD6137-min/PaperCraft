# 教师使用手册：维护说明

面向教师的交付文件：
- `teacher-guide.docx`：可编辑排版稿。
- `teacher-guide.pdf`：经 WPS 实际打开并导出的 10 页阅读版。
- `teacher-guide.md`：同内容的纯文本版本，便于版本对比。

本次基于教师原稿重写，保留基本信息、客观题、主观题添加及边界拖动等主题，并补齐用途边界、快速上手、直接改分、题图删除、项目保存、PDF 打印检查与常见问题。

文档不介绍尚未面向教师发布的试验性导出功能，截图也不展示该入口。

## 更新方式

1. 修改 `content.json`。它是段落、表格、图注的单一源文件。
2. 如界面改变，运行 `python -m tools.check_web_ui`，再运行 `python -m tools.capture_teacher_guide` 更新 `assets/` 中的高清截图。截图在隔离浏览器中生成，不使用个人浏览器资料。
3. 运行 `python -m tools.make_teacher_guide` 生成 DOCX 与 Markdown。
4. 在安装 WPS 的 Windows 上运行 `powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File tools/export_teacher_guide_pdf.ps1` 导出 PDF。检测到已打开的工作文档时脚本会中止。
5. 运行 `python -m pytest tests/test_teacher_guide.py -q`，并目视检查 PDF 图文与分页。若页数改变，需同步修改首页查阅表。

## 验证范围

- 标题、正文与表格均为可编辑文本；图片是当前版本界面的高清截图。
- PDF 为 A4 纵向手册；这不意味着系统生成的试卷也是 A4。
- DOCX 已用本机 WPS 验证；其他办公软件可能存在排版差异。直接分发教师时优先使用已检查的 PDF。
- 原始用户文档未被覆盖。
