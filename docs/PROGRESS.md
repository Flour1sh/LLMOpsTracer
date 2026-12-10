# 开发与实测记录

## 阶段一 · 工程基础

2026-12-10，Windows x64。起点仅有 AGENTS.md，SHA-256 为 EE059164F0A9FD93180B7719C8F2C791C89A4234B2990717FA470E25D3CDF75B。目录没有 Git 工作树。

| 文件 | 实际变更 |
|---|---|
| requirements.txt、requirements.lock.txt、.gitignore | 项目依赖、已安装版本和运行产物排除规则 |
| models.py | 请求、结果、Trace、会话和校验数据类型 |
| config_mgr.py、config.example.json | 原子配置保存、模型文件与环境变量自检 |
| db_manager.py | SQLite 基础表、索引、连接与快照 |
| llm_engine.py | 明确标记的 Mock 问答、摘要和抽取 |
| main.py | 首版环境自检窗口 |
| tests/test_foundation.py | 空库重开、损坏配置保留、Mock 数据合同 |

使用现有 CPython 3.11.8 x64 运行 `-m venv .venv`；运行 `.venv/Scripts/python -m pip install -r requirements.txt`、`-m pip freeze`。PyPI 的 Windows torch 实测为 2.15.0+cpu，CUDA 为 None。未修改全局环境。

`-m unittest discover -s tests -v` 首轮因沙箱临时目录禁止原子重命名出现 3 个错误。改用项目临时目录并在许可环境运行，3/3 通过。以 QT_QPA_PLATFORM=offscreen 运行首版 main()，使用 QTimer 200ms 自动关闭；首次测试脚本绑定参数错误，修正测试后退出码 0。此阶段仅确认窗口和基础设施。

## 阶段二 · 服务主链

auth_service.py 实现会话、改密与角色校验；tracer_core.py 实现并发预留、计时和 RSS 采样；validator.py 实现严格 JSON、提取及 Draft 2020-12 校验；prompt_hub.py 保存模板与实际提示词；llm_engine.py 接入 requests 和 CPU Qwen；replay_service.py、services.py、analytics.py、logger_mgr.py 提供受权服务、统计及诊断；scripts/download_model.py 和 scripts/verify_local.py 提供独立模型下载与真机验收。新增 tests/test_core.py。

项目 Python 运行 `-m unittest discover -s tests -v`，共 9 项通过（3.510 秒），覆盖并发额度、跨账号权限、重放关联、HTTP 故障和结构校验。已下载 Qwen 官方外置权重；没有发现三个示例云模型的密钥环境变量。云端 HTTP 模拟测试与真机状态分开记录。

## 阶段三 · 桌面主链

main.py 组装桌面应用与单实例数据目录锁，ui_main.py 管理首次初始化、登录、改密及退出，ui_pages/common.py、workbench.py 提供工作台、历史和错误反馈，batch_worker.py 以 QThread 执行任务。tests/test_desktop.py 通过实际 Qt 按钮运行 Mock，检查结果和历史明细。`-m unittest discover -s tests -p test_desktop.py -v` 通过 1 项（0.752 秒）。第三方 Fluent 库报告 Qt 弃用警告。

真实 CPU 验收以 HF_HUB_OFFLINE=1、OMP_NUM_THREADS=4 执行 scripts/verify_local.py，问答 1 次、统一测试集抽取 12 次全部完成，原始结果和采样写入 local-results.json。

## 阶段四 · 批量、比较与管理

dataset_io.py、datasets/sample_extraction.json 和 ui_pages/batch.py 实现 12 条虚构样本、JSON/CSV 预览、内容哈希与逐模型批次。charts_widget.py、ui_pages/dashboard.py 以 SQLite 筛选结果绘制四张图并显示有效分母。ui_pages/replay.py、admin.py 接通左右重放、用户、模板、配置、备份和导出。tests/test_integration.py 与 tests/test_worker.py 检查完整流程、还原失败、普通用户菜单与取消。

运行 `-m unittest discover -s tests -v`，17 项通过（17.923 秒）；12 条批量的入队按钮 88.8 ms，取消后实际仅落库 1 条。首次坏备份测试因测试自身没关闭 SQLite 句柄而在清理临时目录时报错，修正句柄管理后通过。

## 阶段五 · 真机、回归与发布

scripts/build.py 实现分目录构建和发布包替换、CPU 推理依赖与外置模型归档；desktop_smoke.py 对发布程序创建临时库并点击工作台入口；scripts/make_demo.py 汇编虚构测试记录。README.md 给出源码、exe、云端配置、额度与现场演示操作。datasets/demo.sqlite3 保留 13 条真实本地 Trace 和 1 条独立 Mock 失败；示例账号停用，首次打开自行创建管理员。

- 真实权重从 Qwen 官方仓库下载，模型只读取本地文件。问答和 12 条抽取共 13/13 调用成功，另单独完成真实摘要。12 条抽取结构全部通过，字段完全匹配 3 条。原始证据见 local-results.json 和 local-summary.json。
- 首次 PyInstaller 数据路径相对 spec 目录解析失败，改用绝对路径。初包窗口启动成功但真实推理缺少 unittest.mock，补入延迟导入。复建时旧发布目录文件受限，构建改为在新的暂存目录生成完整发布包再交换目录。最终两个 exe 自检均成功退出（码 0），见 exe-mock.json、exe-local.json。
- tests/test_desktop.py 和 test_worker.py 验证额度错误、处理中取消与关闭窗口；tests/test_integration.py 增加实际 CSV 导入、双模型同集与重开持久化。最终执行 `-m unittest discover -s tests -v`，21/21 通过，23.135 秒。按钮处理 4.8 ms。依赖运行 `-m pip check` 成功。Ruff 格式及 E4/E7/E9/F/I 检查通过。
- Windows 桌面独立演示窗口完成推理中拖动、切页、读回结果及修改提示词后重放。见 DESKTOP-CHECK.md。用户以 Esc 停止后结束桌面操作，随后仅整理交付材料。
- 云端 HTTP 及 SSE 模拟测试通过。按用户选择，真实云端调用及本地/云端同集实测保持 NOT TESTED。更多证据、测量范围见 ACCEPTANCE.md。
