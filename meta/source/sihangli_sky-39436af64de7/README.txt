双臂 Meta 本地归档说明

来源：https://github.com/Wzz-D/RoboL2L/tree/sihangli_sky
锁定提交：39436af64de7c0c1b6bc1ff86c18d85fecd51e02
范围：该提交 archives/ 下全部已发布双臂 Meta；已检查所有 ZIP 成员。

共 2 个 run、2 个来源任务、2 个已发布版本；每个 run 都只有 v01，parent_version=null，彼此独立。
1. formal48-07 / batch-02 / v01：双臂堆叠，左臂先行。按物体几何决定堆叠高度，一手放底座、另一手放上层，最后松手。
   来源任务：x5-ef799205d2037be1c90bff300089d5f6b86daf6137d7e82b105e327325f04358
   战略重点：识别前后依赖，检查准确目标的可行性，修复最早失败环节，验证松手后的稳定堆叠。
   战术：准确请求的可行性对照；区分接触与稳定持物。
2. formal48-11 / batch-04 / v01：双臂空中交接，右臂先行。物体从桌面起始，交接时双手共同接触，接收手在桌面上方至少 30 mm 稳定持物。
   来源任务：x5-f02338a11df7c5a1b5db727ddf211b87c9cbea57fe7d507672f115f79cd116b3
   战略重点：区分任务要求与可选方案，形成可执行计划，在关键转换中验证持物，必要时调整交接区域并验证完整任务。
   战术：相同状态下的接口对照；区分跟踪丢失与抓取丢失。

本地目录（archives/ 内均为远端原始字节）：
archives/
  dual-arm-meta.zip
  dual-arm-meta/
    MANIFEST.json
    SHA256SUMS
    formal48-07/v01/{append-coach.md,coach-response.json,revision.json}
    formal48-11/v01/{append-coach.md,coach-response.json,revision.json}
inventory.json：本次来源、任务清单、字段清单、逐文件哈希、验证结果与全部 archives 目录/ZIP成员清单。
README.txt：本说明。

文件及内容结构：
- MANIFEST.json：note、runs[]；各 run 有 run_id、code（原训练代码提交）、versions[]。
  versions[] 含 version、parent_version、branch（来源任务分支ID）、batch、files（文件名→SHA256）。
  原训练代码提交与本次下载的归档分支提交不是同一个概念。
- append-coach.md：正式发布的指导正文，依次为 Accepted AC、Original task goal、Source task、Selected round、Claim scope、Strategic、Tactical、Provenance。
  两份正文各包含 4 条战略步骤、2 条战术；每条战术含 When to use、Method、Possible outcomes → next decisions、When to skip / opportunity cost。
  Provenance 引用 candidate、family_ref、verdict 的原始路径与 SHA256。
- coach-response.json：change_summary、coach_mode、conflict_review、documents、request_id、source_entry_ids、unresolved_conflicts。
  documents 是文件名到完整正文字符串的映射，里面的 append-coach.md 与独立 Markdown 文件完全一致。
- revision.json：以上回复字段，加 version、parent_version、document_files、source_entries、trigger_entry_id。
  document_files 和 source_entries 保留原文件路径与 SHA256；用来追溯发布版本、来源 admission 及触发任务。
- SHA256SUMS：清单和 6 个版本文件的 SHA256，共 7 项。

两套均为 coach_mode=append-v1，表示把接纳的 AC 指导逐字追加进 Meta；conflict_review=not_performed。
unresolved_conflicts=[] 不能解释为完成了冲突审核；正文也明确未评估冲突及跨任务迁移。
两套都是首版，每份只收录自己的一个来源任务，并非 formal48-11 接续 formal48-07。
原始 /runs/... 路径是远端训练环境的溯源引用，不是本地可用路径；此包未包含被引用的 candidate/family/verdict/admission 原文件，也没有 Player 源码、轨迹、图像或模型权重。

版本完整性：
已检查 dual-arm-meta.zip 的全部 8 个普通文件，与展开目录逐字节一致，没有额外版本。
其他 archives 条目为单臂：sa48-06-meta-archive.zip（v1–v4）、sa48-07-meta/（v01–v13）、sa48-11-meta/ 及同名 ZIP（v01–v10）。
根目录 guidance/formal48-07/ 的四组 dual_handle_lift 是另一套任务指导；分支内说明表明该快照下尚未进入正式 Meta，不能计作此处新增 Meta 版本。
这里的“全部”限于锁定提交的已发布文件，不代表服务器未上传数据或全部 Git 历史。

验证：9 个远端原文件 Git blob 哈希全部一致；SHA256SUMS 7/7 通过；Manifest 版本/哈希一致；JSON 内嵌正文与 Markdown 一致；ZIP 与目录一致。
