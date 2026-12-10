# 用一个 Runner 反复评估模型

**Runner 是维护者发布的可复用评估方案。** 工程师每次选择测试集版本、模型版本和 Runner 版本，填写业务参数即可。镜像、GPU 和步骤依赖由维护者写一次。

## 先看一个 ASR 评估

“ASR benchmark v1” 有三个 Argo 节点。`prepare` 读取测试清单，`predict` 调用所选模型，`score` 对照参考转写计算词错误率（WER）并输出逐条结果。GPU 镜像与资源由 `predict` 模板声明。

~~~json
{
  "dataset_version_id": "speech-test-v4",
  "model_version_id": "recognizer-small-v2",
  "runner_version_id": "asr-benchmark-v1",
  "inputs": {"language": "en"}
}
~~~

模型可以是受控服务的确定版本，也可以用镜像摘要标识。动态 endpoint 要提供可验证的版本，或明确标出重现局限；禁止默认绑定 `latest`。

## 维护者怎样发布方案？

首版使用命名空间级 `WorkflowTemplate` 和专用执行身份。维护者可用 Argo 原生 DAG、steps、并行、重试、依赖和产物。复用子模板用 `templateRef`，提交整次运行用 `workflowTemplateRef`。[WorkflowTemplate 文档](https://github.com/argoproj/argo-workflows/blob/main/docs/workflow-templates.md) · [字段定义](https://argoproj.github.io/argo-workflows/fields/)

每份 RunnerVersion 至少要能回答以下问题：

| 要查什么 | 保存的内容 |
| --- | --- |
| 谁发布了哪一版？ | `runner_id`、`version`、维护者 |
| 接受什么数据，产出什么？ | `input_schema`、`output_schema`、模板 ID 和版本兼容范围 |
| 实际运行什么？ | `namespace`、`workflow_template_name`、`spec_digest`、依赖模板摘要、镜像 digest、资源预设 |

发布时先 lint，解析传递引用，固定模板名与镜像摘要。随后核对服务身份、存储前缀、配额、secret 引用和输出契约，在开发命名空间用合成输入试跑。

每个发布版本使用唯一资源名，只有发布身份可写。存档解析后的规范用于审计。若引用或摘要漂移，停止启动。用户表单按参数 schema 生成，API 只接受已声明的业务输入。只有模板发布者能修改镜像、权限和资源边界，普通参数不能覆盖 Pod 配置。

## 平台实际提交什么？

平台冻结本次运行的输入与版本清单，写入专属对象路径。模板事先声明 `run_manifest_uri` 和 `output_prefix`，平台据此生成提交结构：

~~~yaml
apiVersion: argoproj.io/v1alpha1
kind: Workflow
metadata:
  name: eval-01h-example-a1
  namespace: evaluation
spec:
  workflowTemplateRef:
    name: asr-benchmark-v1-f8c21
  arguments:
    parameters:
      - name: run_manifest_uri
        value: s3://example/evaluations/01h-example/input.json
      - name: output_prefix
        value: s3://example/evaluations/01h-example/attempt-1/
~~~

## 运行、重试和取消

平台使用 Taskiq 提交工作流和收集结果。RabbitMQ 中的提交消息可能重复，模型推理和评分始终由同一 attempt 对应的 Argo 工作流执行。[后台作业与对账](../../decisions/0001-background-jobs.md)

1. **接收请求。** API 检查权限、已发布的 test 版本、模板兼容性和参数类型。选择训练版本时返回可本地化的错误。一次事务写入 EvaluationRun、不可变请求快照与 outbox，再返回 `run_id`。快照记录数据集与清单摘要、模型 ID/版本与摘要、Runner 版本与摘要，以及参数、用户和时间。
2. **提交与对账。** Worker 根据 `attempt_id` 生成确定的 Workflow 名称。响应丢失时先查询同名对象，校验 run 标签和 UID，再决定是否重试。watch 与定期 list/get 共用幂等更新，须容忍断连、重复、乱序和 Workflow 清理。对象提前清理且没有证据时，标明运行记录缺失。
3. **观察状态。** 正常路径为 `submitted → queued → running → collecting → succeeded`，另有 `failed` 和 `cancelled`。取消时先进入 `cancelling`，请求 Argo 终止；完成与取消竞争时以实际最终观测为准。保留 Argo 原始 phase、Workflow UID 与节点诊断。
4. **区分两类重试。** Argo 重试节点仍归原 attempt。用户重跑会新建 attempt、保留旧结果；改变参数或模型则新建 run。

## 何时可以把报告标为成功？

Workflow 必须成功，输出清单（outputs manifest）也必须通过校验。清单记录 `metrics.json`、`predictions.jsonl`、schema 版本、行数和摘要。对照测试清单逐条检查 sample key 是否缺失、重复或越界。v1 默认全覆盖，空预测也要显式记录。产物不全时进入 `failed`，保留诊断。每次 run/attempt 使用独立存储前缀。

每项指标记录 `metric_key`、数值、单位、方向、有效样本数与计算器版本。查看报告时可以追到样本修订、参考答案和预测。默认只直接比较测试清单、指标契约和预处理方案均相同的运行；有差异时明确展示。报告保存结构化数据，文案按当前语言渲染。
