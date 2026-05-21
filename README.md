# 京东耳机评论 VOC 分析与产品迭代决策系统

本项目面向小米 Redmi Buds 5 京东评论数据，构建一条从评论清洗、LLM 语义诊断、负面问题标准化、正面卖点提炼到产品迭代优先级排序的分析流水线。

系统定位不是传统 TF-IDF/LDA/K-means 文本挖掘项目，而是 **LLM 驱动的电商评论 VOC 分析系统**。传统词袋算法在短评论场景中语义稀疏、可解释性弱；本项目直接使用 LLM 输出业务化标签、负面强度和原因摘要，再通过规则与人工覆盖表进行标准化归并。

## 项目目标

- 清洗京东评论语料，形成可分析的标准评论表。
- 判断评论情感极性，并保留情感原因。
- 对负面评论进行 1-5 分负面强度量化。
- 将负面评论映射到产品体验一级/二级问题标签。
- 将原始负面原因归并到标准原因，形成 `dim_reason_mapping` 维表。
- 构建负面问题优先级：频次 × 强度 × top_reasons。
- 构建正面卖点洞察：卖点标签 × 高频短语 × Aha Moment。
- 综合正负面信号，输出产品迭代优先级排行榜。

## 当前数据流

```text
reviews_cleaned.csv
  -> sentiment_reviews.py
  -> reviews_sentiment.csv
  -> negative_diagnosis_reviews.py
  -> reviews_negative_diagnosis.csv
  -> reason_mapping_seed.py
  -> reason_mapping_seed.csv
  -> build_dim_mapping.py
  -> dim_reason_mapping
  -> build_reason_views.py
  -> v_negative_reason_drilldown
  -> v_negative_problem_priority / v_negative_problem_monthly

reviews_sentiment.csv
  -> build_positive_insights.py
  -> reviews_positive_insights.csv
  -> build_positive_views.py
  -> reviews_positive_insights
  -> v_positive_selling_point_summary / v_positive_phrase_monthly / v_positive_aha_moment

v_negative_problem_priority
  + v_positive_selling_point_summary
  + dim_iteration_topic_mapping
  -> build_iteration_priority.py
  -> v_product_iteration_priority
  -> product_iteration_priority.csv
```

一键刷新当前确定性核心链路：

```powershell
py -3 run_full_pipeline.py
```

该命令默认不调用 LLM，只基于已有的 `reviews_sentiment.csv`、`reviews_negative_diagnosis.csv` 和人工覆盖表重建 CSV、MySQL 表和视图。

## 环境配置

项目根目录下使用 `.env` 管理本地配置。真实系统环境变量优先级高于 `.env`。

OpenAI-compatible LLM 配置，仅在运行 `sentiment_reviews.py`、`negative_intensity_reviews.py`、`ux_label_reviews.py`、`negative_diagnosis_reviews.py`、`fill_reason_mapping_seed.py` 等 LLM 脚本时需要：

```env
OPENAI_API_KEY=your_openai_compatible_api_key_here
OPENAI_MODEL=your_model_name_here
OPENAI_BASE_URL=https://your-openai-compatible-base-url/v1
OPENAI_BATCH_SIZE=10
OPENAI_SLEEP_SECONDS=1.5
OPENAI_MAX_RETRIES=3
OPENAI_TIMEOUT_SECONDS=60
OPENAI_LIMIT=0
```

MySQL 配置，由 `build_dim_mapping.py` 统一读取，其他数据库脚本复用该配置：

```env
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password_here
DB_NAME=bishe_reviews
DB_CHARSET=utf8mb4
```

不要把真实 API Key 或数据库密码写入 README、论文正文或聊天记录。

## 运行顺序

### 推荐：复现核心结果

如果已有 `outputs/reviews_sentiment.csv` 和 `outputs/reviews_negative_diagnosis.csv`，直接运行：

```powershell
Set-Location D:\bishe\jd_review_cleaning_project
py -3 run_full_pipeline.py
```

该命令会依次执行：

1. 校验输入文件。
2. 生成 `outputs/reason_mapping_seed.csv`。
3. 重建 MySQL 表 `dim_reason_mapping`。
4. 重建负面分析视图。
5. 生成正面卖点洞察 CSV。
6. 重建正面分析表和视图。
7. 生成产品迭代优先级视图和 CSV。
8. 生成论文/答辩图表和前端 JSON 数据。

