# 个人研究与团队协作

[English](research-workflows.md) · [项目说明](../README.zh-CN.md)

在项目根目录运行命令。项目、任务和结论各自保存文件。无需安装领域 Skill、配置模型或建立团队，
也能记录问题、反例、计算和待证步骤。网页只读取已保存的内容。文件的共享范围由团队使用的
私有仓库或操作系统控制。

## 从问题或材料开始

```bash
co-math new Cycles --language 中文 --question '连通图的边数不少于顶点数时，是否一定有 Hamilton 圈？' --outcome '证明或反例' --reconsider '找到满足题设且没有 Hamilton 圈的图'
```

也可单独使用 `--material` 简述已有论文、代码或计算结果。命令会返回项目目录。
进入该目录后运行 `co-math resume` 和 `co-math next --mine`。第一次讨论时界定问题、
现有材料、希望得到的结果，以及哪些证据会改变判断。可以请 Agent 给出正例、边界情形和
先修知识，也可以直接说明量词、符号及未证步骤。只想理解一个例子时，把笔记保存在
`workspace/project/notes/`，在 `PROJECT_STATUS.md` 记录下一步即可。

例如，三角形上接一条悬挂边的简单图有四个顶点、四条边。悬挂顶点度数为 1，不能位于圈上。
这说明“存在圈”和“存在 Hamilton 圈”有不同的结论。将两个问题分开记录，可以保留反例和原题。

## 目标与确认

```bash
co-math propose-goal G1 --expected-revision 0 --statement '检查给定条件能否保证 Hamilton 圈' --assumptions '有限简单连通无向图，n ≥ 3，m ≥ n' --criteria '给出证明或满足全部条件的反例' --require-claim C2 --json
```

新目标从预期修订号 0 开始。返回值包含草稿修订号和 SHA-256。请研究者阅读陈述、
前提和成功标准。只有在收到对这一版的明确确认后，才使用返回的数值和原决定记录确认。
下文的 shell 变量均代表在当前项目中读取的值，必须先按项目内容赋值。

```bash
co-math confirm-goal G1 --by solo --expected-revision "$GOAL_REVISION" --expected-sha256 "$GOAL_SHA" --confirmation "$USER_DECISION"
co-math check-gate --gate goal_approval --goal-id G1
co-math new-workstream --goal-id G1 --title '四顶点反例' --kind proof --json
```

个人项目默认由 `solo` 负责。团队用负责人的成员编号确认目标。修改前提或成功标准时，
再次运行 `propose-goal`，提供当前修订号和完整的新内容。旧决定保存在目标历史中，
新草稿列出受影响的任务并等待确认。`--require-claim` 可重复指定必需结论。
目标和任务默认均为必需，探索支线可在创建时指定 `--optional`。

## 记录结论和证据

将下列真实图的边集与论证保存在 `workspace/project/materials/paw.md`。

> 顶点集为 {0, 1, 2, 3}，边集为 {01, 12, 20, 23}。顶点 0、1、2 构成三角形，
> 顶点 3 经由 2 与其余顶点相连。因此图连通，m = n = 4。圈经过一个顶点需要两条
> 不同的关联边，顶点 3 只有一条关联边。故该图没有 Hamilton 圈。

将任务返回的编号记为 `TASK`。路径相对于 `workspace/`。每个任务保留
`notes.md`、`artifacts/`、`failures/` 和 `report.md`。

```bash
co-math record-claim C2 --workstream-id "$TASK" --expected-revision 0 --submission-id paw-proof-1 --statement '每张满足前提的图都有 Hamilton 圈' --assumptions '有限简单连通无向图，n ≥ 3，m ≥ n' --judgment refuted --type counterexample --evidence project/materials/paw.md --scope '四个顶点，四条边，度数为 1 的顶点不能位于圈上'
co-math show-claim C2
co-math impact C2
```

向论文写作交接时可在本机运行 `co-math evidence C2`。命令只输出指定结论的当前修订、依据、使用范围和复核状态，支持一次指定多个编号。可将输出通过管道交给 `paper-writing/scripts/evidence.py - --sources workspace`。文件、讨论和原始会话不会随之上传。共享范围仍按原记录执行，使用前需重新核对最新修订。

结论的判断为 `supported`、`refuted` 或 `open`。每条记录至少附一项带范围的来源。
结论正文、依赖和证据版本以 `project/claims/<编号>/<修订号>.json` 为准，
报告只需引用相应版本并说明论证。可用 `--depends-on C1@1` 指定已有的直接依赖，
重复该选项可列出多项。相互归纳的论证应作为同一条命题提交。程序拒绝循环和过期依赖。
使用 `show-claim C2 --revision 1` 可以查阅原始版本。

混合证据可写入工作区中的 YAML 文件，再使用 `--record project/notes/C2.yaml` 代替
逐字段参数。下面的记录只引用上面的证据文件。

```yaml
statement: 每张满足前提的图都有 Hamilton 圈
assumptions: 有限简单连通无向图，n ≥ 3，m ≥ n
quantifiers: 对所有满足前提的图
notation: n 为顶点数，m 为边数
judgment: refuted
authors: [solo]
dependencies: []
sharing: private
uses: [研究稿第二节]
evidence:
  - kind: counterexample
    path: project/materials/paw.md
    scope: 逐项核对连通性、边数和度数限制
```

| 证据类型 | 需要记录的内容 |
| --- | --- |
| `proof`、`counterexample`、`question` | 给出 `path` 和 `scope`，写清前提、推导或缺口 |
| `citation` | 在 `locator` 中写明论文版本、页码和定理编号，原文或引文笔记保存在项目中 |
| `computation` | 在 `verification` 中填写 `tested`、`unverified` 或 `failed`，范围中说明代码、输入、环境和样本边界 |
| `formal` | 用文字分别记录 `compilation`、`placeholders`、`axioms` 和 `correspondence`，附检查记录 |

