# Meta reference material

For the recorded hardware demos, import the [frozen hardware demo reference](hardware-demo-reference.md). The archived workstation imports preserve the original Markdown bytes with SHA-256 `5481a7fd18e05a7aed191e74b8ca778d7edc54313615af2503ce3d5ef1eb178c`. The recorded run export identifies the bounded reference actually presented to its agent.

In the experiment desk, import either the Markdown file or the matching ZIP through **Add Meta / reference material**. Both formats contain the same text. Import the task-specific file and record the selected reference and digest with the run.

| Reference task | Markdown | ZIP | Source revision |
| --- | --- | --- | --- |
| Bimanual handover, right arm first | [Reference](bimanual-handover-v01.md) | [Import ZIP](bimanual-handover-v01.zip) | formal48-11 / v01 |
| Bimanual stacking, left arm first | [Reference](bimanual-stacking-v01.md) | [Import ZIP](bimanual-stacking-v01.zip) | formal48-07 / v01 |

These frozen references are supplied to the coding agent as text. The agent uses the live workcell observation and the deployed tool API to plan and check its actions. The files preserve the original input bytes so a saved digest can be checked independently.

Both snapshots are independent `v01` revisions with no parent.

The snapshots were taken from `Wzz-D/RoboL2L` at commit `39436af64de7c0c1b6bc1ff86c18d85fecd51e02`. [Source archive at the pinned commit](https://github.com/Wzz-D/RoboL2L/tree/39436af64de7c0c1b6bc1ff86c18d85fecd51e02/archives/dual-arm-meta)
