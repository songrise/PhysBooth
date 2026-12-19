# PhysBooth 独立发布初步方案

设计草案 · 2026-12-13 · 只读调研基线 A3Pose `95fc64483ad645759b6fb3c3671c56014deb90f0`。以下记录最初的设计与迁移目标。已落地的 v0.1 接口、运行方式和限制见 [README](../README.md)。本地资产通过文件级软链接接入，安装包不包含这些资产。

## 1. 第三方用户要能完成什么

研究者在自己的 Python 进程中启动一个拍摄会话，用任意算法决定下一步。环境负责执行动作、约束、测量和成像。规则脚本、搜索算法、人工调试器和多模态模型使用同一套动作。用户可以反复修改同一状态，保存分支，回退后拍另一张。首次运行不需要 A3Pose、商用角色、模型密钥或网络服务。

建议一个代码仓，分发轻量 Python SDK 和匹配版本的本地运行时。场景、角色和可选模型分别安装。第一版面向 Linux、固定一个验证过的 Blender 4.5 LTS 补丁版本，先以现有 4.5.8 为兼容基线。SDK 不导入 `bpy`、Torch 或模型服务。Blender 由用户安装或显式配置。CPU 跑通最小演示，兼容机器再启用 Cycles GPU。

| 层 | 职责 | 边界 |
|---|---|---|
| 外部 Planner | 解读意图、生成动作、选择观察、评判与搜索 | 自己决定阶段、预算和保留哪些状态。无需继承 Planner 基类 |
| SDK 与协议 | Python 类型、可导出 JSON Schema、能力协商、会话生命周期 | 同一动作定义支持普通 Python、模型工具调用与其他语言客户端 |
| 运行时 | 加载已登记的资源包、管理工作副本、请求顺序、回滚、轨迹和插件 | 只有受信任的操作者能选择本地路径、载入资产、启用评测 |
| Blender worker | 几何、可见性、执行相机和布光、角色、碰撞与成像 | 一个会话独占一个常驻进程，进程内串行更新 Blender 状态 |
| 可选组件 | 图像提案、姿态恢复、重定向、评估器、任务封装 | 按能力显式启用，不装时基础会话仍可用 |

核心不依赖 Photographic SG、Judge、frontier、三阶段调度、提示词、模型供应商、论文任务或既有 run 文件布局。现有 A3Pose 继续独立运行。将来若要回放其数据，在新仓写单向导入器，只接受声明式动作和经过验证的输入。

## 2. 代码调研与迁移边界

以下路径相对研究仓库。迁移时从固定快照按清单复制有权发布的模块并记录来源。在新仓内改造，禁止跨仓 import、软链接、依赖本机路径或复制整个 Git 历史。

| 现有实现 | 适合保留 | 需要在新仓拆开的依赖 |
|---|---|---|
| `script/blender_backend.py`、`blender_service_bootstrap.py`、`blender_resources.py` | 常驻进程、工作副本、超时和关闭语义，CPU 线程与设备选择 | 现有 `/execute` 接收脚本并执行 `exec(compile(...))`。移除脚本入口，worker 只接受版本化操作，初版用私有本地 IPC |
| `script/manual_session.py`、`manual_debug_runtime.py` | 已有 31 个动作白名单、批量校验、预览和失败恢复 | 依赖已有场景或导出、`orch_helpers.validate_plan`，且每次编辑保存完整文件。抽出纯动作校验与会话语义，支持空场景入场 |
| `blender_script/photographer_api.py`、`composer.py`、`scene_state.py` | 相机、语义主体定位、测光、灯具及场景状态 | API 还含图像模型调用、射线查询、探针和世界坐标。逐项映射公开动作，输出也单独构造。解除 `Step_N`、lighting seed 和隐式阶段切换 |
| `camera_*.py`、`flash_metering.py`、`lighting_*.py`、`configs/cameras/` | 现有物理相机、光学、AE/AEL、TTL、手持抖动、曝光内运动、Bayer 与 ISP | 将纯数值模块和 Blender 适配区分开，固定配置版本。状态栏由展示端按回执绘制，干净照片单独返回 |
| `script/blender_executor.py`、`script/utils/staging_handler.py` | 角色安装、抓拍、冻结与回退的操作顺序 | 人体实现分散在 `_actor_payload_to_source_lines` 等生成 Python 的函数中。改写为明确的 worker 函数。去除候选选择、轮次目录和 Planner 日志 |
| `blender_script/{actor_state,actor_data,SMPL_tools,contact_*,retargeting,eye_gaze}.py` | 角色身份、隐藏代理、关节限制、碰撞、支撑接触、视线及服装绑定 | 引入角色能力接口，延迟加载需额外安装的 SMPL-X 和 Rokoko。相机与语义灯具依赖的头、手等锚点也要从接口取 |
| `placement_guidance.py`、`staging_camera.py`、`script/lifting/`、`remote/lifting_*.py` | 2D 标记、辅助视角投影、标定及 lifting 输入输出 | 现有 SMPLest-X 在另一仓库运行。提供可替换的 provider，按 view ID 与标定版本绑定。移除 run 目录、隐式服务地址和模型密钥 |
| `config.py`、`camera_naming.py`、`script/execution_contract.py`、`script/delta_assets.py` | 单位、轨道运动方向、测光 UV 校验、动作批次边界、纹理依赖校验 | 路径和资源根显式注入。替换短模块名及 `sys.path` 注入。仅迁移必要逻辑，排除认证缓存、`paths.env` 和历史图像 |