运行摘要输出到：

- `outputs/full_pipeline_summary.json`
- `outputs/charts/charts_manifest.json`

### 从清洗和 LLM 分析开始

如需从更早阶段重新处理：

```powershell
py -3 clean_reviews.py
py -3 sentiment_reviews.py
py -3 negative_diagnosis_reviews.py
py -3 run_full_pipeline.py
```

注意：`sentiment_reviews.py` 和 `negative_diagnosis_reviews.py` 会调用 LLM，需要 `.env` 中的 OpenAI-compatible 配置可用。

## 脚本说明

| 脚本 | 作用 | 主要输入 | 主要输出 |
| --- | --- | --- | --- |
| `clean_reviews.py` | 评论清洗，剔除无效文本和保留人工复核样本 | 原始评论 CSV | `reviews_cleaned.csv`, `cleaning_summary.json` |
| `sentiment_reviews.py` | LLM 情感极性判断 | `reviews_cleaned.csv` | `reviews_sentiment.csv`, `sentiment_summary.json` |
| `negative_intensity_reviews.py` | LLM 负面强度评分 | `reviews_sentiment.csv` | `reviews_negative_intensity.csv` |
| `ux_label_reviews.py` | LLM UX 问题标签映射 | `reviews_negative_intensity.csv` | `reviews_ux_labels.csv` |
| `negative_diagnosis_reviews.py` | 一次性完成负面强度和 UX 诊断 | `reviews_sentiment.csv` | `reviews_negative_diagnosis.csv` |
| `reason_mapping_seed.py` | 规则 + 人工覆盖表生成标准原因种子表 | `reviews_negative_diagnosis.csv`, `reason_mapping_manual_overrides.csv` | `reason_mapping_seed.csv` |
| `fill_reason_mapping_seed.py` | 备用 LLM 补全方案，仅补 seed 空白标准原因 | `reason_mapping_seed.csv` | `reason_mapping_seed_final.csv` |
| `build_dim_mapping.py` | 导出并入库标准原因维表 | `reason_mapping_seed.csv` | `dim_reason_mapping.csv`, MySQL `dim_reason_mapping` |
| `build_reason_views.py` | 重建负面原因和优先级视图 | MySQL 表 | `v_negative_*` 视图 |
| `build_positive_insights.py` | 规则化正面卖点、短语、Aha Moment | `reviews_sentiment.csv` | `reviews_positive_insights.csv`, `positive_*` CSV |
| `build_positive_views.py` | 入库正面明细并重建正面视图 | `reviews_positive_insights.csv` | MySQL `reviews_positive_insights`, `v_positive_*` 视图 |
| `build_iteration_priority.py` | 综合正负面信号输出迭代优先级 | 负面/正面视图 | `product_iteration_priority.csv`, `v_product_iteration_priority` |
| `run_full_pipeline.py` | 当前系统主入口，一键刷新确定性核心链路 | 已有 LLM 分析结果 | `full_pipeline_summary.json` |
| `quality_sample_review.py` | 生成质量抽样复核表，并在人工填写后计算准确率 | `reviews_sentiment.csv`, `reviews_negative_diagnosis.csv`, `dim_reason_mapping.csv` | `quality_review_sample.csv`, `quality_review_evaluation.csv`, `quality_review_evaluation_summary.json` |
| `generate_charts.py` | 生成论文/答辩用静态图表和前端可用 JSON | `problem_priority_ranking.csv`, `problem_priority_monthly.csv`, `product_iteration_priority.csv`, `positive_selling_point_summary.csv`, `positive_phrase_monthly.csv`, `reviews_positive_insights.csv` | `outputs/charts/*.png`, `outputs/charts/*.json`, `charts_manifest.json` |

## `fill_reason_mapping_seed.py` 的定位

当前主流程已经使用 `reason_mapping_seed.py` 的确定性规则和 `reason_mapping_manual_overrides.csv` 人工覆盖表补齐标准原因。

因此：

- `fill_reason_mapping_seed.py` 不再是默认主流程。
- 它是备用方案，只在 seed 中仍有空白 `standardized_reason` 且希望用 LLM 在候选标准原因中受控单选时使用。
- 复现实验优先运行 `run_full_pipeline.py`，不要默认运行 `fill_reason_mapping_seed.py`，避免 API 鉴权失败、费用和不可复现问题。

