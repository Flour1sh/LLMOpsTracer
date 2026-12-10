"""Four SQLite-backed plots embedded in a native Qt canvas."""

import matplotlib

matplotlib.use("qtagg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False


class ChartsWidget(FigureCanvasQTAgg):
    def __init__(self):
        self.figure = Figure(figsize=(8, 4), layout="constrained")
        super().__init__(self.figure)

    def update_charts(self, data):
        self.figure.clear()
        axes = self.figure.subplots(2, 2).flatten()
        titles = [
            "每日调用与任务通过率（UTC）",
            "模型平均耗时（ms）",
            "失败主原因",
            "用户额度消耗（Token）",
        ]
        for ax, (key, rows), title in zip(axes, data.items(), titles):
            ax.set_title(title, loc="left", fontsize=9)
            if not rows:
                ax.text(
                    0.5,
                    0.5,
                    "暂无数据",
                    ha="center",
                    va="center",
                    transform=ax.transAxes,
                )
                ax.set_xticks([])
                ax.set_yticks([])
                continue
            labels = [r["label"] for r in rows]
            values = [r["n"] for r in rows]
            if key == "errors":
                ax.pie(
                    values, labels=labels, autopct="%.0f%%", textprops={"fontsize": 7}
                )
            elif key == "trend":
                ax.bar(labels, values, color="#4491a5", label="调用次数")
                rate = ax.twinx()
                rate.plot(
                    labels,
                    [r["rate"] * 100 for r in rows],
                    "o-",
                    color="#c36c39",
                    label="任务通过率",
                )
                rate.set_ylim(0, 105)
                rate.set_ylabel("%", fontsize=7)
            else:
                ax.barh(
                    labels, values, color="#43877b" if key == "quota" else "#5380aa"
                )
            ax.tick_params(labelsize=7)
        self.draw_idle()
