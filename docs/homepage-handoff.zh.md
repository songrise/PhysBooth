# PhysBooth 首页改版交接

2026-12-17 · 基于 `f530d657` · 面向网站设计、前端与演示素材制作

本轮交付是首页设计方向。下面的英文文案、镜头选择和交互细节均为候选，尚未改动线上页面。下一步先做首屏和一组可操作的摄影对照，确认视觉方向后再铺开全页。

## 访客应该记住什么

PhysBooth 让研究者把自己的 Agent 接入一个可控的摄影环境。Agent 从取景器和测光读数获得反馈，能指导人物、改变构图、布光并控制成像。首页要让访客亲眼看见一个摄影决策如何改变一张照片，然后知道怎样用 Python 复现它。

- 首页讲环境能力。BeforeTheShutter 作为使用 PhysBooth 的外部 Planner 出场。将模型决策、环境执行和最终照片分别标清。
- 首页展示 **50 个场景**，含 16 个扩展场景。公开排行榜和训练数据留到有实物时再展示。
- 保留 Home、Scene、Guides、Docs 四个入口。首页承担展示，完整教程、参数表与调用约束继续留在 Guides 和 Docs。

## 视觉参考

参考 [EZCAM 首页](https://openfly.art/) 的阅读顺序。首屏用影像与一句话解释研究问题，随后用可操作的证据建立理解，最后展开技术细节。重点借鉴拖动对照、同步展示和短标题。采用 PhysBooth 自己的摄影素材、版式与品牌，不复制对方的代码、文案或资产。

建议首页使用深色背景、大幅摄影画面、少量暖色强调。沿用现有字体，让照片的明暗与色彩成为视觉重点。每屏只讲一件事情。滚动进入时可轻微转场，保留自然滚动、暂停和手动切换。深色样式限制在首页，避免影响长文档阅读。

## 建议页面顺序

| 顺序 | 候选英文标题 | 访客看到或做到什么 |
| --- | --- | --- |
| 01 | **Build agents that photograph.** | 同一次拍摄从空场、人物落位、取景、布光到成片。首屏直接提供 Explore scenes 和 Get started。 |
| 02 | **One scene. Four decisions.** | 访客自行切换人物、构图、灯光和曝光，比较每次干预的效果。随后展示一次 Agent 回放。 |
| 03 | **Beyond viewpoint selection.** | 在看过实拍模拟效果后，用简短表格说明各研究环境能控制什么。 |
| 04 | **Explore 50 scenes.** | 以少量代表图进入现有全景浏览器。支持的场景展示昼夜切换和不同起始机位。 |
| 05 | **From light to photograph.** | 用测光、快门、噪声、闪光同步和传感器处理示例解释画面为何改变。 |
| 06 | **Bring your own planner.** | 展示一个短小可运行的 SDK 例子及对应成片，进入 Quick start、Task presets 和 API reference。 |

首屏副标题候选 *A physically grounded simulator for photography agents.* 主按钮接 `#scene` 和 `#docs`。仓库公开前检查 GitHub 按钮对未登录访客是否有效。

### 首屏和第一组交互怎么做

**先用 Record Shop 钢琴角做低成本样稿。** [现有图片](../../PhysBooth-website/assets/record/)中的四个控制位为人物 1、构图 2、主灯 4、曝光 8。按启用项求和得到文件编号。优先把下列五帧做成可暂停、可回退的演示。

| 帧 | 文件 | 画面变化 |
| --- | --- | --- |
| Start | [0.jpg](../../PhysBooth-website/assets/record/0.jpg) | 人物已站在地毯上，保持初始机位 |
| Stage | [1.jpg](../../PhysBooth-website/assets/record/1.jpg) | 坐上琴凳，做弹琴动作 |
| Frame | [3.jpg](../../PhysBooth-website/assets/record/3.jpg) | 从 32 mm 切到为坐姿调整的 47 mm 构图 |
| Light | [7.jpg](../../PhysBooth-website/assets/record/7.jpg) | 增加主灯 |
| Expose | [15.jpg](../../PhysBooth-website/assets/record/15.jpg) | 曝光提高一档 |

保持四个独立开关，允许访客在任意状态下只切换一项。可同步显示当前任务权限示例，说明「允许哪些操作」和「这张图执行了哪些操作」的区别。现有图是预渲染的教学组合，不能标为 Agent 实际决策轨迹。

**正式首屏另备一套高分辨率连续素材。** 现有 0 号图已有人物，不能用作空场。选择同一个场景、人物与拍摄过程，保存干净帧、取景器帧和动作记录。以成片作为静态封面，视频静音、可暂停；慢网、播放受阻或减少动态效果时直接展示封面。不要把不同运行的最佳结果串成一次成功拍摄。

**真实 Replay 作为第二阶段。** 选一条可公开的实际轨迹，时间轴联动取景器、已执行动作、相机读数和最终照片。若展示回退，明确标出恢复的 checkpoint。浏览器播放导出的记录，隐藏内部坐标、密钥、机器路径与私有日志。没有合适轨迹时保留教学演示即可。

## 素材复用与缺口

| 内容 | 现有基础 | 建议处理 |
| --- | --- | --- |
| 摄影参数 | [相机素材](../../PhysBooth-website/assets/camera/)与 Record Shop 的 16、17 号图 | 保留已有分隔滑块。展示光圈、快门、ISO 的离散样例，标明实际联动的参数。光圈对照为 55 mm、无人物。 |
| 运动与噪声 | Hong Kong 车流、Amusement Park 售票亭 | 两组同时改变快门和 ISO。分别说明场景运动及噪声设置，避免标为单独改变 ISO 的实验。 |
| 创意曝光 | Boutique Street 的 `burst-clean`、`burst-zoom`、`burst-flash` 三张图 | 按固定 35 mm、26→35 mm、相同变焦加后帘闪光依次展示。后两帧可单独看闪光效果。当前素材为临时小图。 |
| 互动布光 | [灯具示例](../../PhysBooth-website/assets/reference/lighting/)与已有照度对照 | 首版展示现有灯位或预设。连续拖动灯位需补拍固定机位、姿势、曝光下的一组角度。切换到最近的实际采样角度并显示角度值。 |
| 场景与文档 | [全景目录](https://physbooth-pano.songrise.workers.dev/panoramas/index.json)、取景器手册、任务与动作参考 | 首页只加载封面，进入浏览器后再加载全景。场景数和可用机位从目录核对。 |

预渲染交互可标注 *Pre-rendered in PhysBooth. Select a setting to compare captures.* 保留[网站说明](../../PhysBooth-website/README.md)中的实验条件、照度采样和裁切依据。更换场景、灯光或机位后重新核对读数。首页展示的研究诊断图与 Planner 实际可见的输入应有明确区分。

## 同类环境比较

**建议放在交互演示之后。** 小标题候选 *What can a photography agent control?* 对比公开接口与研究目标，不做综合评分或优劣排名。以下是编辑底稿，列名可链接到对应文献。

| 维度 | [EZCAM-Bench](https://arxiv.org/abs/2611.40699) | [VPhotoBench / PhotoFlow](https://github.com/Visionary-Laboratory/PhotoFlow) | [PhysBooth](../README.md) |
| --- | --- | --- | --- |
| 研究任务 | 从连续相机运动中寻找更好的视角 | 按语言意图搜索可执行相机配置 | 在任务权限下联合或分别控制人物、相机与灯光 |
| 环境 | 49 个 3DGS 场景 | 47 个 Blender 场景，141 项任务 | 50 个 Blender 场景，Cycles 渲染 |
| 代表性能力 | 六自由度闭环控制、连续路径碰撞检查、统一步数预算 | 机位、注视目标、焦距、光圈、画幅比例 | 人物摆姿、主动测光、摄影布光、闪光同步、曝光期间的运动与传感器模拟 |

发布前核对 [EZCAM 仓库](https://github.com/SHAILAB-IPEC/EZCAM)、[PhotoFlow 论文](https://arxiv.org/abs/2605.23771)、本地 SDK 版本与实际权限，记录核对日期。EZCAM 的真实无人机迁移属于策略实验，和基准内置功能分开描述。区分 VPhotoBench 的任务定义与 PhotoFlow 的搜索参数。

若再扩成逐项对照，候选行包括机位、焦距与景深、人物、主动测光、布光、闪光、曝光运动、传感器与 ISP、动作与观测权限。逐格保留来源，未查明的写 *Not documented* 或删去该行。不要从渲染器的底层能力推断 Agent 能调用，也不要用空白或叉号暗示竞品缺失功能。未经同条件实测不展示速度排名。

英文表注候选 *Each environment serves a different research goal. This table summarizes documented controls available to agents in the cited versions.*

## 开发入口与验收

- [首页结构](../../PhysBooth-website/index.html)的 `#home`、[首页样式](../../PhysBooth-website/site.css)、[交互与路由](../../PhysBooth-website/site.js) 是主要改动点。原章节锚点为 `#environment`、`#controls`、`#illuminance`、`#camera`、`#scenes`、`#session`。调整顺序时同步章节导航，保留旧链接可达。注意 `#scenes` 为首页章节，`#scene` 为全景浏览器。
- 静态站点，无构建步骤。沿用相对路径与 URL hash，兼容 GitHub Pages 子路径。保留生成文档区块，修改 API 参考时走[文档生成流程](templates/README.md)。
- 从仓库根目录预览。若 6896 已由开发站占用，直接访问[当前首页](http://127.0.0.1:6896/#home)。

```sh
python -m http.server 6896 --bind 127.0.0.1 --directory ../PhysBooth-website
```

**建议交付顺序**

1. 首屏静态封面与 Record Shop 可交互样稿。先看桌面和手机两种布局，确认从落位到成片的变化清晰可读。
2. 接入已有场景、相机、布光和 SDK 示例，补齐已核实的中性对比表。检查 `#scene`、`#guides`、`#docs`、`#ref-session`、`#tasks`、`#api` 及浏览器前进后退。
3. 有可发布素材后再替换首屏视频、加入真实回放和多角度灯位。验收键盘操作、触屏、减少动态效果、窄屏表格及慢网静态回退。发布前检查人物、场景和示例画面的再分发权限。

首轮最重要的验收问题是，首次访问的研究者能否在一屏内说清 PhysBooth 提供什么，再通过一次操作看到其摄影后果，并找到复现入口。