## 主要输出文件

### 清洗与情感

- `outputs/reviews_cleaned.csv`：清洗后的评论数据。
- `outputs/reviews_removed.csv`：被剔除的数据。
- `outputs/reviews_manual_review.csv`：需要人工复核的数据。
- `outputs/reviews_sentiment.csv`：情感分析结果，当前 724 行。
- `outputs/reviews_negative_diagnosis.csv`：负面强度和 UX 标签诊断结果，当前 239 行。

### 标准原因映射

- `outputs/reason_mapping_seed.csv`：标准原因映射种子表，当前 239 行。
- `outputs/dim_reason_mapping.csv`：可入库的原因维表。
- `outputs/reason_mapping_seed_summary.json`：seed 生成摘要。
- `outputs/dim_reason_mapping_summary.json`：维表生成摘要。

### 负面线

- `outputs/reason_views_summary.json`：负面视图摘要。
- MySQL `v_negative_reason_drilldown`：负面明细与标准原因关联结果。
- MySQL `v_negative_problem_priority`：负面问题优先级。
- MySQL `v_negative_problem_monthly`：负面问题月度趋势。

### 正面线

- `outputs/reviews_positive_insights.csv`：正面卖点裂变明细，当前 1682 行。
- `outputs/positive_selling_point_summary.csv`：正面卖点频次汇总。
- `outputs/positive_phrase_monthly.csv`：月度高频正向短语。
- `outputs/positive_insights_summary.json`：正面线摘要。

### 产品迭代决策

- `outputs/product_iteration_priority.csv`：最终产品迭代优先级表，当前 14 行。
- `outputs/iteration_priority_summary.json`：综合决策摘要。
- `outputs/full_pipeline_summary.json`：一键流水线运行摘要。

### 图表与展示素材

运行：

```powershell
py -3 generate_charts.py
```

默认输出到 `outputs/charts/`：

- `frequency_intensity_matrix.png`：核心负面问题二维矩阵，横轴为问题爆发频次，纵轴为平均负面情感强度。
- `frequency_intensity_matrix_data.json`：前端散点图可直接读取的数据，点位包含 `top_reasons` 和代表评论。
- `priority_level_distribution.png`：P0/P1/P2/P3 问题分层数量。
- `negative_problem_pareto.png`：负面问题 Pareto 图，展示核心痛点累计贡献。
- `top_reasons_breakdown.png`：P0 痛点标准原因拆解静态图，默认展示连接与稳定性、降噪与通透等高优痛点。
- `iteration_priority_bubble.png`：产品迭代优先级气泡图，横轴为负面影响分，纵轴为正面卖点价值分，气泡大小为综合迭代分。
- `positive_negative_signal_comparison.png`：正负信号对照图，用于解释卖点承诺与负面痛点之间的矛盾。
- `monthly_p0_p1_trend.png`：P0/P1 高优问题月度爆发趋势。
- `positive_selling_point_wordcloud.png`：正面卖点词云。
- `negative_problem_monthly_trend.png`：负面问题月度爆发趋势。
- `positive_selling_point_monthly_trend.png`：正面卖点月度热度趋势。
- `aha_moment_cards.png`：正面 Aha Moment 展示卡片。
- `top_reasons_breakdown_data.json`、`iteration_priority_bubble_data.json`、`positive_negative_signal_comparison_data.json`、`aha_moment_cards_data.json`：后续前端可复用的数据文件，其中 `top_reasons_breakdown_data.json` 为全量痛点标准原因拆解。
- `positive_selling_point_wordcloud_data.json`：正面卖点词云数据。
- `negative_problem_monthly_trend_data.json`、`positive_selling_point_monthly_trend_data.json`、`monthly_p0_p1_trend_data.json`：月度趋势数据。
- `iteration_priority_data.json`、`iteration_priority_bubble_data.json`：产品迭代优先级数据。
- `charts_manifest.json`：本次图表生成摘要。

