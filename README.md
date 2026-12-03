# Energy Diagnostic Agent · 能耗异常诊断 Agent

> 给一份分区域用电数据表，Agent 会自己调用统计工具查异常、比对环比，
> 最后输出「结论 / 证据 / 建议」三段式报告。
> 重点不在调 API，而在于**把数据分析拆成模型可以安全调用的工具**。

## 架构

```
数据层    data/energy.csv（90 天 × 3 区域：date, zone, kwh）
             ↓  pandas 读入、校验列名
工具层    describe_stats / detect_outliers / compare_period   ← 纯函数、可单测
             ↓  每个函数配 JSON Schema
决策层    LLM + function calling 循环（最多 8 轮，异常回传给模型而不是崩溃）
             ↓
展示层    report.md（轨迹 + 结论）／ 命令行输出
```

## 快速开始

三条命令，**不需要 API key 也能看到完整链路**：

```bash
pip install -r requirements.txt

# 1) 离线验证整条链路（脚本化模型，不联网、不花钱）
python -m src.main --dry-run --out report.md

# 2) 真实模型运行（可选）
copy .env.example .env      # Windows；macOS/Linux 用 cp
#   填入 OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL
python -m src.main --out report.md
```

跑完打开 `report.md`，能看到「工具调用轨迹 + 结论 / 证据 / 建议」三段。

## 测试

```bash
python -m pytest -q      # 11 passed
```

覆盖：数据画像的字段与坏列、分区与全局两种基准下命中集合的差异、按 |z| 降序、
严格阈值下为空集、环比结构与超长窗口报错、趋势预测天数、空 CSV 不崩溃、
以及 **schema 与函数注册表一致**（漏注册是 function calling 的常见 bug）。

> 写测试时抓到一个真实缺陷：空 CSV 时 `describe_stats` 会在
> `df["date"].min().date()` 抛 `AttributeError`（空表没有日期，`min()` 返回 NaN）。
> 已加空数据守卫，返回可读错误而不是崩溃——工具函数是模型的输入源，
> 它崩了模型只会收到"调用失败"，却不知道原因。

## 它跑出来是什么样

真实一次运行的结论（`report.md`）：

> 最近一个月没有真正意义上的「用电异常升高」。三个区域环比全部下降：
> 宿舍A -8.3%、教学楼B -3.3%、机房C -7.2%。
>
> 唯一需要核查的是数据异常：宿舍 A 在 10-25、10-26 连续两天只有 1.2 kWh（z = -4.0），
> 更像计量故障或抄表失败。机房 C 均值 133.21 kWh，占三个区域总均值的 53%，
> 节能优先投到机房 C。

## 四个工具

| 工具 | 作用 | 关键参数 |
| --- | --- | --- |
| `describe_stats` | 数据画像：样本量、时间范围、均值/中位数/极值、分区域均值 | `column` |
| `detect_outliers` | z 分数抓异常，**默认在区域内部算 z** | `column`, `z=2.5`, `limit`, `per_zone` |
| `compare_period` | 最近 N 天 vs 前 N 天的环比 | `period_days=30`, `column` |
| `trend_forecast` | 最近 window 天均值 + 线性斜率，外推未来 days 天 | `column`, `days=7`, `window=7` |

> `per_zone=True` 的重要性：不同区域用电基准差 3 倍（宿舍 ~42 / 机房 ~150），
> 全局算 z 会把机房的高值误判成异常、也会把宿舍的低值掩盖掉。

## 示例数据

`make_demo_data.py` 用固定随机种子生成可复现数据，并**注入两段异常**：

- 机房 C 第 52–55 天 ×1.85（模拟空调故障连续漂移）
- 宿舍 A 第 66–67 天降到 1.2（模拟计量故障 / 空置）

```bash
python make_demo_data.py     # → data/energy.csv（270 行）
```

已知限制：连续 4 天的缓慢漂移在 `z=2.5` 的阈值法下**不一定被抓出来**（它介于日间噪声与
单点尖峰之间）。这正是下一步要换成滑动窗口 / EWMA 的原因，也是面试时最好的「我发现了
方法的边界」的素材。

## 对比实验：阈值与基准

`compare_experiment.py` 跑 z ∈ {2.0, 2.5, 3.0} × 分区/全局 六种组合，完整报告见
[对比实验.md](对比实验.md)：

```bash
python compare_experiment.py
```

| z 阈值 | 分区算 z | 全局算 z |
| --- | --- | --- |
| 2.0 | 6 条（宿舍A×3、教学楼B×2、机房C×1） | 11 条，全是机房C |
| 2.5 | 2 条，全是宿舍A | 2 条，全是机房C |
| 3.0 | 2 条，全是宿舍A | 0 条 |

三条结论：

1. 阈值越松命中越多，但很快饱和——宿舍 A 那两天 1.2 kWh（z ≈ -4.0）离群太远，
   怎么调阈值都在命中名单里，继续抬高阈值只是在屏蔽边缘样本。
2. 换基准会换掉结论：同样是 z=2.5，分区命中宿舍 A 的低值，全局命中机房 C 的**正常**波动。
   机房 C 的基准是宿舍 A 的三倍多，全局算 z 会把它的正常范围当成异常。
3. **两种设置都漏掉了机房 C 第 52–55 天的连续漂移**（×1.85，介于日常噪声与单点尖峰之间）
   ——单点阈值法对「缓慢变化」天生不敏感，这是要换滑动窗口 / EWMA 的原因。

## 目录

```
src/tools.py           工具函数 + TOOL_SCHEMAS（OpenAI function schema）
src/agent.py           SYSTEM_PROMPT + run_agent 循环
src/llm.py             client 构造 / DryRunClient / 模型名
src/report.py          轨迹落盘为 Markdown
src/main.py            argparse CLI
test_tools.py          11 个单元测试（pytest 自动发现，根目录即可）
compare_experiment.py  阈值 × 基准的对比实验
对比实验.md             实验报告
make_demo_data.py      生成可复现的示例数据
```

## 下一步

- [x] 第 4 个工具 `trend_forecast`（移动平均 + 线性斜率）
- [x] pytest：正常、缺列、空数据、极端值
- [x] 对比实验：z=2.5 vs 3.0、per_zone 开 vs 关
- [ ] 把单点 z 分数换成滑动窗口 / EWMA（针对连续漂移）
- [ ] 接入公开真实数据集（如公开楼宇能耗数据）

> 数据为模拟生成，不含任何真实单位信息。
