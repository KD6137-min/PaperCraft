# 简阅 · 试卷生成器（Windows 标准答题卷）

面向「简阅」自动阅卷系统的标准化答题卷生成器。教师用左侧表单设置试卷，右侧实时预览纸张；在预览中上下拖动主观题分隔线；导出矢量 PDF 与坐标 JSON，使每一张印刷纸、每一个填涂单元、每一道主观题都具有确定的毫米级几何位置，供扫描后校准、裁切与 OMR 使用。

- 完全离线；无账号、联网、AI 模型或服务器。
- 技术栈：Python 3.11 + PySide6（Qt Widgets）+ QPainter/QPdfWriter + PyMuPDF（PDF 校验）+ PyInstaller。
- 纸张默认 **364 × 257 mm 横向**（沿用参考 PDF 尺寸），双栏、奇偶页密封线镜像。

![主界面](docs/screenshots/main_window.png)

> 本仓库包含可运行软件、导出功能、自动化测试、示例项目与 Windows 构建脚本。Windows 安装包需在 Windows 上构建；本开发环境为 Linux，T16（Windows 干净环境）尚未实测，详见 `docs/test_report.md`。

## 功能

- 试卷基本信息、A/B 卷、目标总分、评分表、密封线开关。
- 学号填涂矩阵：8–16 位可配（默认 11），一列一位、0–9 自上而下，含手写方格、四角局部标记与每行左右行标记。
- 客观题：单选/多选/判断分别设置题量与分值、选项标签；默认 20 题/横排、5 题一组；100 道四选项题可全部排入首页左栏下部（5×23 mm），同时保留 11 位学号矩阵、考试信息与评分表。
- 三级定位标记：每页四角 5×5 mm + 方向标记；每个横排左右定位带；每道客观题独立的左右 1.2×1.6 mm 锚点；每条主观题分隔线左右 4×2.5 mm 黑块。
- 主观题：填空/简答/计算/作图/其他，分值、整块高度、可选提示文字；增删、批量新增、上移下移。
- 预览中拖动共享分隔线：相邻两题等量增减高度，线、黑块、ROI 同步更新；Esc 取消，0.5 mm 吸附，一次拖动一条撤销记录。
- 撤销/重做、缩放（25%–400%）、适合页面、选择联动、机器定位调试层（仅预览）。
- 保存/打开 `.jypaper`（UTF-8 JSON，原子写入）；导出 PDF、PDF + `.layout.json`；打印校准测试页；导出后打开文件夹。
- 版面校验区分错误（禁止导出）与警告（教师确认后可导出）。

## 安装与运行（开发环境）

```bash
python3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python run.py
```

仅运行应用可安装 `requirements.txt`。测试：

```bash
pytest
```

开发与测试环境（实际执行）：Linux x86_64、Python 3.11.18、PySide6 6.7.3、PyMuPDF 1.24.10、pytest 8.3.3、pytest-qt 4.4.0。依赖版本已锁定。

## 教师快速流程

1. 启动后填写学校、课程、班级、考试时长、卷型；确认目标总分。
2. 设置学号位数；在客观题区输入单选/多选/判断题量与每题分值（无需逐题录入题干）。
3. 左侧“主观题”新增题目，设置题型、分值与整块高度（含题号/提示带）。
4. 在右侧预览中把鼠标移到主观题分隔线，出现上下箭头后拖动；状态栏实时显示两题高度。Esc 取消，Ctrl+Z 撤销。
5. 保存 `.jypaper`；导出 **PDF** 或 **PDF + JSON**。打印时务必选择“实际大小/100%”，禁止“适合纸张”缩放；先用“打印校准测试页”测量 100 mm 标尺。

## 导出物

- 矢量 PDF：可打印、文本可选择、无调试层、无学生信息、无参考图。
- `.layout.json`：与 PDF 同源，记录页面/页框/栏/密封区、全部标记（含中心、尺寸、owner、搜索容差）、客观题横排、每道题的填涂 ROI/作答 ROI、主观题分隔线、学号每位每数字 ROI、`layout_hash` 与 `pdf_sha256`。Schema 见 `docs/schema/layout.schema.json`，协议说明见 `docs/layout_protocol.md`。

