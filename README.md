# 灵枢监控 · LLMOps Tracer

Windows 中文桌面课设，支持离线 Qwen、兼容 Chat Completions 的云端模型和显式 Mock。问答、摘要、JSON 抽取、批量和失败重放共用 TaskRunner。程序在当前用户的本地目录保存账号、模板、额度流水、运行记录及日志。

从 GitHub 下载源码后，可按下文「从源码运行」启动应用。需要离线推理时运行模型下载脚本，需要 Windows 发布包时运行构建脚本。

## 现场运行

1. 打开 `dist/LingShuTracer/LingShuTracer.exe`。复制到演示机时请复制整个 LingShuTracer 目录，包括 `_internal` 和 `models`。运行 exe 无需安装 Python。建议 64 位 Windows、至少 4 GB 可用内存。
2. 首次启动自行创建管理员，密码至少 8 位。退出登录后可注册普通用户。普通用户可在工作台、批量测试和个人历史之间切换。
3. 在工作台选择 `qwen-local` 和「通用问答」，输入「请用一句话介绍月球。」并运行。换为「人物信息抽取」并输入「小林今年21岁，是程序员。」。首次加载需等待。默认选中 `mock-demo`，每次结果的 provider 均可在历史核实。
4. 在「批量测试」载入 12 条示例，勾选一个或多个模型，确认温度及生成上限后执行。示例测试集 ID 根据规范化数据的内容生成；同一次操作的不同模型各用独立 batch_id。取消后等待当前请求完成。可在后台运行时切换工作台发起另一项任务。
5. 管理员在仪表盘点击查询。默认仅看真实模型，勾选「仅看 Mock」可单看演示记录。支持按 UTC 日期区间、模型 ID 和测试集 ID 筛选。四图、比较表和导出均采用当前筛选。
6. 演示重放时，在 Mock 抽取原文末尾加 `[缺字段]` 或 `[类型错]`。进入「失败重放」，从最终提示词中去掉标记后运行，比较左右输出与耗时。原记录仍保留；`[超时]` 可演示超时分支。
7. 在用户管理调低演示账号日额度，重新用该账号运行，核对额度提示与历史数量。管理员可查询日志、导出 CSV、导出诊断 Markdown、备份及恢复 SQLite。

### 已填充的示例库

源码中的 `datasets/demo.sqlite3`（发布目录下为 `demo.sqlite3`）包含本机真实运行的 13 条 Qwen Trace，以及 1 条单独标记的 Mock 缺字段记录。数据来自虚构文本。为演示已有记录，可在独立演示数据目录启动后，通过管理员的「日志与备份」恢复此库。恢复会先留存当前库并退出登录；示例仅有停用的记录归属账号，再次进入时需自行创建新管理员。管理员勾选个人历史页的「查询所有用户」可查看这些记录。示例库可通过 scripts/make_demo.py 从 docs/local-results.json 重新生成。

### 数据目录与模型

默认数据目录为 `%LOCALAPPDATA%\LingShuTracer`，可在启动前设置 `LLMOPS_HOME` 切换独立演示库。目录中包含 config.json、tracer.sqlite3、logs；同一目录只允许一个桌面实例。模型路径支持绝对路径；相对路径先从数据目录解析，打包版还会查找 exe 同目录的 models。发布包已附带本次验证过的官方外置模型及 LICENSE。

## 从源码运行

