# 课程验收矩阵

2026-12-10，Windows x64 build 26200，Python 3.11.8。真实云端验收按用户决定暂缓。其余状态对应下表所列的本机测试范围。

| 第 11 节验收项 | 状态 | 实测方法、证据与边界 |
|---|---|---|
| 基础 1 · AI 核心 | PASS | 本地 Qwen 离线问答 1 条、人物抽取 12 条，另单独执行摘要。源码与 exe 均成功进行真实本地推理。见 [本地结果](local-results.json)、[摘要结果](local-summary.json)、[exe 本地自检](exe-local.json)。摘要触达生成上限，存在事实偏差；本项验证调用功能。 |
| 基础 2 · Python GUI | PASS | Qt 登录、单次工作台、历史、批量、后台九个页面通过应用测试；Windows 桌面实际切页、拖动、读取结果及失败重放见 [窗口核验](DESKTOP-CHECK.md)。 |
| 基础 3 · 用户权限 | PASS | 注册、初始化、改密、禁用、跨账号拒绝、服务端权限和并发额度均有测试。额度为零时按钮弹窗且模型未调用。见 [测试输出](unittest.txt)。 |
| 基础 4 · 本地持久化 | PASS | 服务重新打开同一数据库，已有用户可重新登录，历史、日志、模板、配置可读。见 test_restart_retains_state_and_account_disabling。 |
| 基础 5 · 配置与资源 | PASS | 损坏配置保留、自检、原子保存、缺模型拒绝、外置模型解析均有验证。设置页编辑 JSON 并重新登录应用配置。见 test_foundation.py、test_integration.py 和发布包自检。 |
| 进阶 1 · 网络接口 | NOT TESTED | requests 适配器已实现；模拟普通和 SSE 响应、401/403、429、500、超时与畸形响应通过。真实云服务调用、云端 TTFT 与同本地的真实横比留待配置密钥和授权预算后验收。本次未消费云额度。 |
| 进阶 2 · SQLite | PASS | 临时库事务预留与结算、模板 CRUD、Trace 删除与父子约束、在线快照、合法还原和坏备份保护已测。示例库 integrity_check 返回 ok；13 条真实本地记录及 1 条 Mock 失败记录。见 [示例库](../datasets/demo.sqlite3)。 |
| 进阶 3 · 结果可视化 | PASS | 实际窗口渲染 SQLite 驱动的四个图位及模型比较。真实无失败时饼图区显示空态；用 Mock 校验失败数据验证原因计数。None 分母、两个 Mock 模型的同数据集批次比较已自动验证。 |
| 进阶 4 · 多任务并发 | PASS | 单次与批量在 QThread 执行，共用全局并发限制。测试验证竞态下仅一个请求获得足额预留、按进度取消、退出时等待活动线程。见 test_worker.py、test_core.py。 |
| 进阶 5 · 日志监控 | PASS | 轮转文件和数据库事件、带调用帧的异常日志、筛选、CSV 公式防护和 Markdown 诊断报告进入集成测试。见 test_dataset_to_replay_report_and_backup。 |
| 进阶 6 · 软件打包 | PASS | PyInstaller 6.22.3 Windows onedir 实物在 dist/LingShuTracer。最终 exe 以隔离临时库执行 Mock、真实 Qwen 并退出，两个进程退出码均为 0。见 [Mock 自检](exe-mock.json)、[Qwen 自检](exe-local.json)。仅在本台 Windows 机器验证。 |
| 特色功能 | PASS | 装饰器测量成功与异常、保留独立的结构和内容结果、失败重放生成新 Trace、固定测试集和模型对比均已验证。真实跨供应商比较依赖进阶 1。 |
| 质量要求 | PASS | 本轮 21 项自动化测试全部通过，历时 23.135 秒。34 个 Python 文件通过 Ruff 格式检查及 E4/E7/E9/F/I 规则检查；pip check 无依赖冲突。按钮响应和内存实测如下。第三方 Qt/Fluent 产生弃用和解释器清理警告。 |

## 实测读数

| 范围 | 结果 |
|---|---|
| Qwen 单次冷启动问答 | 15.64 秒，其中首个生成 Token 为 13.09 秒 |
| 12 条热启动抽取 | 平均每条 3.84 秒，平均首 Token 0.77 秒；输入 1,518、输出 340 个 Token |
| 结构与内容 | 12/12 通过 schema，3/12 与标准答案完全相符。仅反映此模型、模板与虚构小样本 |
| 进程峰值 | 问答加 12 条抽取的最大采样值 3,048.5 MiB；最终 exe 单条本地自检为 3,092.5 MiB。采样间隔约 50 ms |
| GUI 响应 | 最终测试按下 12 项批量启动按钮到返回 4.8 ms，待处理模型请求在后台继续执行 |
| 发布包 | 含外置 988,097,824 字节的模型权重，目录约 1.73 GiB。exe SHA-256 为 2c5bf437da20297c59b1758ece3ca3ee8c91602a520e9a1ec3c8591862eae13d |

## 复验命令

在仓库根目录运行。为核实本地离线状态，可在当前 PowerShell 会话设置 `$env:HF_HUB_OFFLINE='1'`。报告使用 UTF-8。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/verify_local.py .runtime/models/Qwen2.5-0.5B-Instruct --output docs/local-results.json
.\.venv\Scripts\python.exe scripts/verify_local.py .runtime/models/Qwen2.5-0.5B-Instruct --summary-only --output docs/local-summary.json
.\.venv\Scripts\python.exe scripts/build.py --model-dir .runtime/models/Qwen2.5-0.5B-Instruct
Start-Process .\dist\LingShuTracer\LingShuTracer.exe -ArgumentList '--smoke-report','exe-mock.json' -Wait
Start-Process .\dist\LingShuTracer\LingShuTracer.exe -ArgumentList '--smoke-report','exe-local.json','--local' -Wait
```

若复验云端，在配置页确认 endpoint、model_name、环境变量状态与超时，获准后用工作台执行一次；做同集比较时勾选真实云模型、载入相同示例并执行 12 次。按同一 dataset_id 导出双方结果，记录具体模型、参数、样本数和缺失用量。
