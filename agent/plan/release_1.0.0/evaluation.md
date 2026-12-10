# Runner、测试集评估和可重放报告

## Argo 与产品的职责

Runner 是产品里的可复用评估方案。RunnerVersion 保存输入输出契约、可用模板版本、资源预设和不可变 Argo 入口。维护者以原生 WorkflowTemplate 定义自定义 DAG、steps、并行、重试、依赖、镜像、资源和产物。用户选 Runner 并填业务输入；UI 从参数 schema 生成表单。首版支持命名空间级 WorkflowTemplate，使用专用执行身份。复用其他模板时用 Argo 原生 templateRef，整条运行用 workflowTemplateRef 引用已发布版本。[Argo WorkflowTemplate 文档](https://github.com/argoproj/argo-workflows/blob/main/docs/workflow-templates.md) · [Argo 字段定义](https://argoproj.github.io/argo-workflows/fields/)

## 发布契约

RunnerVersion 至少记录 runner_id、version、input_schema、output_schema、template_id/version 兼容范围、namespace、workflow_template_name、spec_digest、依赖模板摘要、镜像 digest、资源预设、维护者。发布时 lint，解析传递引用，固定模板名称和镜像 digest，验证允许的服务身份、存储前缀、配额、secret 引用和输出契约，在开发命名空间试跑合成输入。为每个发布版本创建唯一资源名，仅发布身份可写，引用变更或摘要漂移时中止启动。存档解析后的规范以便审计。API 只接受声明的业务参数；模板发布者才能改变镜像、权限、资源边界。普通发起者不能借参数覆盖 Pod 配置。

## 一个 ASR 示例

Runner “ASR benchmark v1” 由维护者一次定义三个原生 Argo 节点：prepare 读取测试集清单，predict 调用选定模型，score 对照参考转写输出 WER 和逐条结果。GPU 镜像和资源由 predict 的模板声明。用户只选择测试集版本、模型版本、Runner 版本和如 language=en 的业务参数。模型注册表允许受控 endpoint revision 或镜像摘要；动态 endpoint 要提供可验证版本或标明重现局限，禁止默默绑定 latest。

~~~json
{
  "dataset_version_id": "speech-test-v4",
  "model_version_id": "recognizer-small-v2",
  "runner_version_id": "asr-benchmark-v1",
  "inputs": {"language": "en"}
}
~~~

平台把输入与版本清单冻结到 run 专用对象路径。维护者的模板预先声明 run_manifest_uri 和 output_prefix。下例是控制面生成的提交结构，用户界面无需 YAML 编辑器。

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

## 运行与历史

1. API 校验权限、已发布 test 版本、模板兼容性和参数类型。事务写 EvaluationRun、不可变请求快照及 outbox；返回 run_id。至少记录 dataset 和清单摘要、model ID/版本和摘要、Runner 版本及摘要、参数、用户与时间。训练版本发起评估时返回可本地化的业务错误。
2. worker 用 attempt_id 生成确定性 Workflow 名。请求响应丢失时先查同名对象、校验 run 标签与 UID，再决定重试。watch 监听以及定时 list/get 对账共用幂等状态更新，容忍断连、重复、乱序和 Workflow 清理；提前清理且无证据则明确标为运行记录缺失。
3. submitted → queued → running → collecting → succeeded。分别允许 failed 与 cancelled 分支，取消经 cancelling 状态向 Argo 请求终止，以实际最终观测处理完成/取消竞争。保留 Argo 原始 phase、节点级诊断及工作流 UID。Argo 节点重试留在本 attempt，用户重跑新建 attempt，保留原结果，参数/模型改变应创建新 run。
4. 只有 Workflow 成功且 outputs manifest 通过契约检查才计为成功。manifest 声明 metrics.json、predictions.jsonl、schema 版本、行数和摘要；按测试清单检查 sample key 是否丢失、重复或越界。v1 默认全覆盖，空值预测也要显式记录。产物残缺进入 failed 并保留诊断。按 run/attempt 独立前缀写，避免重跑覆盖。
5. 指标记录 metric_key、数值、单位、方向、有效样本数和计算器版本。报告可下钻到 sample revision、reference 与 prediction。默认只直接比较相同测试清单、指标合同和预处理方案；差异显式显示。报告保存结构化数据，界面按当前语言渲染。