在项目根目录的 PowerShell 中运行，使用 CPython 3.11 x64。若没有 py 启动器，用已有 Python 3.11 解释器的绝对路径替换第一条命令中的 `py -3.11`。无需激活环境或修改 ExecutionPolicy。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe main.py
```

本机通过 PyPI 的 Windows wheel 安装 torch 2.15.0，运行时报告 2.15.0+cpu、torch.version.cuda 为 None。PySide6 6.9.3 和对应的 PySide6-Fluent-Widgets 1.11.3 配套。锁定清单用于重现当前环境，requirements.txt 给出直接依赖范围。模型加载调用遵循官方 chat template，仅解码生成段。[Qwen 官方模型卡](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) · [Fluent 安装说明](https://qfluentwidgets.com/zh/pages/install/)

源码调试可在配置页将 local 模型的 path 填为本项目的 `.runtime/models/Qwen2.5-0.5B-Instruct` **绝对路径**，或单独下载到数据目录。下载需要联网和约 2 GB 可用空间，应用启动与本地推理可离线。

```powershell
.\.venv\Scripts\python.exe scripts/download_model.py
```

### 配置云端

在管理员配置页编辑每个模型的 id、provider、endpoint、model_name、timeout、key_env 和 stream。endpoint 为完整 HTTPS Chat Completions 地址，模型名须对应账号实际开通的模型；示例提供 DeepSeek、千问和智谱的可编辑条目。在启动应用的进程环境中配置对应密钥，例如 DEEPSEEK_API_KEY、DASHSCOPE_API_KEY、ZHIPU_API_KEY。设置页只显示环境变量名和配置状态。不要把密钥填入配置 JSON。变更环境变量后重启应用，使进程继承新环境。

默认非流式，无自动重试。兼容 SSE 的服务可设 stream=true，支持最终 usage 帧时同时设 stream_usage=true。超时限制每次网络连接或读取等待。未知 Token、非流式 TTFT 都显示 N/A；同一账号在其他软件中的使用不会计入本地额度。本次尚无真实云端验收记录。

## 统计、校验与额度口径

- 请求成功率按所有已尝试的模型调用统计。结构合规率按有结构校验结果的调用统计。图一的任务通过率把调用成功且结构通过（或无需评估）作为成功。图三每个失败请求只计一个主原因。图四按筛选内留存 Trace 汇总实际执行者的结算额度；账号限额由独立流水管理，删除历史也会保留当日用量。
- 原始 JSON、明确提取后的 JSON、schema 合规、标准答案匹配分别记录。标准答案使用完整 JSON 值比较。采用 Draft 2020-12，导入 schema 需内联；本版本不解析引用。问答和摘要的结构指标为空。重放保留原 schema、标准答案、样本 ID 和执行快照，可单独修改模型和最终提示词。
- 日期图表与历史搜索使用 UTC。额度日边界由 config.timezone 决定，默认 Asia/Shanghai。执行前按最终提示词的 UTF-8 字节数加 32 个包装 Token、再加生成上限预留。完整用量按 provider 或 tokenizer 结算；缺失分量单独估算，远端请求是否已计费不明时按预留保守结算并标 uncertain。崩溃时遗留的 pending 会保守占用原日额度。
- psutil 每约 50 ms 采样本机进程 RSS，并纳入起止值。并发时多个调用共享进程，云端记录体现客户端开销。TTFT 取首个生成 ID 或首个非空内容块。工作台的本地生成速度使用首 token 之后的模型序列 token 数和剩余调用时间，含少量解码开销；云端未取得一致口径时显示 N/A。

## 自动化测试、真机验收与构建

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts/verify_local.py .runtime/models/Qwen2.5-0.5B-Instruct --output docs/local-results.json
.\.venv\Scripts\python.exe scripts/build.py --model-dir .runtime/models/Qwen2.5-0.5B-Instruct
```

PyInstaller 使用 onedir；构建脚本收集 Qt、matplotlib、JSON Schema 资源和 CPU 推理依赖，保留 torch 与 transformers 的 Python 源文件供动态导入与检查。可省略 --model-dir 并另行配置外置权重。构建会重新生成 dist/LingShuTracer，请把使用中的数据保存在用户数据目录。

发布包自检使用临时数据目录，创建临时账号，实际打开九个页面、用工作台发起后台任务并读回 SQLite。下列命令在工作目录生成 JSON 证据；第二条运行真实本地模型。

```powershell
Start-Process .\dist\LingShuTracer\LingShuTracer.exe -ArgumentList '--smoke-report','exe-mock.json' -Wait
Start-Process .\dist\LingShuTracer\LingShuTracer.exe -ArgumentList '--smoke-report','exe-local.json','--local' -Wait
```

云端真机验收需由操作者确认模型及预算后在工作台执行，或在批量页只勾选该云端模型，按同一测试集完成 12 次请求，并导出 Trace。验收状态与原始证据见 [验收矩阵](docs/ACCEPTANCE.md) 和 [阶段记录](docs/PROGRESS.md)。

## 源码入口

main.py 和 services.py 负责组装服务；models.py 定义共享合同。ui_main.py 与 ui_pages 只调用服务。BatchWorker 在 QThread 中调用 TaskRunner，后者统一授权、预留、调用、验证并持久化。LLMEngine 分发到 Mock、本地或云端。DBManager 按线程打开短连接，使用 SQLite 事务结算；Analytics 对 SQLite 筛选聚合，ChartsWidget 负责图表。PromptHub 和 ReplayService 分别保存模板与使用历史快照。项目不内置公开管理员密码。