二维矩阵的阈值来自 `problem_priority_ranking.csv` 中的 `frequency_threshold` 和 `intensity_threshold`。当前口径是：P0=高频高强度，P1=低频高强度，P2=高频低强度，P3=低频低强度。静态 PNG 只用于论文/答辩截图；后续前端点击痛点展开 `top_reasons` 时，应读取 `frequency_intensity_matrix_data.json`。

### 质量抽样评估

- `outputs/quality_review_sample.csv`：待人工复核样本表，默认 25 条正面 + 25 条负面。
- `outputs/quality_review_evaluation.csv`：人工复核后的逐行匹配结果。
- `outputs/quality_review_evaluation_summary.json`：情感、强度、UX 标签、标准原因的准确率统计。

生成抽样复核表：

```powershell
py -3 quality_sample_review.py
```

默认输出 `outputs/quality_review_sample.csv`。人工填写以下列后再评估：

- `manual_sentiment_label`
- `manual_negative_intensity_score`
- `manual_ux_primary_label`
- `manual_ux_secondary_label`
- `manual_standardized_reason`
- `manual_review_note`

计算准确率：

```powershell
py -3 quality_sample_review.py --mode evaluate
```

## MySQL 表和视图

### 表

- `dim_reason_mapping`：原始负面原因到标准原因的维表。
- `reviews_positive_insights`：正面卖点裂变明细表。
- `dim_iteration_topic_mapping`：负面问题二级标签到正面卖点标签的桥接表。

### 负面视图

- `v_negative_reason_drilldown`
  - 粒度：负面评论明细。
  - 作用：把 `reviews_negative_diagnosis` 与 `dim_reason_mapping` 关联，得到标准原因。

- `v_negative_problem_priority`
  - 粒度：负面二级问题标签。
  - 作用：输出问题频次、平均负面强度、高强度占比、`top_reasons` 和优先级层级。

- `v_negative_problem_monthly`
  - 粒度：月份 × 负面二级问题标签。
  - 作用：观察问题随时间变化。

### 正面视图

- `v_positive_selling_point_summary`
  - 粒度：正面卖点标签。
  - 作用：输出卖点提及次数、主卖点次数、Aha Moment 数量、Top phrases。

- `v_positive_phrase_monthly`
  - 粒度：月份 × 卖点 × 短语。
  - 作用：观察正向卖点短语的时间分布。

- `v_positive_aha_moment`
  - 粒度：Aha Moment 明细。
  - 作用：提取强情绪正向表达，可用于营销话术和详情页卖点。

### 综合视图

- `v_product_iteration_priority`
  - 粒度：负面二级问题标签。
  - 作用：综合负面影响和正面卖点价值，输出产品迭代优先级。
  - 核心字段：
    - `negative_impact_score = problem_frequency × avg_negative_intensity`
    - `positive_signal_score = positive_total_mentions + primary_mentions × 2 + aha_moment_count × 5`
    - `iteration_priority_level = I0/I1/I2/I3`
    - `iteration_action_type`：建议动作。

## 当前优先级结论

`outputs/product_iteration_priority.csv` 当前 Top 3：

1. `连接与稳定性`：I0，优先修复基础体验。
2. `降噪与通透`：I0，优先修复核心卖点。
3. `材质与品控`：I1，优先修复核心卖点。

## 测试

运行全部测试：

```powershell
py -3 -m unittest discover -s tests
```

当前测试覆盖：

- 评论清洗。
- 情感分析接口解析。
- 标准原因规则和人工覆盖表。
- 标准原因维表构建。
- 负面视图 SQL。
- 正面卖点洞察。
- 正面视图 SQL。
- 产品迭代优先级视图。
- 一键流水线。
- 质量抽样复核和准确率计算。
- 图表生成、二维矩阵数据、词云和月度趋势聚合。

## 已舍弃的传统算法

本项目当前不做 TF-IDF、LDA、K-means、jieba 分词、SVM/随机森林/逻辑回归情感分类。

原因：

- LLM 已经输出业务可解释的情感、强度、问题标签和原因摘要。
- 传统短文本主题模型容易产生语义稀疏、标签难解释的问题。
- 当前系统重点是 VOC 语义诊断、标准化归因和产品迭代决策，而不是传统算法对比实验。

如论文需要说明，可在“模型选择”章节说明：本项目采用 LLM 进行语义级维度映射与情感判定，以提升短文本电商评论场景下的可解释性和业务落地性。
