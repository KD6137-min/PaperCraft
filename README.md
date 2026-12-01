# 简阅 · 试卷生成器（Windows 标准答题卷）

面向「简阅」自动阅卷系统的标准化答题卷生成器。教师用左侧表单设置答题卡，右侧实时预览纸张；在预览中上下拖动主观题分隔线、拖动题干图片；导出矢量 PDF。每张纸、每个填涂格、每道主观题都有确定的毫米级几何位置，供扫描后校准、裁切与 OMR 使用。

- 完全离线；无账号、联网、AI 模型或服务器。
- 技术栈：Python 3.11 + PySide6（Qt Widgets）+ QPainter/QPdfWriter + PyMuPDF（PDF 校验）+ PyInstaller。
- 纸张默认 **364 × 257 mm 横向**，双栏、奇偶页密封线镜像。
- **界面只导出 PDF**（坐标清单保留为内部校验/后续接口，不再作为教师导出项）。

![主界面](docs/screenshots/main_window.png)

> Windows 安装包需在 Windows 上构建；本开发环境为 Linux，T16（Windows 干净环境）尚未实测，详见 `docs/test_report.md`。

## 版式规则（本期确定）

- **首页左半栏只放客观题**，第一道主观题必在右半栏或以后；客观题固定首页左栏，绝不排入右栏。
- 每排 **20 道**客观题；默认样卷为 20 道单选（每题 1.5 分，共 30 分）。首页左栏最多 5 排（100 题）；更多客观题会明确报错并要求减少题量，不缩格、不转入右栏。
- **大题号**按题型自动生成：一、选择题；二、填空题；三、计算题；四、简答题；五、论述题……（缺席题型自动跳过）。同一大题内的小题号从 1 开始；表格与状态栏显示“三2”这样的“大题号+小题号”。
- 评分表按模板生成：题号行显示大题号（一、二…）与小题分栏（三1、三2…），下方“分数”“阅卷教师签名”行为空白，由教师填写；增删题目、增删题型时列与题头同步更新。
- 主观题使用**整栏单元格**：不再嵌套内框，只有题块上下分隔线与内部定位黑块；题干图片可放在题块内任意位置。
- 首页左侧密封区字段：学号、班级、姓名、考试日期；学号填涂矩阵保留本系统高密度竖列设计。
- 字体继承教务处模板：正文宋体、标题/大题题头黑体、拉丁数字 Times New Roman。Windows 使用系统 SimSun/SimHei/Times New Roman；开发环境使用随包分发的宋体/黑体/Times 等价字体（AR PL UMing、Droid Sans Fallback、Liberation Serif）。

## 功能

- 基本信息、A/B 卷、目标总分、评分表、密封线开关。
- 学号矩阵 8–16 位（默认 11），高密度竖列，含手写方格、四角局部标记与每行左右行标记。
- 客观题：单选/多选/判断分别设置题量、分值、选项标签；20 题/横排、5 题一组；三级定位标记（页角、横排侧标、逐题锚点）。
- 主观题：填空/简答/计算/作图/论述/其他；分值、整块高度、可选文字；增删、批量新增、上下移。
- **分页控制**：主观题表格“新页”勾选框或“所选题移到下一页”按钮，把该题放到下一页左栏；也可以点“+ 新增一页”增加末尾空白答题页。
- **题干图片**：为选中的主观题上传图片，图片默认贴近题块顶部；在右侧预览中按住图片即可拖动到题块内任意位置；可设置图片宽度或一键清除。
- 预览拖动共享分隔线：相邻两题等量增减高度，线、黑块、ROI 同步；Esc 取消，0.5 mm 吸附，一次拖动一条撤销记录。
- 撤销/重做、缩放 25%–400%、适合页面、双向选择联动、定位调试层（仅预览）。
- 保存/打开 `.jypaper`（UTF-8 JSON，原子写入）；导出 PDF；打印校准测试页；导出后打开文件夹。
- 版面校验区分错误（禁止导出）与警告（确认后可导出），错误在预览中红色高亮。

