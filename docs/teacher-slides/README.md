# 教师图解 PPT（当前推荐版本）

- `【教师使用说明】答题卡生成器_图解版.pptx`：8 页、16:9，可编辑标题、说明、框线和箭头。
- 同名 PDF：便于直接查看或发送给教师。
- `assets/`：从本地实际界面重新截取的图片；未使用原使用文档中的截图。
- 本版本替代此前的长篇教师手册；不介绍未完成的参考答案 Word 功能。

## 内容

1. 产品用途与识别标记：只生成学生答题卡，不生成试题。
2. 菜单栏与试卷预览区。
3. 基本信息实时预览。
4. 客观题默认值、添加和删除题型。
5. 主观题默认值及「选中位置 → 前/后 → 题型 → 添加」。
6. 点击题目操作弹窗、拖动上下边缘。
7. 自动排版及菜单栏底部总分：不足/超出红色，达标绿色。
8. 保存项目和导出 PDF。

自动排版按界面实际行为说明：填空题连续排布，首页可能利用剩余空间，并非所有题目都强制独占一栏。

## 重新生成

在仓库根目录、已配置运行环境的终端执行：

```powershell
.venv-win/Scripts/python.exe -m tools.capture_teacher_slides
powershell -ExecutionPolicy Bypass -File tools/make_teacher_slides.ps1
.venv-win/Scripts/python.exe -m tools.check_teacher_slides
```

截图使用独立测试服务器和 Qt 浏览器，不修改教师正在编辑的页面。测试浏览器临时隐藏实验性导出入口，不更改正式界面。生成依赖本机 WPS 演示 COM；只关闭脚本创建的演示文稿。图片嵌入 PPT，不依赖外部文件。若要生成到其他目录，可给 PowerShell 脚本传入 `-OutputDirectory`。
