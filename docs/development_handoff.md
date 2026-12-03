# 开发与迁移交接记录

更新日期：2026-12-03。

## 当前开发方向

- 当前主方案是校内使用的网页版，入口为 `python -m web.server`，本机地址为 `http://127.0.0.1:8080/`。
- 桌面版保留为备用方案，入口为 `python run.py`。桌面版此前完成的菜单、图片拖动缩放、图标等改动需要保留。
- 后续界面与排版开发优先修改 `web/`；不要把所有网页变化直接改到桌面版。桌面版未来同步要求见 [desktop_sync_backlog.md](desktop_sync_backlog.md)。
- 网页使用 `web/model.py`、`web/layout.py`、`web/presentation.py` 适配共享模型和绘制引擎；浏览器交互在 `web/static/`。
- 教师免登录，用 `.jypaper` 文件保存试卷；当前没有账号和云端项目库。

## 已完成的主要工作

- 网页矢量预览、PDF 导出、文件打开保存、可调宽度的左侧栏、自动换行的紧凑题目卡片、可拖动停靠的缩放按钮。
- 点击预览题目显示现代浮动菜单，再次点击收起；点击空白处清除选中。支持页栏移动、相邻题交换、删除、上传题干图和图片拖动缩放。
- 客观题默认仅有单选，支持增删题型；新增题型默认 10 题，多选题同行可设置 2–8 个选项；字段显示“数量”“分值”。
- 主观题添加位置采用“前／后”滑动双选；按连续题型生成大题，增删、排序后重新编号。大题标题如“三、填空”，小题如“1（2分）”。
- 评分表、密封线固定保留；扫描参考几何、填写字段顺序、填写线方向、提示框、填空下划线、学号交替底色、五题分组间距均已调整。
- “自动排版”是一次性按钮：填空题连续排；第一页右栏填空题下方剩余不少于三分之一栏高且容得下首道非填空题时接排；其余非填空题每题一栏；末题在左栏时利用空闲右栏。完成后保存位置，教师可继续手动布局。
- “上一页”默认在上一页右栏末尾放置 50 mm，余下空间续到下一页。贴底约束只用于放置，完成后解除；上下沿和题高数值编辑共用布局规则。
- 修复续答无法收回、共用边缘拖不动、左右栏往返后留空的问题。续答主段必须填至栏底，续答下沿进入栏首吸附区可完全收回；拖动溢出后再拖回不会把后题永久锁在下一栏。
- 已添加 Windows 任务栏图标、构建图标工具、Docker Compose 和 systemd 部署配置、网页版打包工具。

详细界面和排版要求见 [web_deployment.md](web_deployment.md)、[desktop_sync_backlog.md](desktop_sync_backlog.md)、[scan_reference_geometry.md](scan_reference_geometry.md)。

## 暂缓的二维码问题

- 目前仅第一页有二维码，实际实现仍为 `PD1:` 加压缩坐标清单，见 [qr_protocol.md](qr_protocol.md)。
- 内容包含主观题及续答段的题号、页码、矩形坐标、纸张和页角定位信息；不包含客观题填涂框坐标。
- 标准纸型二维码约 31.2 mm，右边缘距密封线 1 mm。已通过数字图像解码测试；用户报告实际打印后扫码困难，实际打印问题尚未解决。
- 用户要求暂缓处理此问题，并确认阅卷电脑能访问校内服务器。
- 后续候选方案：二维码仅存短版式编号，详细坐标由服务器持久保存。该方案尚未实施，尚无版式编号存储或查询服务；实施时须处理旧版式留存、备份和扫描端兼容。

## 迁移与部署状态

- 当前工作目录为 `E:\paperdesign`。本机运行环境为 Windows、Python 3.10.11、Node 24.14.1；依赖固定在 `requirements.txt` 和 `requirements-dev.txt`。
- 用户希望将完整项目迁移到另一台 Windows 电脑 `192.168.1.4`，目标用户名为 `kd6-137-windows`，计算机名为 `desktop-47kkag5`。
- 已确认目标 22 端口可达；非交互 SSH 登录返回 `Permission denied (publickey,password)`。尚未向该电脑传送项目或修改环境。
- 用户最新要求先把全部已有开发成果提交到 Git，再继续迁移。迁移须包含 Git 历史、源码、字体和图标资源、测试、文档、示例和参考文件。
- `.venv`、`.venv-win` 和缓存应在目标电脑重新创建；`build/` 是可重新生成的部署包、测试导出和日志。不要把运行环境直接复制当作可用安装。
- 浏览器内尚未保存的教师试卷不属于源码仓库；迁移前应由教师保存为 `.jypaper`。
- 另一个既定校内部署目标为 `192.168.1.11`、SSH 用户 `root`；SSH 认证同样尚未通过，不能把本地更新当作已经部署到该服务器。

## 验证与启动

```powershell
python -m venv .venv-win
.\.venv-win\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv-win\Scripts\python.exe -m web.server --host 127.0.0.1 --port 8080
```

网页验证命令：

```powershell
.\.venv-win\Scripts\python.exe -m pytest tests/test_web.py tests/test_cut_qr.py -q
node --test tests/web_editor.test.mjs
.\.venv-win\Scripts\python.exe -m tools.check_web_ui
.\.venv-win\Scripts\python.exe -m tools.check_cut_qr
```

最近网页版回归：40 项 Python 测试、26 项 JavaScript 测试、完整浏览器交互验收和数字二维码解码均通过；浏览器验收包含“第4题上一页 → 第3题左右栏往返 → 共用边缘上下拖动 → 收回续答 → 修改普通字段保留手工布局 → 再执行自动排版”的操作顺序。2026-12-03 提交前补齐依赖后，全量 Python 测试也已通过。数字二维码解码通过不代表用户打印问题已解决。

源码完整检查使用 `.\.venv-win\Scripts\python.exe -m pytest -q`；重新打包网页使用 `.\.venv-win\Scripts\python.exe -m tools.package_web`。