计算范围只覆盖核查过的对象。仅有未验证或失败计算的结论应保留为未决。
使用 `contributors` 将成员编号映射到具体贡献，论文署名由团队另行确认。
不要把私有会话、模型账户或未同意分享的材料写入共享记录。

## 认领、分工和交接

在已有项目中运行 `co-math join` 查看目标、成员、共享说明、任务和证据。
该命令只读。登记时填写真实成员编号和显示名称。人的角色包括 `lead`、`coordinator`、
`member`、`reviewer` 和 `guest`。用 `--kind agent` 另行登记执行者或独立 Agent。

```bash
co-math add-member "$MEMBER" --name "$DISPLAY_NAME" --role member --scope '组内材料'
co-math next --mine "$MEMBER"
co-math claim-workstream "$TASK" --member "$MEMBER" --expected-revision "$TASK_REVISION"
co-math handoff "$TASK"
```

创建任务可指定 `--owner`、`--executor`、`--reviewer` 和 `--human-review`。
团队任务默认待认领。个人项目也可用 `--unassigned` 预留任务。
成员可以将自己的编号保存在本机环境变量 `CO_MATH_MEMBER`。
新建任务使用独立目录，任务列表由 `goal_id` 汇总。单机竞争认领时，后一份请求会显示
当前负责人和修订号。交接时先读取最新的任务修订号。

```bash
co-math handoff "$TASK" --member "$MEMBER" --to "$NEXT_MEMBER" --expected-revision "$TASK_REVISION" --result "$RESULT" --unresolved "$GAP" --next-action "$NEXT_STEP" --criteria "$ACCEPTANCE"
```

交接表保留原负责人、输入版本、已知结果、缺口和验收动作。后续成员用 `handoff "$TASK"`
查看原始材料。个人项目开始协作后，可由原负责人 `solo` 将任务交给已登记成员。
接收方如曾参与该版本的论证，请另行指定独立复核者。

## 复核与工作稿

报告中填写 `## Provenance`、`## Uncertainty`、`## Failed Explorations` 三个章节。
独立复核者先阅读目标、陈述、输入和原始证据，重做推导或复算。记录复核时使用队列中的
`fingerprint`。命题与报告各有独立的指纹，先审命题，再核查报告。

```bash
co-math review-queue --mine "$REVIEWER" --json
co-math review C2 --target claim --reviewer "$REVIEWER" --decision "$DECISION" --expected-sha256 "$CLAIM_FINGERPRINT" --comment "$REASON"
co-math review "$TASK" --target report --reviewer "$REVIEWER" --decision "$DECISION" --expected-sha256 "$REPORT_FINGERPRINT" --comment "$REPORT_REASON"
```

`approve` 表示独立认可，`request-changes` 要求修改，`self-check` 仅保存自查。
有相反证据时用 `dispute`，同时提供 `--evidence`、`--scope` 和具体复核问题。
出现相同陈述与假设下的相反判断时，系统保留两份来源并阻止该结果进入已确认材料。
独立复核者核查争议后，在认可记录中用 `--resolves 意见编号` 逐项回应。
个人自查、独立 Agent 和独立人员的记录分别显示。文件中的身份属于项目声明，身份和数学
正确性仍需参与者核查。

```bash
co-math check-gate --gate workstream_completion --workstream-id "$TASK"
co-math check-gate --gate final_render
co-math render-final --outline
co-math check-gate --gate project_completion
```

有一份通过复核且上游有效的报告即可用 `render-final` 生成部分稿。完整稿使用
`render-final --complete`，要求所有必需目标及任务均有通过复核的结论，必需结论不能
保持未决。输出为 `workspace/final/working_paper.md`，已有文件需明确指定 `--overwrite`
才会替换。`final/revisions/` 保留生成时的正文和来源。手工调整后的文件显示为草稿。
用 `impact C2` 可查下游结论、引用位置和受影响的稿件。

## 版本变更与 Git 协作

`--input` 和证据文件均按内容计算 SHA-256。改变输入后，先核查差异，
再用 `refresh-workstream "$TASK" --member "$MEMBER" --expected-revision "$TASK_REVISION" --reason "$REASON"`
记录新版本。需要变更输入列表时，请逐个提供 `--input`。对受影响的命题提交新修订，
重新进行独立复核。新问题变体使用新编号。相同的 `--submission-id` 和内容可安全重复提交。
多人协作时，给 `record-claim` 同时提供 `--expected-task-revision` 和
`--expected-goal-revision`，注明写作时读取的任务版本和目标版本。
预期修订过期时，命令返回状态码 2，在 `project/candidates/` 保存候选和差异。

同一工作目录中的命令使用文件锁。不同电脑上的成员各自在私有 Git 分支中工作。
合并前由协调人基于最新共同版本检查认领和修订冲突，保留双方证据，再运行
`co-math doctor --check` 及相应的复核检查。文件锁只作用于当前工作目录。共享前核对
材料范围，外部发送和发布需单独授权。

旧项目可直接打开。`co-math doctor --diff` 只读比较已安装的项目指引和工具版本。
如决定使用新版，用 `co-math upgrade --expected-sha256 "$INSTALLED_SHA"` 指定
`installed_sha256`，旧指引保存在 `.co-math/backups/`，项目自定义说明与研究文件保留。
已有旧格式目标继续可读。缺少版本的任务使用 `refresh-workstream` 指定负责人、
已知作者（重复 `--author`）和原输入，首次预期修订为 0。旧评审保留供查阅，
版本无法核对时需要新的独立复核。
