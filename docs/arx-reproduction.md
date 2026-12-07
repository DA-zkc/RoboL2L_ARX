# ARX 安装排错与交付

[安装主流程](../README.md) · [实验者操作手册](../TUTORIAL.md)

## 生成可移交副本

在维护电脑仓库内执行。只打包所选生产分支可达的 Git 对象。未提交的文件不会被打包，所以先检查 `git status --short`，并确认要交给对方的 README、手册和代码已经提交。不要把整个工作站家目录或 `.franka-player` 打成移交包。

```bash
ref=refs/heads/codex/arx-studio-production
out="dist/arx-studio-$(git rev-parse --short "$ref")"
mkdir -p "$out"
git bundle create "$out/arx-studio.bundle" "$ref"
git bundle verify "$out/arx-studio.bundle"
git rev-parse "$ref" > "$out/REVISION"
(cd "$out" && sha256sum arx-studio.bundle REVISION > SHA256SUMS)
```

将这个目录交给有权访问源码的人。在新电脑按 README 的 bundle 路线克隆，核对完整提交号。bundle 克隆的 `origin` 指向本地文件。若后续获准与 GitHub 协作，用 `git remote set-url origin git@github.com:DA-zkc/RoboL2L_ARX.git` 配置远端。发布分支和推送是独立操作。

## 环境与常见阻断

| 症状 | 检查 | 处理 |
| --- | --- | --- |
| SDK 导入失败，或基础安装报告提交不匹配 | `uname -m`、`python3.12 -V`、`git -C "${ARX5_SDK_DIR:-../ARX5_beta}" rev-parse HEAD` | 使用 Ubuntu 24.04 x86_64、Python 3.12 和 [SDK 锁](../config/arx-sdk-lock.json)指定的提交。保留已有 SDK 的未提交修改，用独立检出安装所需版本 |
| Node 版本过旧、Claude 原生程序找不到 | `node --version`、项目内 CLI 的 `--version` | 参考站使用项目内 Node 22.23.5，Codex 0.171.0，Claude Code 2.1.335。已有 npm 时可按下面命令配置，不改全局 Node |
| 终端登录成功、正式台仍显示模型不可用 | 检查运行用户、配置的 provider / model / endpoint、代理和服务环境 | 订阅模式使用同一 OS 用户的 CLI 登录。API 模式用新站自己的凭据，通过站点批准的环境注入方式交给服务。不要复制他人登录、把密钥放进源码或 URL。先做 **Test api** |
| SAM3 超时或尚未加载权重 | 查看 `.franka-player/perception/sam3.log`、`nvidia-smi` 和 `curl -fsS http://127.0.0.1:8116/healthz` | 核对 CUDA、锁定 torch / torchvision、权重 SHA-256 和本机清单的绝对路径。修好后从 `sam3` 阶段继续 |
| 接口不存在或相机被占用 | `ip -brief link show`、`ls -l /dev/serial/by-id/`、USB 序列号和占用程序 | 先核对左右绑定和所有者。原装置重启后若 CAN 未 up，可在没有其他控制器接管时按[固定绑定脚本](../scripts/start_x5_can.sh)恢复。相机权限变更后重新登录，核对角色后再连接 |
| 页内 CAN 恢复提示 helper 不可用 | 查 `systemctl cat robol2l-can1-recover.service` 和 `robol2l-can3-recover.service` | 如需启用此功能，由管理员核对两条固定绑定后运行 `sudo bash scripts/install_arx_can_recovery.sh "$(id -un)"`。安装本身不启动 CAN 或电机。实际恢复仍按现场支撑和维护流程操作 |
| 网页未打开或端口被占 | `ss -ltn`、`systemctl --user status robol2l-arx-studio.service` | 使用已运行的 ARX 服务。核对路径与端口。保留 Franka 的 8770/8771，无需终止它或重启电机 |

```bash
# 可选。已装 npm 且需项目内 Node 或 Claude 时，从仓库根目录运行
npm install --prefix .franka-player/tools/node --save-exact node@22.23.5
export PATH="$PWD/.franka-player/tools/node/node_modules/.bin:$PATH"
npm install --prefix .franka-player/tools/claude-code --save-exact @anthropic-ai/claude-code@2.1.335
```

新站使用非默认 SDK 路径时，让运行服务的用户也能读取该路径，并通过该用户服务的 `Environment=ARX5_SDK_DIR=/实际绝对路径` 配置。默认同级目录无需额外设置。SAM3 与主控制环境分开安装，`docs/software-requirements-py312.txt` 仅用于软件测试。

### 若 SAM3 安装卡在 Decord 0.6.0

仅用于这套 Linux x86_64 / CPython 3.12 环境。该上游轮包文件名标为 py3，但内部 WHEEL 标为 cp36 且有一项旧 RECORD 不一致。参考站使用了元数据校正包。已有参考站轮包时，核对其 SHA-256 为 `3d0db8c72923e2a04024db7b62a9ee4a6d71d1f032001c3516ded0096407f3cd`。没有副本时，可在新站按下面的命令从固定上游文件重建。脚本只接受已核对哈希的输入，逐文件验证包的代码和原生库保持原样。重建包的压缩时间可能使整包哈希不同。

```bash
# 从仓库根目录执行，base 已完成。wheel 工具仅装在临时构建环境。
d="$PWD/.franka-player/wheels/decord"
mkdir -p "$d/upstream" "$d/rebuilt"
python3.12 -m venv "$d/build-env"
"$d/build-env/bin/python" -m pip install 'wheel==0.48.0'
"$d/build-env/bin/python" - "$d/upstream" <<'PY'
import json, pathlib, sys, urllib.request
name = "decord-0.6.0-py3-none-manylinux2010_x86_64.whl"
with urllib.request.urlopen("https://pypi.org/pypi/decord/0.6.0/json", timeout=30) as r:
    row = next(x for x in json.load(r)["urls"] if x["filename"] == name)
with urllib.request.urlopen(row["url"], timeout=90) as r:
    (pathlib.Path(sys.argv[1]) / name).write_bytes(r.read())
PY
"$d/build-env/bin/python" docs/prepare_decord_wheel.py \
  "$d/upstream/decord-0.6.0-py3-none-manylinux2010_x86_64.whl" "$d/rebuilt"
```

当向导已创建 `.franka-player/venv-sam3` 后，在仓库根目录将校正包安装进**该环境**，再从 SAM3 阶段续跑。已经有参考站轮包时，替换下一行的文件路径即可。

```bash
.venv/bin/python -m pip --python .franka-player/venv-sam3/bin/python install --no-deps \
  .franka-player/wheels/decord/rebuilt/decord-0.6.0-cp312-none-manylinux2010_x86_64.whl
bash scripts/setup-arx.sh --station --from sam3
```

## 复现一条实验记录

用 **Run history → Outcome & export → Export evidence ZIP** 保存当次证据。交付时同时记录软件提交、SDK 提交、站点配置与外参批次、固定起始姿态、实物布局、模型与模式、Meta 条件及资料快照、两种速度、运行 ID、版本和修订号。只共享已获授权的图像和录像。凭据在对方工作站单独配置。

新装成功可以复现软件流程。相机安装误差、道具姿态、夹爪标定以及模型生成的不确定性都会影响真实结果。比较两次运行时，请用各自的记录和物理成功证据核对。
