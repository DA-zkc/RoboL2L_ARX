# RoboL2L_ARX

**本机正式 ARX 控制台**：[实验台](http://127.0.0.1:8772/panel)。以后“拉起 ARX 服务”指启动用户服务 `robol2l-arx-studio.service`。8782 保留作只读测试。详见 [运行、权限与回退](docs/arx-production-studio.md)。

ARX X5 (2023) 双臂真机部署栈：CaP 程序生成与执行、唯一 Runtime、ARX SDK 适配器、常驻硬件 owner、三路 RGB-D、SAM3 客户端与推理服务，以及浏览器控制台。

这是 ARX 工作站的独立源码快照，初始版本发布于 2026-11-24，最近同步于 2026-12-04。新实机实验按实际运动计入 **8 版（v00–v07）** 的额度，同一版可以保留多份程序。

12 月 4 日更新了夹爪到位反馈、六轴轨迹同步、相机超时诊断和手动重跑。Codex 生成首请求即接收完整冻结文本与图像，控制台可区分工具执行、等待模型数据与 CLI 退出。

## 2026-12-03 架构更新：官方 coding agent 与 Player 实验协议

选择 OpenAI API 时，控制台启动官方 Codex（`codex exec`）。选择 Claude API 时，启动官方 Claude Code（`claude -p`）。CLI 在隔离的工作目录里通过 MCP 读取任务、冻结图像和历史反馈，写完整程序，根据静态校验结果修订，再提交给实验控制器。实机动作仍由 StationRuntime 按实验授权派发。

Codex plan 订阅模式也使用同一官方 coding agent，通过本机 ChatGPT 登录使用额度，不回退到 API key。新实验采用 `player_prompt_v2`：生成时读取冻结输入和图像，编辑完整源码，并在最终提交中附带 PRE-A 分析与 PRE-B 预测；宿主执行静态校验后才交给原 Runtime。旧 `player_pre_v1` 实验继续沿用原有顺序与记录。

复盘首请求直接包含准备好的文本和冻结图像，只开放 `submit_decision` 并要求非空 POST；不在复盘阶段编辑或执行源码。Codex 中间 error 事件若随后正常完成，不再一律误报失败；明确失败、未恢复错误、异常工具、非零退出、取消或无有效提交仍拒绝。

- API 测试仅要求官方 CLI 正常结束且有非空回复，独立上限 30 秒，不加载 coding MCP。
- 人工显式重试生成或复盘请求的单次预算为 5 分钟；普通生成/复盘保留原预算，不自动重试 HTTP 错误。
- 首次采集失败、尚无初态和版本时，可显式“重新复位并记录初态”，复用冻结目标和速度，保留故障与重试记录。
- 实验页软件即停位于机器状态标题右侧，保留原停止与恢复行为。

安装官方 CLI、配置 API 接口及验证工具调用循环的方法见[接入指南](docs/api-coding-agents.md)。实验计次、授权与重试规则见[实验流程](docs/single-task-experiment.md)。

## 2026-12-01 恢复与计次修复

恢复当前姿态时先写入实测夹爪目标，再请求关节保持，避免外层重复获取 SDK 非重入命令锁造成死锁；owner 能力版本为 `current_hold_recovery_version=3`。恢复前检保留实测值和 SDK 边界内目标；明确拒绝与未知结果分别记录，页面保留具体原因。

新 ARX 实验按实测运动计入八版额度；未达到计次条件时在同版修订程序，记录所有源码、反馈和视频，不回位、不重新采图。进入下一计次版本仍需要新的复位授权；旧实验按原规则保留。

## 2026-12-01 同步范围

- 固定初始姿态、先回位再记录初态、夹爪复位、仅复位，以及不占八版预算的独立重跑和可选录像。
- 实验者总结的保存、历史直接展示与搜索；Franka 风格三栏界面、分批 Markdown 资料和 API 连通性测试。
- 双腕标定参考配置与负载模型更新、单人自动采样、双臂软件即停。
- 按序列号隔离相机进程、取消与迟到响应拦截、双臂独立健康采集、温度电流留档和显式检查恢复。
- 固定设备 CAN helper 与最小权限安装脚本；发布不会执行安装或启动服务。
- 即停期间的人工专用摆位、锁位和独立松爪通道，以及页内停止详情和恢复入口。
- 保存总结后的流程收尾、历史成功版本与阻塞原因、Meta 拖放导入和 [双臂 Meta 参考资料](meta/README.md)。
- 新实验独立冻结复位速度系数（默认 0.3），同版低于运动边界时复用原观测修订代码，不自动复位；进入下一计次版本仍需新的复位授权。

本次是源码发布，不是在线部署。各工作站是否已加载功能须以实际 Runtime/owner 能力为准；更新 owner 前须重新确认当时双臂有实物支撑，不得中断正在进行的实验。70°C / 75°C 是用户依据现场记录指定的温度提醒值，不是厂家保护阈值；软件即停和监控不构成机械防坠保证。

详见 [实验流程](docs/single-task-experiment.md)、[控制台变化](docs/franka-console-layout.md)、[软件即停](docs/arx-software-stop.md)、[设备可靠性与维护](docs/device-reliability.md) 和 [发布验证](docs/publication-validation.md)。

## 包含的内容

| 路径 | 内容 |
| --- | --- |
| `cap_harness/` | 固定上游版本的 CaP API、类型、执行器、SAM3 / Contact-GraspNet HTTP 客户端和服务 |
| `robol2l_deploy/cap/` | 模型调用、生成/复盘、隔离程序执行、八次预算、人工继续决定、反馈摘要和录像 |
| `robol2l_deploy/adapters/` | ARX 单臂/双臂适配、SDK 原生规划/查询、夹爪、负载/TCP、Orbbec RGB-D、Mock |
| `robol2l_deploy/arx_owner.py` | 独立于控制台生命周期的常驻硬件 owner |
| `robol2l_deploy/providers/` | 感知调用、观察绑定和本地推理服务启动 |
| `robol2l_deploy/web/`、`franka_player/` | 启动器、控制台、标定、手动摆位和实验页面 |
| `config/`、`robol2l_deploy/models/` | 工作站配置、已记录的夹爪端点/外参、模型来源及锁定版本 |
| `scripts/`、`tools/`、`tests/`、`docs/` | 启动/安装辅助、诊断工具、软件回归和技术说明 |

`franka_player`、`franka_cap` 和少量 Franka/native 兼容代码保留原包名，因为控制台与共用接口仍依赖这些模块；它们不代表 ARX 需要安装 Franka 驱动。仿真训练目录、原仓库 Git 历史、现场实验档案/录像、虚拟环境、密钥和模型权重不随本仓库发布。

## 安装

主控制环境使用 **Ubuntu 24.04 / Linux x86_64 / Python 3.12**，以匹配锁定 ARX SDK 的二进制 ABI。

### 同一套双臂只换电脑

在目标电脑上以日后运行控制台的普通用户打开终端。准备好 GitHub SSH、可用的 NVIDIA 驱动、网络和 sudo 权限。安装顺序如下。

```bash
git clone git@github.com:DA-zkc/RoboL2L_ARX.git
cd RoboL2L_ARX
bash scripts/setup-arx.sh --station
bash scripts/start-studio.sh
```

| 步骤 | 向导操作和通过条件 |
| --- | --- |
| `system`、`base` | 安装 Ubuntu 系统包、仓库内 Python 环境和锁定的 ARX SDK，并检查控制台入口。 |
| `codex` | 安装项目内官方 Codex CLI。已登录 ChatGPT 时直接复用；首次登录按终端提示打开浏览器，SSH 终端可选设备码。控制台使用相同用户的登录状态。 |
| `sam3` | 安装锁定的模型源码与 CUDA PyTorch，下载约 3.2 GiB 的 ModelScope 权重，核对 SHA-256 后写入本机清单。向导启动本地 SAM3，等到服务报告权重加载完成。 |
| `devices` | 现场确认后启用固定的 USB-CAN 绑定，安装 Orbbec 权限规则，逐一读取全局、左腕、右腕相机的对齐 RGB-D 帧。请先退出占用设备的控制台与相机程序。 |

出错时向导给出续跑命令，例如 `bash scripts/setup-arx.sh --station --from sam3`。已下载的权重可复用；若已从旧电脑复制 `sam3.pt`，可在运行前设置 `export ROBOL2L_SAM3_CHECKPOINT=/absolute/path/to/sam3.pt`。下载地址和校验值见 [感知锁文件](config/perception-lock.json)，服务日志在 `.franka-player/perception/sam3.log`。

打开 `http://127.0.0.1:8772/panel`，选择 **ARX X5 (2023) 双臂 → 连接真机**，核对关节状态、故障提示及三路图像。保持原底座、腕相机和全局相机安装位置时，可沿用仓库内的标定、Home 和夹爪端点。若安装位置动过，请先按[标定说明](docs/arx-calibration.md)复验。新电脑首次实验需要在控制台保存固定初态，选择 **Codex 额度**、填写任务并摆好物体，再点击 **开始实验**。开始会先返回保存的臂爪姿态。

只需安装基础控制台或运行 Mock，可使用原入口 `bash scripts/setup-arx.sh`，再运行启动脚本。系统需有 Git、Python 3.12、`python3.12-venv`、`python3.12-dev`、`build-essential`、`linux-libc-dev`、`libgl1` 和 `libglib2.0-0`。已有锁定版本 SDK 可通过 `export ARX5_SDK_DIR=/absolute/path/to/ARX5_beta` 指定，启动时保留该变量。

依赖厂商库的系统安装请按该版本 SDK 文档执行。不要为了运行本项目盲目执行厂商全局免密 sudo 脚本。

### 配置工作站

当前 `config/arx-x5-2023-dual*.json` 是原工作站的参考配置，包含 **left/can1、right/can3**、相机序列号、双臂外参、Home、夹爪端点及负载模型。它们不是任意两台机器通用的标定值；新工作站必须核对设备绑定和标定。不要直接把原工作站 Home 用于另一套装置。

- [标定与复验](docs/arx-calibration.md)
- [夹爪与 TCP 几何](docs/arx-grasp-geometry.md)
- [手动摆位](docs/arx-manual-positioning.md)
- [Runtime 生命周期](docs/arx-resident-runtime.md)
- [SDK 原生约束与项目边界](docs/arx-sdk-cap-only.md)

`scripts/start_x5_can.sh` 保留原工作站 USB-CAN 绑定，运行前核对脚本中的设备标识。`scripts/setup-arx-cameras.sh` 配置 Orbbec USB 权限，需要 sudo。上述脚本不作为机械臂动作接口。

### 感知服务

应用层服务和客户端已包含。SAM3 模型源码、GPU 环境和权重作为独立依赖安装，来源、commit、权重 SHA-256、端口见 [`config/perception-lock.json`](config/perception-lock.json)。完整步骤见 [感知部署说明](docs/automatic-perception.md#环境与来源)。

将模型源码安装到 lock 指定的 `vendor/` 子目录，权重清单放在不入库的 `.franka-player/perception/weights.json`，格式为：

```json
{
  "sam3": {
    "path": "/absolute/path/to/sam3.pt",
    "sha256": "与 config/perception-lock.json 中的 weights_sha256 一致"
  }
}
```

SAM3 环境可使用 `.franka-player/venv-sam3`；否则服务使用 `.franka-player/venv-perception`。该环境需能导入本仓库及对应的 vendor 模型包。

```bash
.venv/bin/python scripts/perception-service.py sam3
```

服务会先核验源码 commit 和权重哈希。`http://127.0.0.1:8116/healthz` 中 `weights_loaded=true` 才表示模型加载完成。ARX 启动器不自动启动 Contact-GraspNet；其代码保留，但默认抓取坐标转换包含 Franka 模型假设，不能直接当作 ARX 抓取标定。

在实验页的 API 配置中选择提供商、模型和接口地址。密钥可保存在工作站的本地配置中，也可指定环境变量，OpenAI 和 Claude 的默认变量名分别为 `ROBOT_MODEL_API_KEY` 和 `ANTHROPIC_API_KEY`。本地模型设置和密钥只保存在工作站上。

## 本机双控制台维护

Franka 使用 8770（控制台）和 8771（Runtime）。ARX 使用 8772（控制台）和 8773（Runtime），专用 SAM3 地址为 `http://127.0.0.1:8116`。8117 预留给可选感知服务。ARX 启动脚本只提供双臂 ARX 和 Mock，网页本身不连接设备。

本机的用户服务是 `robol2l-arx-studio.service`。用 `systemctl --user status robol2l-arx-studio.service` 查看状态，用 `journalctl --user -u robol2l-arx-studio.service` 查看启动日志。启用服务后，用户登录时启动网页。服务已运行时直接打开网页，无需再次运行启动脚本。

开发使用本仓库的 `.venv/bin/python`。包含 SDK 的软件测试可设置 `PYTHONPATH=.:tests:../ARX5_beta`。SAM3 的独立环境、权重、日志和实验记录都在本仓库的 `.franka-player/`。两套程序共用物理 GPU，ARX 在需要时才加载模型。不要用设备配置向导做日常软件检查。

本机给 Decord 0.6.0 的发布轮包校正了 Python 3.12 标签。代码与二进制文件逐一比对一致，已通过合成视频解码。原包和本机轮包保存在 `.franka-player/wheels/decord/`。重建感知环境时，可用该环境的 pip 安装该目录内的 `decord-0.6.0-cp312-none-manylinux2010_x86_64.whl`。

## 启动

```bash
bash scripts/start-studio.sh
```

打开 `http://127.0.0.1:8772/panel`，选择 ARX 双臂。实验前保存固定初始姿态并布置夹爪和物体；点击开始会先返回冻结的臂爪目标，再采集本次真实初态并生成首版。后续可仅复位、复位并继续，或独立重跑某一版，通过同一个 Runtime 执行。结束后可填写实验者总结；总结在历史列表直接显示、支持关键词搜索并随记录导出。

普通控制台重载保留常驻硬件 owner；硬件 owner 更新、关闭或更换模型属于另外的维护操作。不要运行第二个控制器接管正在使用的 CAN/相机，也不要把 SDK 参考轨迹结束当成物理到位验收。

## 软件检查

无需连接真机即可验证实验编排、公共 API 和感知处理。示例：

```bash
PYTHONPATH=.:tests .venv/bin/python -m unittest \
  test_operator_continuation test_experiment_pipeline \
  test_experiment_auto_reset test_experiment_model_recovery \
  test_sam3_confidence test_depth_projection
```

部分 ARX 原生语义测试需要 SDK：在 `PYTHONPATH` 追加 `$ARX5_SDK_DIR`。模型服务测试可能需要额外依赖；依赖现场私有档案或旧上游路径的历史测试不保证在新克隆中运行。软件 Mock 输出不是真机成功证据。

## 来源与发布说明

- 源码快照与原始文件哈希：[`config/source-snapshot.json`](config/source-snapshot.json)
- 外部 SDK 锁：[`config/arx-sdk-lock.json`](config/arx-sdk-lock.json)
- 许可与来源：[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
- 部分历史技术文档引用原工作站的 `.franka-player/` 档案和绝对路径；这些是来源索引，现场数据未公开。
