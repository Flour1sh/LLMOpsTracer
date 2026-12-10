"""Preview a dataset and submit one comparable batch per selected model."""

from pathlib import Path

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QFileDialog, QHBoxLayout
from qfluentwidgets import BodyLabel, CaptionLabel, CheckBox

from config_mgr import RESOURCES
from dataset_io import load_dataset
from ui_pages.common import JobPage, button, choices, fill, memo, protect, row, table


class BatchPage(JobPage):
    def __init__(self, s, session):
        super().__init__(s, session, "批量测试")
        self.dataset = None
        self.info = CaptionLabel("选择 JSON 或 CSV 测试集")
        row(
            self.layout,
            button("载入示例", self.sample),
            button("导入文件", self.choose),
            self.info,
        )
        self.preview = table()
        self.layout.addWidget(self.preview)
        self.templates = choices([])
        self.options = {}
        models = QHBoxLayout()
        for m in s.config.data["models"]:
            option = CheckBox(m["id"])
            option.setChecked(m["provider"] == "mock")
            self.options[m["id"]] = option
            models.addWidget(option)
        self.layout.addLayout(models)
        self.parameters()
        row(
            self.layout,
            self.templates,
            BodyLabel("温度"),
            self.temp,
            BodyLabel("生成上限"),
            self.limit,
        )
        self.job_controls("执行所选模型")
        self.output = memo(True, 80)
        self.layout.addWidget(self.output)
        self.refresh()

    def refresh(self):
        self.template_rows = [
            t
            for t in self.s.prompts.list(self.session)
            if t["task_type"] == "extraction"
        ]
        self.templates.clear()
        self.templates.addItems([t["name"] for t in self.template_rows])

    @protect
    def sample(self):
        self.load(RESOURCES / "datasets/sample_extraction.json")

    @protect
    def choose(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "导入测试集", "", "测试集 (*.json *.csv)"
        )
        if name:
            self.load(Path(name))

    def load(self, path):
        dataset = load_dataset(path)
        self.dataset = dataset
        self.info.setText(f"{path.name} · {len(dataset.cases)} 条 · {dataset.id}")
        fill(
            self.preview,
            dataset.cases,
            {"case_id": "样本", "input": "输入", "expected_output": "标准答案"},
        )

    @protect
    def start_job(self):
        if not self.dataset or self.templates.currentIndex() < 0:
            raise ValueError("请载入测试集并选择抽取模板")
        models = [name for name, check in self.options.items() if check.isChecked()]
        requests = self.dataset.requests(
            self.s,
            self.session,
            self.template_rows[self.templates.currentIndex()]["id"],
            models,
            self.temp.value(),
            self.limit.value(),
        )
        self.output.clear()
        self.launch(requests)

    @Slot(object)
    def on_result(self, rec):
        self.output.append(
            f"{rec.request.case_id} · {rec.request.model_id} · {rec.call_status} · "
            f"{rec.error_type or '通过'} · {rec.latency_ms:.1f} ms · {rec.id[:10]}"
        )