## 安装与运行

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

开发/测试环境（实际执行）：Linux x86_64、Python 3.11.18、PySide6 6.7.3、PyMuPDF 1.24.10、pytest 8.3.3、pytest-qt 4.4.0。依赖版本已锁定。

## 教师快速流程

1. 新建或打开项目，填写学校、课程、班级、考试时长、卷型与目标总分。
2. 设置学号位数；输入单选/多选/判断题量与每题分值。默认 20 道单选，一横排显示 20 题。
3. 在“主观题”中新增题目，设置题型、分值与整块高度；题号自动显示为大题号+小题号。
4. 需要换页时，在题目行勾选“新页”或点“所选题移到下一页”；需要增加没有题目的答题页，在“分页与空白页”点“+ 新增一页”。
5. 需要题图时，选中题目 →“上传题干图片”，在右侧预览中拖动图片到题块内任意位置。
6. 拖动主观题之间的分隔线调整高度；状态栏显示当前题号与题高。Esc 取消，Ctrl+Z 撤销。
7. 保存 `.jypaper`，导出 **PDF**。打印必须选择“实际大小/100%”，禁止“适合纸张”缩放；先打印校准页并测量 100 mm 标尺。

## 目录

```text
app/
  main.py                 应用入口
  model/                  项目、题型、大题分组、纸张常量、毫米坐标
  layout/                 学号矩阵、客观题网格、大题题头、分页、校验
  render/                 预览与 PDF 共享的 draw_page、模板字体链
  export/                 PDF、内部清单、校准页
  storage/                .jypaper 读写
  ui/                     主窗口、属性面板、预览、拖动、撤销
references/               原始参考 PDF；教务处答题卡模板渲染页
examples/                 示例 .jypaper / PDF / 校准页
docs/                     审计、协议、测试报告、打印验证计划、叠加图、Schema
tests/                    92 个自动化测试
tools/build_examples.py   重新生成示例
build_windows.ps1         Windows 打包脚本
.github/workflows/        Windows CI
```

## 测试结果摘要

`pytest`：**92 passed**（Linux offscreen）。覆盖题量矩阵、首页左栏 100 题容量、客观题超限拒绝、20 题/排、大题号/小题号、分页与空白页、拖动/取消/撤销、题干图片上传/导出/拖动、保存重开、PDF 尺寸与字体、PDF 与内部清单的标记对齐（300 DPI 最大中心误差 ≤0.057 mm，阈值 0.3 mm）、模拟旋转/缩放/透视/裁边的扫描配准、缺失标记显式失败。详见 `docs/test_report.md`。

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
- 客观题固定首页左栏，最多 5 排 × 20 题 = 100 题；超过时明确报错（这是本期版式约束）。
- 首页左栏只有客观题；没有客观题时左栏正文留空，主观题从右栏开始。
- 主观题题块不可跨栏/页；超高时拒绝导出并提示调整。题干图片超过 12 MB 不允许上传。
- 实际学号位数/学校固定规则未确认（默认 11，可配 8–16）。
- 未实现跨考生散页匹配、通用题库编辑、Word 导出、个性化印刷。
- 字体：Windows 优先 SimSun/SimHei/Times New Roman；非 Windows 使用随包等价字体。Noto Sans CJK 不用于正文，因为 Qt 6.7.3 嵌入后文本层会把部分汉字映射为兼容部首。

## 许可与第三方

- 代码由本项目开发。
- `app/resources/fonts/`：
  - `DroidSansFallbackFull.ttf`：Apache License 2.0；
  - `DejaVuSans*.ttf`：Bitstream Vera/DejaVu 许可；
  - `uming.ttc`（AR PL UMing）：Arphic Public License；
  - `LiberationSerif*.ttf`：SIL Open Font License。
  许可证文本随附于同目录。
- PySide6（LGPL-3.0/商业双许可）、PyMuPDF（AGPL-3.0/商业双许可）为运行依赖；对外分发二进制时请按各自许可证履行义务（本仓库提供完整源代码）。
