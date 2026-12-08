# ARX Studio 操作手册

**入口**　[打开正式控制台](http://127.0.0.1:8772/panel)　·　[安装与复现](README.md)　·　[急停后怎么恢复](#recovery)

第一次到工作站，先完成下文的「第一次使用」。日常做实验直接从 **Experiment desk** 开始。文中的英文加粗文字与正式台界面一致。界面右上角的 **Operator console** 表示正式台。维护电脑的 8782 是只读预览，可以查看真机数据，无法派发动作。

## 第一次使用

1. **连接。** 在现场确认工作区无人、线缆无干涉、两臂和夹持物状态明确，知道实体急停的位置。打开书签。若看到 **Dual-arm workstation**，点 **Connect ARX**。它会初始化双臂并读取设备。若已进入实验台，无需重复连接。
2. **认清画面。** 在 **Experiment desk → Workcell view** 依次点 **Global / Left wrist / Right wrist**，用 **Channel** 切换彩色与深度。打开 **Hardware** 核对双臂反馈、相机序列号和角色。三路都应有对应画面。若显示等待画面、绑定未知或停止通道未验证，先处理提示。
3. **核对标定。** **Calibration → Active calibration** 显示已加载的标定及批次。与已验收安装相同且状态正确时可以沿用。换相机、松动支架、移动基座或改变安装后，先[重新标定](#calibration)。
4. **保存起始姿态。** 在安全条件下用 [Manual control](#manual) 整理双臂和夹爪，将两臂停稳并保持。回到 **Hardware → Fixed pose and manual positioning → Save pose**。保存的是当下**两臂的关节位置和两个夹爪的开度**，不记录道具的位置。回到实验台，应看到 **Starting pose · Saved**。已经有合适目标时无需覆盖。
5. **准备模型和 Meta。** 打开 **Tasks & models → Model profiles → Profile editor** 在页内核对模型模式，点 **Save settings** 保存。可用 **Test saved API profile** 测试所选已保存配置的连接，这会发出一次模型请求。选择 With Meta 的实验先到 **Reference material → Import and selection**，选择 Markdown 文件或 ZIP，再用 **Import skills** 导入。可从仓库的 [Meta 示例](meta/README.md) 开始。

## 日常做一次实验

### 1. 填任务，选实验条件

实验任务区的 **Reset** 只复位双臂和夹爪。新建实验时，它在 **Start experiment** 旁边，使用站点保存的初始位置。复盘的待分析画面固定后，可在同一任务区点 **Reset** 提前复位。复盘继续分析原画面。同一区域也可以独立松开左爪或右爪。日常摆位点 **Correct the scene**，在任务区接管、调整并交还控制权。**Safety & recovery** 保留给急停、异常与故障恢复。复盘结束且实验等待下一次尝试时，任务区会显示 **Reset and continue**，可以填写本次继续的备注。该按钮按既有流程再次复位、重新观测并继续。无论选择哪种复位，都要先确认路径和夹爪净空。单独点 **Reset** 不会启动实验或派发下一次尝试。

在 **Experiment desk → New experiment** 填写目标和验收标准。写出最后能看到的结果，便于实验者与模型对照同一件事。

| 输入项 | 一次示例 |
| --- | --- |
| **Task goal** | 把蓝色方块放入托盘。 |
| **Success criteria** | 方块完全落在托盘内并静止，两个夹爪均已放开，托盘没有移位。 |
| **Meta guidance** | 对照组点 **Without Meta**。使用经验资料时点 **With Meta**，并在 **Meta reference library** 选择具体资料库。 |
| **Recommended experiment speed**（0 < s ≤ 1） | `1` 表示本站默认速度的 1 倍。它是给生成程序的运行速度建议，单个动作的实际速度可从执行记录查看。 |

![新版实验准备表单，包含任务、验收标准、Meta 开关和推荐速度](docs/images/experiment-setup.png)

*手册插图来自软件测试台，用于辨认控件。示例数值和状态不代表真机验收。*

**With Meta** 会将本次实际传给模型的资料快照用于生成和复盘。运行中切换站点资料库不会改写本次快照。**Without Meta** 会从模型输入中排除该资料，即使站点已有启用的资料库。做对照时，可用 **Load a saved task** 复用任务文字，保持模型、速度、场景和验收标准一致，分别新建两次实验。历史资料缺少条件时显示 **Not recorded**，不能据此当成对照组。

### 2. 核对并开始

- 实验台首页直接显示 **Start experiment**。需要查看详细参数时点 **Review setup**，核对任务、Meta 条件、固定姿态、物体摆放和可动范围。设置摄像记录时选需要的视角。首页草稿只在当前浏览器保存，此时尚未下发实验。
- 偶尔需要改复位速度时，展开 **Return settings → Reset speed multiplier**。默认是本站基准的 `0.3` 倍。它独立于实验推荐速度，并随本次实验冻结。
- **在首页点 Start experiment，核对弹窗中的目标并确认后会产生真机动作。** 双臂和夹爪先返回已保存的目标，再采集初始场景、请求模型、检查程序并执行。确保人员已离开工作区，夹爪开合和双臂返回路径上没有道具或线缆。如果弹窗中的目标与预期不符，取消启动并检查已保存的姿态。运行状态会在同一实验台更新，相机视图保持原尺寸。

### 3. 看模型和机械臂正在做什么

生成阶段在实验台看 agent 活动，**Run controls → Model request progress** 可看请求耗时和遥测。首次 30 秒没有可见活动时会提醒。连续 120 秒没有可见活动时会再次提醒。两者都不会报错或终止实验。可检查模型配置、网络或代理。若仅遥测过期，无法据此断言模型已经停工。

开始前可在 **Review setup → Record camera video** 为每台相机分别勾选 **Color**、**Depth** 或两者。相机预览的通道不影响录像选择。深度视频可回看，逐帧距离数据随实验 ZIP 导出。

程序开始执行后，点 **Inspect versions** 或打开 **Experiment record → Versions & code**，先选版本，再选 **Program revision**。点 **View execution trace**，从第一条失败的工具调用开始，展开看源码行、输入、返回值和错误。耗时、规划速度等取决于该次回执是否记录。未记录的行号或到位结果不能当作成功。**Timeline** 看执行顺序和人工干预，**Initial scene** 看冻结的初态，**Agent input** 看当时发送的请求。

每次实验最多八个计次版本（v00–v07）。同一版本可有多份程序修订，未达到实测运动计次条件时可以在本版修改程序。进入下一计次版本需实验者重新授权复位。实验台运行状态下的 **Stop next dispatch** 阻止后续派发，正在进行的动作可能仍在执行。若有迫近危险，使用现场实体急停。

### 4. 选择结束、修正或继续

| 你想做什么 | 页面与动作 | 会发生什么 |
| --- | --- | --- |
| 道具放错，需松爪或摆臂 | 等待或错误页的 **Manual control**。新实验表单也可点 **Correct the scene** | 选择手臂和动作。物体需人工整理，见下一节 |
| 只想回到初始姿态检查现场 | **Manual control → Reset → Reset only** | 返回本次冻结的臂爪目标，或页面标明的站点目标。不会写下一版 |
| 场景已备好，需要下一计次版本 | 在允许继续时点 **Reset options → Reset and continue** 并核对提示 | 授权复位并继续当前实验。已到预算边界时按页面进行最终评估 |
| 结束当前实验并保留结果 | 实验台运行状态下的 **End experiment** | 保留已有记录。不要用结束实验代替急停 |

<a id="manual"></a>
## 手动操作

打开 **Manual control**，先选 **Left arm / Right arm**。正常操作先点 **Take control**，等状态显示 **You have control** 并等当前操作结束。若另一标签页已接管，先与对方协调。权限与会话和当前实验绑定，过期的计划需要重新规划。

![手动控制工作区，包含控制权、手臂选择和夹爪目标](docs/images/manual-control.png)

| 页签 | 怎么用 |
| --- | --- |
| **Gripper** | 托好物体。拖动滑杆或输入 **Target (%)**，再点 **Apply opening**。**Open fully** 会全开。百分比以该侧夹爪标定行程为准。拖滑杆本身不会派发动作。 |
| **Guidance** | 托住选定手臂后点 **Guide left arm** 或 **Guide right arm**，按照倒计时与状态提示摆位。完成时点 **Hold position**，保持托护直至现场确认已承重。 |
| **Joint** | 选 J1–J6，输入相对变化量（度），**Plan movement** 后查看目标与规划结果。确认现场可行才点 **Execute plan**。 |
| **Pose** | 可用 **Use measured pose** 读入起点。按页面显示的参考系填写 XYZ（米）和 WXYZ 单位四元数，再规划、执行。检查路径。规划成功不等于已经验证无碰撞。 |
| **Reset** | 页面会指明实验冻结目标或站点保存目标。**Reset only** 会移动臂和爪，需先检查道具和人员位置。 |

操作结束先保持手臂，再点 **Return control**。交还控制权不会续跑实验。若显示 **Restore controls**，它恢复的是派发能力，实验是否继续仍需另行选择。

<a id="recovery"></a>
## 出错或按了急停

**如果现场有危险，先用实体急停并保持人员远离工作范围。** 网页的 **Software stop** 会请求双臂保持，网页不能确认实体按钮状态或机械臂已经停稳。只按实体急停时，页面可能没有自动跳转，可直接点右上角 **Safety & recovery**。

**按下软件急停后的恢复顺序**

1. 新报告的停止或设备故障会引导到 **Safety & recovery**。先看两臂是否停稳。若显示 **Hold not confirmed** 或 **Stop state unknown**，按实体急停和现场流程处理。在确认前不要靠近、松爪、反复复位或清除停止。
2. 显示 **Software stop latched** 后，若需要安全取出物体或调整特定手臂，在现场确认可接近并托护后点 **Manual takeover**。通道支持且该侧反馈有效时，可用该侧专用松爪、导引和保持操作。停止仍锁定。关节、位姿执行和常规复位保持受限。
3. 完成摆位后先 **Hold position**。核对实体急停与现场状态。设备仍报故障时，先按 **Inspect hardware** 和 **Inspect and recover devices** 处理具体设备。如果手动控制权仍被占用，先在 **Manual control → Return control** 交还，再回到新版恢复面板。按提示给双臂和负载可靠实物支撑，然后点 **Recover devices**。页面会跟踪同一张回执，控制器重启时无需重复提交。
4. 故障解决、无人处于运动范围、两臂停止接管且页面允许时，点 **Clear software stop**。若出现 **Controls paused**，再点 **Restore controls**。两步均不会自动回位或继续实验。
5. 返回实验台，查看中断版本最后一条执行回执，再决定 **Reset only**、**Reset and continue** 或 **End experiment**。动作结果未知时先检查实物和记录，不要重发同一步运动。

| 页面提示或症状 | 先做什么 | 何时继续 |
| --- | --- | --- |
| 模型请求超时 | **View model profile** 核对模式、模型、登录或 API 连通性。在 **Agent input** 看原请求 | 原场景仍有效且按钮可用时点 **Retry model request**。复盘失败时用 **Retry review**。它重试复盘，不重演动作 |
| 初始采集失败 | 核对三路图像、序列号、起始姿态及返回路径 | **Retry initial capture** 会再次移动到冻结姿态并采集，确认现场后再点 |
| 相机离线或某臂不再 Reporting | **Hardware** 查角色、绑定、CAN 和错误。若图像被其他程序占用，协调释放。停止通道未确认时优先现场处置 | 反馈恢复后核对本次观测及中断状态。相机恢复不会自动续跑 |
| 版本执行错误或结果不明 | **Inspect experiment record → View execution trace** 查工具、行号、是否已派发及设备回执，再检查实物 | 按当前页面允许的恢复路径处理。若回执缺失，保留记录并请现场维护者检查 |
| 所有动作灰显 | 查是否在 8782、是否已接管、是否有进行中任务、停止锁或故障 | 回正式台或处理对应状态。不要另起控制器抢占设备 |

<a id="calibration"></a>
## 更换标定板、相机或精度要求

1. 在 **Calibration → Board & capture** 按实物填写 **Columns / Rows**（格数）、**Square / Marker**（毫米）、**Dictionary** 和 **Legacy layout**，再点 **New batch**。换板或改变安装关系应开新批次。当前界面支持 ChArUco。
2. 固定板、底座和相机安装座。全局相机与所选腕相机应同时看到同一块板。在右侧 **Teach & capture → Supported arm** 选择手臂。如果提示手动控制权已被占用，在持有控制权的标签页点 **Manual control → Return control**。退出手动页面本身不会交还控制权。交还后托住手臂、依页面使能示教，停稳后松开按钮或空格，继续托稳手臂。回执正常后检查实际姿态，点击同一区域的 **Capture** 才记录一组。右侧同时显示每侧组数、下一组编号，以及最近一组腕部与全局相机的重投影 RMS（px）。切页或失焦只请求保持。毫米和角度的留出误差在求解后查看。
3. 两侧都要采。本站建议每侧至少准备 12 个多样姿态，改变位置并绕不同轴倾斜。看样本计数，失败的采样应重新布置，不能当作已记录。
需要让双臂和夹爪回到已保存的站点初始姿态时，结束示教或采样，在 **Calibration workspace** 点 **Auto reset**。确认两侧路径及夹爪净空后再提交。速度为站点默认倍率的 0.3 倍，复位不记录样本或改变标定。

4. 到 **Samples & results → Solve**。查看留出样本的像素、平移（mm）、旋转（°）误差。每侧每第四个样本留出。按本次任务要求在 **Validation tolerances for this review** 比较误差。满意后点击 **Save calibration result** 保存当前批次的结果，再用 **Download report JSON** 下载副本。只点 Solve 不写入报告。页面阈值只用于本地比较，不会改写 Runtime 或授予上线资格。
5. 求解只保存报告。要更换生产外参，由维护者按[标定说明](docs/arx-calibration.md)核验独立参照、设备绑定、工作站配置及关联负载，安排支持双臂的维护窗口，再确认 **Active calibration** 的 ID。未通过时保留旧标定，另开批次补采。

## 回看、导出与交班

- 在 **Run history → Find runs** 按目标、ID、状态、标签或实验者总结搜索。选择实验，打开 **Versions & code** 定位版本和修订，或去 **Outcome & export → Export evidence ZIP** 导出证据。恢复现场前先记下运行 ID、版本和修订。
- **Outcome & export** 同时显示模型判断、物理成功证据和实验者总结。没有独立物理验证时如实保留 **Not verified**。可在此补充人工观察。**Manage selection** 可批量管理记录，删除前核对选中项和导出备份。
- **Independent replay** 会返回已保存目标并在真机上执行所选版本的最新程序修订。它不消耗八版预算。单纯查看历史、源码或视频无需点重跑。
- **Advanced tools** 给需要诊断的维护者用，可查看冻结 RGB-D、感知与轨迹工作台、公共 API、CaP 会话和证据。所有操作均使用 Studio 的英文界面。进入页面本身不会运动，其中的执行按钮仍可能派发真机动作。
- 交班前结束手动导引并核对保持状态，写下实验结果、未处理故障和标定 ID。日常不需要断开硬件。**Disconnect hardware / Reload hardware** 可能停止电机，须在维护窗口托稳双臂后操作。

### After an undervoltage report

Studio checks fresh feedback from both CAN links and all 14 motors. If undervoltage is still present, support the arms and check the power supply. A cleared motor code does not measure supply voltage. When the motors report clear but controller protection remains, use **Safety & recovery → Inspect and recover devices**. Support both arms and the load, then choose **Arms and load supported · recover**. Studio follows the single request through the restart and checks the measured hold. It never releases a stop or resumes the experiment automatically.

If both controllers return to healthy position control by themselves, Studio can retire an idle monitoring alert after confirming fresh feedback and reading the robot state. An interrupted action, unknown outcome, stop, or inspection requirement still needs the corresponding recovery step.
