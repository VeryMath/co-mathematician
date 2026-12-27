# 在 Coding Agent 中使用 Skill

Skill 可以理解为给 coding agent 的使用说明。Co-Math 自带一份，用来帮助 agent 创建、继续和整理研究项目；其他数学领域的 Skill 可以按需添加。

首次使用不必先学这些配置。推荐按 [README 的安装提示](../README.zh-CN.md#quick-start)，让 coding agent 完成安装和项目创建。

## 开始或继续项目

安装后，在 coding agent 中说：

```text
请用 Co-Math 为“我的研究题目”新建一个独立项目，文档使用中文。
告诉我项目文件夹的位置，先不要开始研究。
```

用 coding agent 打开返回的**研究项目文件夹**，然后说“继续这个 Co-Math 项目”。项目中已包含 `AGENTS.md` 和 `.agents/skills/co-mathematician/SKILL.md`，通常不需要再单独安装 Co-Math Skill。

支持 Agent Skills 的工具可直接发现项目说明；其他能够读取文件和执行命令的 agent，也可以按 `AGENTS.md` 使用。网页只展示保存的文件，无需选择模型或填写 API Key。

<details>
<summary>对应的命令</summary>

下面这些步骤可以交给 agent 执行。创建项目：

```bash
co-math new "Muon Convergence"
```

在返回的项目目录中继续：

```bash
co-math resume --project .
```

</details>

## 添加领域方法

推荐在已有项目目录中登记完整的 VeryMath 来源。以下命令假设两个源仓库与项目在同一个父目录中。

```bash
co-math skill-source add --repo ../AI4Math-Paper-Reading --repo ../AI4Math-Computational-Mathematics
co-math skill-source list
co-math refresh-skills
co-math suggest-skills --query "我想检查连续函数的极限是否连续"
co-math skill-source locate --skill research-primer
```

每项建议给出匹配内容、所需材料、核对方式和限制。默认显示至多三项。使用 `--json` 查看完整目录字段。准确 ID 和双语名称优先。目录匹配不足时可直接由人完成任务，把证据放入工作区。方法目录没有完成证明或签署评审的权限。

`skill-source` 将来源保存在本机配置目录，区分不同项目。换机后重新登记。删除一项登记可执行 `co-math skill-source remove --repository VeryMath/AI4Math-Paper-Reading`，源文件保持原状。登记只读取清单和 Git 状态。共享目录中的 `path` 表示仓库与相对位置，`locate` 才会显示本机文件路径。提交资料前请检查本地私有方法的名称和描述是否允许分享。

项目根目录的 `verymath.lock.json` 由 [VeryMath 版本工具](https://github.com/VeryMath/AI4Math-MathTool) 维护。同名方法首先读取项目固定副本，再考虑已登记的来源和复制安装。需要继续已固定的任务时，在上述检索、定位和下方交接命令中加入同一项 `--task 任务编号`。目录位于 `VERYMATH_CACHE` 或用户目录的 `.cache/verymath`。副本缺失、工作树有改动或版本记录不一致时，先用版本工具的 `restore` 恢复。离线核对本地内容无法确定上游最新状态。

来源标记分别为 `locked`（核对过项目固定副本）、`checkout`（本地 Git 工作区无改动）、`modified`（有本地改动）、`bundled`（与工具自带指引相同）、`recorded`（与项目保存的旧指引摘要一致）和 `unverified`（缺少版本依据）。这些标记不评价数学结果。复制安装与直接链接可以阅读。一级链接须指向完整仓库清单中同名的公开包。内部模块由公开入口按需读取。

在研究项目根目录把需要的完整 Skill 包放进 `.agents/skills/`，包括其引用的参考资料和工具说明。支持以下目录形式：

```text
.agents/skills/<skill>/SKILL.md
.agents/skills/<category>/<skill>/SKILL.md
```

例如，复制本机 VeryMath Skill 库并刷新项目中的方法列表：

```bash
mkdir -p .agents/skills
rsync -a /path/to/AI4Math-Skill-Library/skills/ .agents/skills/
co-math refresh-skills --workspace workspace
co-math suggest-skills --workspace workspace --query "Stiefel manifold optimization"
```

将示例路径换成实际的本机库目录，也可以只复制本次需要的完整 Skill 包。`refresh-skills` 更新 `workspace/project/skill_registry.json` 和 `workspace/project/SKILL_REGISTRY.md`；`suggest-skills` 默认先刷新，再推荐相关方法。请让 agent 阅读选中的 `SKILL.md`，并按实际工具环境处理依赖和执行步骤。

## 让领域 Skill 指导任务

用户选定方法后，先阅读入口与运行条件。以下案例在项目目录运行有理数检查，将结果和程序分别登记。命令中的程序位置相对于方法目录，产物位置相对于工作区。

```bash
entry=$(co-math skill-source locate --skill research-primer)
mkdir -p workspace/project/notes
python3 "$(dirname "$entry")/scripts/powers.py" --n 4 --a 1/2 --epsilon 1/8 > workspace/project/notes/powers.json
co-math skill-handoff --skill research-primer --mode quick_skill \
  --program scripts/powers.py --output project/notes/powers.json \
  --reason "核对区间和误差界，保留逐点与一致收敛的区别"
```

交接命令再次核对来源，写入 `workspace/project/skill_handoffs.jsonl` 和可阅读的 `SKILL_HANDOFFS.md`。记录含入口、程序与产物摘要、可核对的版本和任务编号。指定 `--workstream` 时同时记录任务修订。重名来源需按目录的 `path` 明确指定 `--skill-path`。长期工作另按项目流程提交证据和独立评审。

## 在网页中阅读结果

把进展写入 `workspace/project/PROJECT_STATUS.md`，笔记保存到 `workspace/project/notes/`，材料放到 `workspace/project/materials/`。研究分支文件继续放在 `workspace/workstreams/`，最终研究稿为 `workspace/final/working_paper.md`。网页可浏览项目级 Skill 说明以及这些研究文件，并在文件保存后刷新；也可手动刷新。

coding agent 的私有会话不会自动进入网页。需要保留的讨论应由 agent 保存为项目笔记或进展说明。旧版网页保存的 `.co-math/web/conversation.json` 仍可只读查看，但不能在网页发起新对话或执行 Skill。

2026-10-19 起，网页中的 Skill 选择、模型上下文预算和模型请求接口不再是使用入口。此前的网页 Skill 演示属于历史功能，不代表当前页面能够执行 Lean、求解器或独立审稿。现在这些工作由 coding agent 使用其实际可用的工具完成，结果与未解决问题保存到项目文件。
