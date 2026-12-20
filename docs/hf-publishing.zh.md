# PhysBooth 在 Hugging Face 的首次交付

目标仓库为 [Ruixiang/PhysBooth](https://huggingface.co/datasets/Ruixiang/PhysBooth)，类型选 **Dataset**。本批只准备预设数据。SDK 0.3.0 通过独立 wheel 安装，场景 1.0.0 经授权核查后再放到同一仓库的 `scenes/`。XBot 由用户自行取得，仓库不放角色文件。

## 1 · 确认仓库

在 [仓库文件页](https://huggingface.co/datasets/Ruixiang/PhysBooth/tree/main) 确认仓库为 **Private**。上传会替换根目录的 `README.md`，包括其中的许可标签。上传前核对资产许可与本地卡片，保留远端需要的内容。若使用其他账号或组织，先替换本指南和 [Dataset Card 模板](templates/hf-presets.md) 中的仓库 ID，重新构建。

## 2 · 检查本地目录

已准备好的目录是 `/root/autodl-tmp/PhysBooth/dist/hf-presets-1.0.0`。只上传这个目录的内容，避免上传整个工作区、`assets-local/` 或 `dist/`。

| 文件 | 内容 |
|---|---|
| `README.md` | 英文 Dataset Card、用户安装步骤和全部 25 个拍摄预设 |
| `props/` | 20 份道具绑定及 20 份压缩网格，保留 `.json.gz` |
| `poses/` | 23 份场景姿态文件，含 25 个预设 |
| `anchors/` | 8 份场景锚点 |
| `SHA256SUMS.presets` | 71 个数据文件的哈希，独立于场景校验清单 |

```bash
cd /root/autodl-tmp/PhysBooth
PACK="$PWD/dist/hf-presets-1.0.0"
(cd "$PACK" && sha256sum -c SHA256SUMS.presets --quiet)
```

更新资产后可执行下列命令重建。选择新目录，确认后把后续命令的 `PACK` 指向新版。

```bash
python scripts/build_hf_presets.py --scene-root dist/physbooth-scenes-1.0.0 \
  --output-dir dist/hf-presets-1.0.0-rc2
```

## 3 · 私有上传

确认本批数据可交由 HF 托管。使用有该仓库写权限的账号，在自己的终端运行 [HF CLI](https://huggingface.co/docs/huggingface_hub/guides/cli)。令牌只输入本机登录提示。先核对网页的 Private 标志，已有仓库的可见性要在网页管理。

```bash
python -m pip install -U huggingface_hub
hf auth login
hf auth whoami
export REPO=Ruixiang/PhysBooth
export PACK=/root/autodl-tmp/PhysBooth/dist/hf-presets-1.0.0
python - <<'PYTHON'
import hashlib, os
from pathlib import Path
from huggingface_hub import HfApi

root = Path(os.environ["PACK"])
repo = os.environ["REPO"]
api = HfApi()
info = api.repo_info(repo_id=repo, repo_type="dataset")
if not info.private:
    raise SystemExit("Expected a private dataset. No files uploaded.")
paths = ["README.md", "SHA256SUMS.presets"]
for line in (root / paths[1]).read_text().splitlines():
    digest, name = line.split("  ", 1)
    file = root / name
    if (file.parent not in [root / d for d in ("poses", "props", "anchors")]
            or not name.endswith((".json", ".json.gz"))
            or hashlib.sha256(file.read_bytes()).hexdigest() != digest):
        raise SystemExit(f"Invalid file: {name}")
    paths.append(name)
if len(set(paths)) != 73 or any((root / f).resolve() != root / f for f in paths):
    raise SystemExit("Unexpected files or symlinks")
commit = api.upload_folder(
    repo_id=repo, repo_type="dataset", folder_path=root, allow_patterns=paths,
    parent_commit=info.sha,
    commit_message="Add PhysBooth shot presets, props and scene anchors",
)
print(commit.oid)
PYTHON
```

## 4 · 下载复核和开放条件

在相同终端中执行，按提示粘贴上一步的提交号。

```bash
export CHECK=$(mktemp -d /root/autodl-tmp/.cache/tmp/physbooth-hf-check-XXXXXXXX)
read -r -p 'HF commit SHA > ' REV
export REV
python - <<'PYTHON'
import os
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id=os.environ["REPO"], repo_type="dataset", revision=os.environ["REV"],
    local_dir=os.environ["CHECK"],
    allow_patterns=["README.md", "SHA256SUMS.presets", "props/*", "poses/*", "anchors/*"],
)
PYTHON
cmp "$PACK/SHA256SUMS.presets" "$CHECK/SHA256SUMS.presets"
cmp "$PACK/README.md" "$CHECK/README.md"
(cd "$CHECK" && sha256sum -c SHA256SUMS.presets --quiet)
```

- 在 Files 页面检查没有 `human/`、FBX、角色模型、权重或本地路径。当前预设无法单独渲染，需要匹配的场景和用户本机人物。
- 所有示例都指定 XBot。运行 `python -m physbooth setup` 默认安装 XBot 和 YBot。用户从 [Adobe Mixamo](https://www.mixamo.com/) 自行下载带蒙皮的 FBX，SDK 在本地转换并验证，不将模型上传到 HF。服务器可传 `--source 目录`。Genesis 9 loader coming soon。
- 单独下载角色只解决文件取得问题。[Mixamo 附加条款](https://wwwimages2.adobe.com/content/dam/cc/cn/legal/servicetou/Mixamo-Addl-Terms-zh_CN_20210623.pdf) 与 [Adobe 通用条款第 17 条](https://www.adobe.com/legal/terms.html) 对 AI 训练、测试等有限制。发布前核实道具来源、姿态和绑定数据的授权，明确用户可用范围，更新卡片中待确认的资产条款。
- 场景定版后，将通过审核的场景、清单及碰撞规则合入同一仓库。重新校验改建场景的落位和道具，更新卡片、记录发布提交号，再决定开放时间。