## 目录

```text
app/
  main.py                 应用入口
  model/                  项目、题型、纸张常量、毫米坐标
  layout/                 学号矩阵、客观题网格、主观题题块、分页、校验
  render/                 预览与 PDF 共享的 draw_page、字体加载
  export/                 PDF、清单、导出编排、校准页
  storage/                .jypaper 读写
  ui/                     主窗口、属性面板、预览视图、拖动、撤销
references/               原始参考 PDF（两页）
examples/                 示例 .jypaper / PDF / .layout.json / 校准页
docs/                     审计、协议、测试报告、打印验证计划、叠加图、Schema
tests/                    80 个自动化测试
tools/build_examples.py   重新生成示例
build_windows.ps1         Windows 打包脚本
.github/workflows/        Windows CI
```

## 测试结果摘要

`pytest`：**80 passed**（Linux offscreen）。覆盖 0/1/5/15/16/19/20/21/39/40/41/99/100/101/200 题、多选 5 选项、判断 2 选项、学号 8/11/12/16 位、拖动/取消/撤销、缩放映射、保存重开、PDF 尺寸与字体、PDF/JSON 标记对齐（300 DPI 最大中心误差 ≤0.057 mm，阈值 0.3 mm）、模拟旋转/缩放/透视/裁边的扫描配准、缺失标记显式失败。详见 `docs/test_report.md`。

## Windows 打包

在 Windows 10/11 x64 上：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
# 单文件： .\build_windows.ps1 -OneFile
```

生成 `dist\JianYuePaperDesigner\`（onedir，推荐）或单文件 exe；脚本包含依赖安装、测试（可 `-SkipTests`）、Qt 插件与字体资源收集、版本信息。GitHub Actions 配置见 `.github/workflows/build-windows.yml`；若未在 Windows 上实际运行，不得视为已交付可用 EXE。

## 已知限制与未验证项

- **Windows 安装包未在 Windows 上构建/实测**（当前环境为 Linux）；T16 待 Windows 或 CI 实测。
- 未做实物打印/复印/扫描链路测试；定位尺寸与容差为工程初值，需按学校打印机与扫描仪实测确认。
- 规范中的两张答题卡参考 JPG 未随材料提供；学号矩阵与客观题样式按规范毫米参数实现（见 `docs/reference_audit.md`）。
- 实际学号位数/学校固定规则未确认（默认 11，可配 8–16）。
- 未实现跨考生散页匹配、逐题题库编辑、Word 导出、个性化印刷。
- 主观题题框不可跨栏/页；超高时拒绝导出并提示调整。
- 字体采用随包分发的 **Droid Sans Fallback**（CJK，Apache 2.0）+ **DejaVu Sans**（拉丁/数字，Bitstream Vera/DejaVu 许可）。原因：Qt 6.7.3 嵌入 Noto Sans CJK 后文本层会把部分汉字映射为兼容部首，复制/检索异常；Droid 只含 CJK，故显式指定 DejaVu 作为拉丁回退，保证各 Windows 环境字形与文本层一致。详见审计文档。
- 清单中的 `pdf_sha256` 依赖 PDF 元数据/压缩，字节级哈希可能随 Qt 版本变化；几何一致性以 `layout_hash` 与栅格对齐为准。

## 许可与第三方

- 代码由本项目开发。
- `app/resources/fonts/DroidSansFallbackFull.ttf`：Apache License 2.0；`DejaVuSans*.ttf`：Bitstream Vera/DejaVu 许可。许可证文本随附于同目录。
- PySide6（LGPL-3.0/商业双许可）、PyMuPDF（AGPL-3.0/商业双许可）为运行依赖；对外分发二进制时请按各自许可证履行义务（本仓库提供完整源代码）。
- `references/` 中为用户提供的参考试卷，仅用于版式审计，不参与导出。
