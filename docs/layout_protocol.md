# 机器定位协议（Layout Protocol 1.0）

本协议由导出的 `.layout.json` 描述，是简阅后续校准、裁切与 OMR 的唯一结构依据。PDF 与清单由同一个 `LayoutResult` 派生；坐标采用 `page_top_left_mm`（页面左上角原点，X 向右、Y 向下，单位毫米，正值宽高）。清单 JSON Schema 位于 `docs/schema/layout.schema.json`，独立校验器为 `app/export/manifest_export.py::validate_manifest`。

## 1. 页面与栏

| 字段 | 含义 |
| --- | --- |
| `page_frame` | 每页外框矩形；奇数页 x=36…352，偶数页 x=12…328，y=14…246 mm（默认纸型） |
| `divider` | 中间分栏线：`x` 与 `y1/y2` |
| `seal` | 密封线所在侧 `left/right` 与线 x 坐标 |
| `columns` | `column_id`（`p1-L`、`p1-R`）及整栏矩形 |
| `footer` | 实际页脚文字 |

页码从 1 开始；题目显示编号从 1 开始、全局连续。题目稳定 ID 为 UUID 派生字符串，不是显示题号。

## 2. 三级标记协议

所有标记均为**实心矩形**，`role` 区分用途；`owner_type/owner_id` 指向唯一边界或题目；`center` 一律由 `rect` 推导；`search_tolerance_mm` 是识别时的初始搜索容差。

| role | 尺寸 mm | 位置 | owner |
| --- | ---: | --- | --- |
| `page_corner` | 5 × 5 | 四角，中心距纸边 8 mm | page |
| `page_direction` | 2.5 × 5 | 左上角标右侧 (13, 5.5) | page |
| `objective_question_anchor` | 1.2 × 1.6 | 题号上方左右 ±2.15 mm，中心 y0+1.8 | objective_question |
| `objective_row_anchor` | 3 × 1.5 | 横排左右定位带，每个选项行及上下界 | objective_row |
| `student_id_corner_anchor` | 4 × 2.5 | 学号区四角 | student_id |
| `student_id_row_anchor` | 3 × 1.5 | 学号 0–9 每行左右成对 | student_id |
| `subjective_boundary_anchor` | 4 × 2.5 | 每条主观题分隔线左右端点外 1.5 mm | boundary |

不变量：

- N 道客观题 → `2N` 个逐题锚点（每题 LEFT/RIGHT）；每个横排有 k 个选项 → `2(k+2)` 个横排侧标。
- 每条主观题分隔线 → 左右 2 个边界黑块；相邻题共享分隔线时只生成一个 boundary ID 与一对黑块，上题 `bottom_boundary_id` 与下题 `top_boundary_id` 引用同一 ID。
- 默认 100 道四选项题：400 个填涂 ROI、200 个逐题锚点、60 个横排侧标；另加每页 4 个角标、1 个方向标记、学号 110 个 ROI 与 24 个学号标记。
- 标记不接触页框、分栏线、题号文字、填涂 ROI 或相邻标记；最窄净距为相邻逐题锚点 1.3 mm。

## 3. 客观题几何

横排原点 `(x0, y0)`，宽度 153.4 mm（默认 20 题/排）：

```text
xc = x0 + 6 + (c + 0.5) × 6.8 + floor(c / 5) × 1.8
题号中心 y = y0 + 4.6
锚点中心 (xc ± 2.15, y0 + 1.8)
四个填涂中心 y = y0 + 8 / 12 / 16 / 20
横排侧标中心 y = y0 + 1.5、各选项中心、y0 + 22
```

`option_labels` 可配置（单选默认 A–D，多选默认 A–E，判断默认 对/错）。不同选项数 k 的横排高度为 `23 + 4(k − 4)` mm，选项中心为 `y0 + 8 + 4j`。

## 4. 学号矩阵

每位一列，0–9 自上而下；列节距 5.5 mm、行节距 4.0 mm、填涂目标 4.0 × 2.5 mm。每列顶部可选手写方格。清单 `student_id_region.bubbles` 给出 `digit_index`（1 起）、`value`（"0"–"9"）、`row_index`、`rect` 与 `center`；`handwrite_rects` 为手写方格。项目文件只保存结构，不保存学生实际学号。

## 5. 主观题与分隔线

主观题 `question_rect` 为整块矩形（含题号/提示带），`answer_roi` 为扣除题号带和左右标记带后的作答区域。整块最小高度 = 题号带 8 mm + 净作答最小高度（填空 12 / 简答 25 / 计算·作图 35 mm）+ 底部安全边距 4 mm；`answer_roi` 高度 = 整块高度 − 12 mm，确保净作答高度不小于题型最小值。分隔线 `segments` 为水平线段；两端黑块中心 y 与 `boundary.y` 完全一致，黑块与线端净距 1.5 mm。拖动分隔线时，线、两端黑块、相邻两题高度与两题 ROI 在同一次模型变更中更新。

## 6. 清单与哈希

- `layout_hash`：规范化几何（页面、标记、题目矩形、边界、分值目标）的 SHA-256，不含 PDF 哈希、路径、时间戳、缩放或 UI 状态。
- `pdf_sha256`：最终 PDF 文件字节的 SHA-256；在 PDF 发布前计算。
- 同一 `.jypaper` 项目重新打开并导出，应得到相同 `layout_hash`；PDF 字节可能因元数据/压缩不同而不同，几何一致性以 `layout_hash` 与栅格对齐校验为准。
- 清单校验器拒绝 NaN、越界矩形、重复 ID、未解析引用、锚点计数错误、题号不连续与统计不一致。

## 7. 坐标使用流程（简阅侧建议）

1. 300 DPI 扫描，转灰度；先检测每页四角 5×5 黑块；四角齐全才求 Homography。
2. 用 Homography 投影所有标记预期位置，在小窗口内以尺寸/填充率区分局部黑块（1 mm ≈ 11.81 px）。
3. 依据左右横排侧标插值选项行 y，结合逐题左右锚点得到每题列中心与 ROI。
4. 标记缺失、数量错误、歧义或残差超限 → 明确失败/转人工，不以最近黑点替代。
5. OMR 以“印刷基底 + 学生填涂增量”判断，避免把印刷字母/数字误判为填涂；学号每位单选，空填/多填转复核。

`examples/verify_scan_geometry.py` 可在导出 PDF 上模拟旋转、缩放、透视、裁边并输出叠加图与残差报告。
