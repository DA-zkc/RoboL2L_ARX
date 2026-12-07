# RoboL2L ARX Studio

用一对 ARX X5 (2023) 机械臂和三路 RGB-D 相机运行 Code as Policy 实验。实验者给出任务和成功标准，coding agent 基于冻结观测生成程序，工作站的 Runtime 执行并记录反馈。可以用 **With Meta / Without Meta** 对照参考资料对生成与复盘的影响。

**已经站在配好的工作站前？** 打开[正式控制台](http://127.0.0.1:8772/panel)，从[操作手册](TUTORIAL.md)开始。新装电脑或复现实验软件，请从下面选一条路线。

| 你要做什么 | 从哪里开始 | 完成标志 |
| --- | --- | --- |
| 阅读、开发或验证程序 | 1 → 2 | 全新虚拟环境的软件测试显示 `OK`，不需要机器人、GPU 或模型账号 |
| 在新电脑部署同一套设备 | 1 → 3 → 4 → 5 | 启动正式台，核对双臂、三台相机、模型和标定 |
| 为另一套双臂部署 | 1 → 2 → 3，先完成设备适配再接入 | 本套 CAN、相机、夹爪、外参、负载和起始姿态均已核验 |

## 1. 取得与正式台一致的源码

本文对应生产分支 `codex/arx-studio-production`，界面基线为 `4a1a699`。仓库默认分支可能仍是旧版。以下方式任选一种，建议检出到 `~/RoboL2L_ARX`，随仓库提供的 systemd 单元使用这个路径。请在**新电脑**执行，不要覆盖已有工作区。

**拿到工作站交付包时**，把 `arx-studio.bundle`、`REVISION` 和 `SHA256SUMS` 放进同一目录，从该目录运行以下命令。

```bash
sha256sum -c SHA256SUMS
git clone --branch codex/arx-studio-production ./arx-studio.bundle "$HOME/RoboL2L_ARX"
test "$(git -C "$HOME/RoboL2L_ARX" rev-parse HEAD)" = "$(cat REVISION)" && echo "Revision verified"
cd "$HOME/RoboL2L_ARX"
```

**从 GitHub 获取时**，先确认远端发布了生产分支，若未列出，请使用上面的交付包。私有仓库需要读取权限，也可换成已授权的 SSH 地址。

```bash
url=https://github.com/DA-zkc/RoboL2L_ARX.git
git ls-remote --exit-code --heads "$url" refs/heads/codex/arx-studio-production &&
  git clone --branch codex/arx-studio-production "$url" "$HOME/RoboL2L_ARX"
```

记录 `git rev-parse HEAD`。需要复现某一次发布时，使用与交付者相同的 **完整提交号**。bundle 包含 Git 源码和历史，SDK、SAM3 权重、虚拟环境、模型登录、实验录像和工作站运行目录需分别准备。维护者可按[生成可移交副本](docs/arx-reproduction.md)重新打包。

## 2. 软件复现，不连接设备

以下命令从仓库根目录执行。目标平台为 Ubuntu 24.04 x86_64、CPython 3.12。用独立开发环境 `.venv-dev` 验证桌面逻辑、Meta 输入及实验编排，真机环境另用 `.venv`。

```bash
cd "$HOME/RoboL2L_ARX"
sudo apt-get install -y python3.12-venv libgl1 libglib2.0-0
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/software-requirements-py312.txt -e .
.venv-dev/bin/python -m pip check
PYTHONPATH=.:tests .venv-dev/bin/python -m unittest test_studio_meta test_arx_startup_reads
.venv-dev/bin/python -m unittest discover -s studio_preview/tests -p 'test_*.py'
```

可在**没有机器人**的开发机上，用只读界面检查导航、表单和离线提示。

```bash
.venv-dev/bin/python studio_preview/server.py web --port 18782 --peer 18783
```

打开 [开发预览](http://127.0.0.1:18782/panel)。没有本机 ARX Runtime 时显示不可用是预期行为。该预览不能写入硬件。用 Ctrl+C 退出。日常测试不要执行 `tools/check_*` 一类硬件探针。

## 3. 配置真机环境

**先核对设备身份。** 默认配置源自一套具体装置。两台电脑或两个 Runtime 不应同时占用同一机械臂或相机。

| 设备 | 本仓库的参考绑定 | 新站需要核对 |
| --- | --- | --- |
| 左臂、右臂 | `can1`、`can3` | USB-CAN 序列号及物理左右臂，见 [CAN 启动脚本](scripts/start_x5_can.sh) |
| 全局、左腕、右腕相机 | `CP0B163000CK`、`CV2A961001AK`、`CV2A961000DJ` | 插头、角色、序列号、安装位置和有效彩色/深度 |
| 几何与初态 | [双臂配置](config/arx-x5-2023-dual.json) 引用外参、commissioning、TCP 和负载文件 | 换设备或改变安装后重新测量与验收。当次实验的固定起始姿态另由实验者保存 |

**同一套设备换电脑**时，准备 Ubuntu 24.04 x86_64、可用的 NVIDIA 驱动（SAM3 采用 CUDA 12.8 版 PyTorch）、磁盘空间、网络、sudo 和实验者的模型访问权限。以日后运行服务的普通用户启动向导。

```bash
cd "$HOME/RoboL2L_ARX"
bash scripts/setup-arx.sh --station
```

| 向导阶段 | 做什么、如何判断通过 |
| --- | --- |
| `system` / `base` | 安装系统包、仓库内 `.venv` 和 [锁定的 ARX SDK](config/arx-sdk-lock.json)。默认 SDK 位于同级 `../ARX5_beta`。已有同提交 SDK 可指定 `ARX5_SDK_DIR`。只需安装驱动与控制软件时运行 `bash scripts/setup-arx.sh`，不会打开设备。 |
| `codex` | 安装项目内 Codex CLI，检查当前用户的 ChatGPT 登录。远程终端可按向导选择设备码。API 模式、备用 CLI 和 Node 版本见[模型配置](docs/api-coding-agents.md#installation-and-configuration)。 |
| `sam3` | 单独创建 GPU 环境，检查 CUDA，下载约 3.2 GiB 权重，校验源码版本和权重 SHA-256。已有权重可设置 `ROBOL2L_SAM3_CHECKPOINT` 为绝对路径。服务的 `/healthz` 应报告 `weights_loaded: true`。 |
| `devices` | 现场核对序列号、支撑双臂并确认无其他控制器或相机程序。输入 `YES` 后向导配置 CAN、USB 权限，并从三台相机分别读取一帧。若刚加入 `plugdev`，可能需要重新登录。 |

向导的 `--from` 会从指定阶段**一直执行到设备配置**。例如修好 SAM3 后运行 `bash scripts/setup-arx.sh --station --from sam3`。若碰到 Decord 轮包、CLI 版本或 USB 权限问题，见[环境排错](docs/arx-reproduction.md)。新搭建的另一套装置要先核对并适配设备脚本和站点配置，勿对不匹配的设备确认 `devices`。

**模型与感知。** 在 **Tasks & models → Model profiles** 选择 Codex 订阅或 API 配置。OpenAI API 需要 Responses 与工具调用，Claude 需要 Messages 与工具调用。API 密钥通过服务器端环境提供，网址和源码中不要放密钥。systemd 用户服务与交互终端的环境可能不同。[感知锁](config/perception-lock.json)给出源码、权重哈希与端口。ARX 使用 SAM3，默认不会启动 Contact-GraspNet。依赖检查与权限配置见[复现补充说明](docs/arx-reproduction.md)。

## 4. 启动正式台

**已安装的工作站**只需第一条命令。它是以后“拉起 ARX 服务”的入口，用户登录后也可由已启用的服务启动。

```bash
systemctl --user start robol2l-arx-studio.service
systemctl --user status --no-pager robol2l-arx-studio.service
```

**新电脑**完成安装后，用以下命令注册并启用仓库内的服务定义。

```bash
cd "$HOME/RoboL2L_ARX"
install -Dm644 config/systemd/robol2l-arx-studio.service \
  "$HOME/.config/systemd/user/robol2l-arx-studio.service"
systemctl --user daemon-reload
systemctl --user enable --now robol2l-arx-studio.service
```

不使用 systemd 的新站可以在前台运行 `bash scripts/start-studio.sh`。同一工作站一次只启动一个入口。

| 本机地址 | 用途 |
| --- | --- |
| [8772/panel](http://127.0.0.1:8772/panel) | 正式书签。未连接时进入站点页。已连接时打开 8773 的英文实验台 |
| `8773` | 唯一 ARX Runtime，正式台的控制指令在这里受会话和设备状态约束 |
| `8782` / `8783` | 维护电脑另装的只读预览及其配套服务，新站部署正式版不需要它们 |
| `8116` / `8117` | ARX 的 SAM3 / 可选感知服务端口 |
| `8770` / `8771` | 同机 Franka 保留端口 |

## 5. 首次验收与维护

1. 打开正式书签。未连接时，先清空工作区，再点 **Connect ARX**。网页本身不会连接、启动实验或接管手动控制。
2. 查看 **Hardware**，核对两臂均为 **Reporting**、三路相机绑定正确并各有彩色和深度、软件停止通道已就绪。查看 **Calibration → Active calibration** 的状态和 ID。
3. 若第一次使用该套安装，核验负载、夹爪端点和外参后，在 **Hardware → Fixed pose and manual positioning → Save pose** 保存将来需要返回的双臂及夹爪姿态。能打开网页或通过软件测试仍需与现场验收分开记录。
4. 按[操作手册](TUTORIAL.md)准备任务。**Start experiment 会先移动双臂和夹爪**。不要用它验证安装。

排错可用 `journalctl --user -u robol2l-arx-studio.service -n 60 --no-pager`。Runtime 日志在 `.franka-player/panel/sessions/<session>/server.log`，SAM3 日志在 `.franka-player/perception/sam3.log`。运行档案与登录凭据不进 Git。普通网页刷新、启动器的 **Reload console** 和可能停止电机的 **Reload hardware** 含义不同，详见[运行与回退](docs/arx-production-studio.md)。

### 代码入口

| 要改的内容 | 入口 |
| --- | --- |
| 英文 UI、正式台接入 | [页面与组件](studio_preview/static/)、[同源接入](studio_preview/native_ui.py) |
| 单站启动、动作派发、硬件所有权 | [启动器](robol2l_deploy/launcher.py)、[Runtime](robol2l_deploy/runtime.py)、[常驻 owner](robol2l_deploy/arx_owner.py) |
| 生成、执行、复盘、八版预算和归档 | [实验控制器](robol2l_deploy/cap/experiment.py)、[实验协议](docs/single-task-experiment.md)、[Meta 资料](meta/README.md) |
| 双臂、夹爪、RGB-D 适配 | [设备适配层](robol2l_deploy/adapters/)、[标定](docs/arx-calibration.md)、[夹爪及 TCP](docs/arx-grasp-geometry.md) |

保留的 `franka_player`、`franka_cap` 包名用于共用接口，ARX 不需要安装 Franka 驱动。来源和再分发条件见[第三方声明](THIRD_PARTY_NOTICES.md)、[源码快照](config/source-snapshot.json)及[历史发布验证](docs/publication-validation.md)。