一个容易忽视的差异是当前生成器先按配置处理碰撞，再向着装人物传递姿态，随后对 SMPL 代理做解剖修正，最后可选接触拟合。已冻结的着装角色不会自动继承随后发生的代理关节修正。迁移时分别比较代理和可见角色，保留原行为做对照。若调整顺序，另立版本并重新验证。

## 3. 交互协议和权限

客户端持有一个会话。reset 从指定场景恢复初始摄影状态。observe 取得取景画面和实际相机读数。apply 执行动作并返回回执。step 将一组动作与末尾的一次观察合并。相机物理测光和预闪可能另需采样。shoot 输出无标记照片。save_state 和 restore_state 以不透明句柄管理分支。close 只关闭自己拥有的进程。调用失败时，已确认失败的批次恢复到之前的状态，通信结果不确定时禁止自动重放。

规划者只接收照片、曝光读数、动作结果和经筛选的相机设置。调试与研究工具由宿主独立启用，未来可读取深度、法线、分割、人体真值、碰撞与平衡。不得把任意 Python、文件读写、底层场景对象和静态灯光编辑作为普通动作发布。本机 Python SDK 是可信宿主接口，运行不可信策略还需要进程和文件系统隔离。

## 4. 人体输入

- 自然语言加画面标记，由可选提案服务生成 2D 参考。
- 已有参考图交给可替换的 lifting 服务，绑定来源视角和相机标定。参考图不混入生成的照片。
- 直接提供姿态，由已安装的人体适配器实现。明确区分关节坐标约定、目标 rig 局部旋转和 SMPL-X 参数，避免把一种输入悄悄当成另一种。

匿名观测和动作协议与上面的输入方式独立。图像生成、lifting 和重定向服务缺失时必须明确报错，禁止隐式调用外部模型。

## 5. 资产与发布

开发机在 assets-local 使用逐文件软链接，原始资产只读。所有 Blender 修改、临时文件和快照局限于私有会话目录。[当前清单](scene-inventory.csv)收录 50 个场景，包括原论文附录中的场景和 16 个扩展场景。46 个场景有同名碰撞规则，另外四个的配置显式留空。历史任务里个别规则指向别的场景，故按场景自身清单加载。目录存在不代表许可已经确认，授权核对单独安排。代码仓不追踪任何本地链接、密钥、角色、权重、实验记录或渲染结果。

## 6. 里程碑

| 阶段 | 交付 | 验收 |
|---|---|---|
| P0 | 版本化消息、单位和能力 | 不依赖具体 Planner |
| P1 | Blender 后端、场景管理 | 独立启动，支持无人空镜 |
| P2 | 相机、照明与测光 | 校验 AE、曝光、闪光和快门运动，与原始实现做数值对照 |
| P3 | 本地角色与姿态 | 人物可控，人体锚点能用于对焦和布光。后续验证完整 SMPL-X 到着装角色的重定向与接触约束 |
| P4 | 可选 provider | 能从自然语言或 2D 引导进入姿态流程 |
| P5 | 状态、分支、回放 | 同一状态可反复拍摄，失败无隐式重试 |
| P6 | 文档、安装、第三方示例 | 新进程不引入 A3Pose 源码或模型凭据 |

v0.1 优先在一个本地会话中打通拍摄闭环。以实际 README 和验证记录界定版本能力。远程多租户、强化学习封装、图形界面、全量评测及资产公开发行随后单独设计。

## 7. 参考

[Habitat-Lab](https://github.com/facebookresearch/habitat-lab) 将任务层与 [Habitat-Sim](https://github.com/facebookresearch/habitat-sim) 分开。[AI2-THOR](https://ai2thor.allenai.org/ithor/documentation/environment-state/) 提供动作和事件的交互范式。[BlenderProc](https://github.com/DLR-RM/BlenderProc) 展示了在 Blender Python 内执行渲染工具的方式。PhysBooth 保留普通 Python 客户端和独立的 Blender 进程。
