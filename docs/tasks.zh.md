# PhysBooth 0.2.4 任务与器材配置

宿主选择场景、人物、器材、初始状态和任务。Planner 读取当前可用动作，在这些约束内选择下一步。默认任务是 `joint`。已有脚本不传 `equipment` 时仍可用不同 ID 动态创建灯具。

## 从现有状态开始

```python
from physbooth import PhysBooth, Task

with PhysBooth.from_config("examples/single_light.yaml") as host:
    obs = host.reset()
    planner = host.planner
    print(planner.available_actions())
    print(planner.action_schemas()["set_light"])
    planner.lighting.set_light("key", azimuth=30, energy=40)

    host.set_task(Task(controllable=["lighting.power"]))
    planner.lighting.set_light("key", energy=25)
    planner.shoot().image.save("portrait.jpg", quality=95)
```

[单灯实验配置](../examples/single_light.yaml)先部署一盏 100 W 以内的面光源，然后只允许调整位置和功率。上例第二阶段进一步固定位置。任务切换保留当前人物、构图和已部署灯具。

- `initial_placement="deferred"` 是默认值。重置时加载人物资产，首帧为空场景。首次成功执行 `set_pose` 或 `stage` 后人物才入场。提供 SMPL-X 平移量或 `target_uv` 时直接使用该位置。只提供局部姿态或朝向时，此时才尝试默认站位。首次布置失败或恢复到空场景检查点时，人物仍然隐藏。
- 如果任务固定了 `actor.placement`，需要开场就有人物时请指定 `initial_placement="standing"`，或在 `initial_state` 里先执行 `set_pose`。人物入场前不提供依赖人体锚点的操作，入场或恢复检查点后应重新查询 `planner.action_schemas()`。指定 `actor=None` 时整个会话都没有人物。
- `initial_state` 接受有序动作列表，也可以传入带 `actions` 字段的字典或 YAML、JSON 文件。初始化动作受器材与模拟器限制，执行后才启用任务权限。此接口不直接导入 A3Pose 历史运行目录或任意 Blender 快照。
- `host.set_task(...)` 由宿主调用。传给外部算法的 `host.planner` 不提供切换、重置和关闭接口。双方在同一 Python 进程里时仍然需要信任运行的 Python 代码。对外部模型只转发动作描述和观察。
- `planner.action_schemas()` 返回当前任务、器材、人物及已部署设备允许的工具和参数。设备部署或移除后可重新查询。包级 `physbooth.action_schemas()` 是全部动作的目录，不能用于推断当前权限。
- `host.equipment.inventory()` 返回可携带的设备清单，动态模式返回 `None`。`planner.deployed_devices` 返回已部署设备与开关状态。

## 任务预设

| 任务名 | Planner 可控制 | 自动行为 |
|---|---|---|
| `staging_only` | 人物落位、身体、手部及视线 | 对焦和快门 |
| `pose_only` | 身体和手部关节，固定人物根位置和朝向 | 对焦和快门 |
| `composition_only` | 机位、朝向、焦距 | 对焦和快门 |
| `viewpoint_only` | 机位和朝向 | 对焦和快门 |
| `exposure_only` | 曝光参数及测光控制 | 取决于曝光模式 |
| `camera_only` | 构图、对焦、曝光、白平衡和曝光期间的镜头运动 | 取决于相机设置 |
| `lighting_only` | 离机灯、反光板与黑旗 | 固定当前曝光和焦点 |
| `lighting_exposure` | 离机设备、曝光、白平衡、机顶闪光及曝光运动 | 取决于曝光模式 |
| `available_light` | 人物、相机、曝光、白平衡及曝光运动 | 进入时要求关闭便携设备和闪光灯 |
| `joint` | 当前器材和人物支持的全部动作 | 取决于相机设置 |

在允许完整人物控制的任务里，`actor.set_pose(pose, support="auto")` 和可选的 `actor.stage(..., support="seated")` 共用[支撑接触逻辑](staging.md#visual-support-fitting)。默认根据 SMPL-X 姿势和附近表面判断，也可指定 `standing`、`seated` 或 `none`。坐姿在水平半径 20 cm、上下各 30 cm 的范围内搜索座面，检查臀部两侧的覆盖、靠背和小腿空间。整体平移完成后，仅在脚底距离支撑面 5 cm 以内尝试微调。显式坐姿缺少可信座面时保留输入高度，宿主日志记录 `support_not_found`，仍可拍摄。这些调整只改善视觉接触，不评估受力或平衡。

自动快门使用 A 档，自动光圈使用 S 档，自动对焦跟随可用的人脸锚点。自动曝光任务进入时解除先前的曝光锁。固定曝光任务进入时切到 M 档并沿用已实现的曝光。如果从未拍摄且初始处于自动模式，会先测光一次。限制机身可用模式时须给任务保留相应档位。固定人物落位时停用重新贴地，并禁止会移动根位置的碰撞修正。此时改变姿势可能导致悬空，实验可独立评估接触情况。

## 自定义动作权限

```python
task = Task(
    controllable=["camera.position", "camera.orientation"],
    automatic=["camera.focus", "exposure.shutter"],
    default="fixed",
)
```

可用 `Task`、字典或 YAML、JSON 文件。自定义任务的未指定项默认固定。可以对整个域设置 `controllable` 或 `fixed`，也可以分别指定子项。只有对焦、自动快门或自动光圈实现了 `auto`，其中自动快门与自动光圈互斥。`exposure: auto` 是自动快门的简写。

| 域 | 子项 |
|---|---|
| `actor` | `placement`, `pose`, `hands`, `gaze` |
| `camera` | `position`, `orientation`, `focal_length`, `focus` |
| `exposure` | `mode`, `aperture`, `shutter`, `iso`, `metering`, `compensation` |
| `lighting` | `deployment`, `placement`, `power`, `temperature`, `modifiers` |
| `flash` | `power`, `sync`, `ttl` |
| `motion` | `zoom`, `pan`, `tilt`, `roll` |

`orbit` 同时需要机位和朝向权限，`dolly_zoom` 需要机位和焦距权限。手指关节受 `hands` 控制，腕部属于身体姿态。视线控制需要兼容的 G9 角色。锁定曝光时仍可通过 `meter_uv` 或 `meter_human` 读取诊断值，禁止调整或锁定曝光。固定的是相机与设备设置。已有 TTL 仍依照当前画面计算闪光量，需恒定能量的对照实验应在初始化时关闭 TTL。

## 器材

实机参考配置为 `sony_a7`（默认）、`sony_a6000`、`canon_r5`、`canon_r7`、`fuji_gfx100s_ii`、`sony_rx100_vii` 和 `apple_iphone_11`。索尼黑卡、富士中画幅、两款佳能机身及 `sony_a7` 默认使用 MULTI，其他机身默认使用 SPOT。佳能默认配 RF 24–70 mm，可通过 `Equipment(camera="canon_r5", lens="rf_50_f12")` 选用 RF 定焦镜头。富士默认配 `gf_55_f17`，也可选 `gf_23_f4`、`gf_80_f17` 或 `gf_110_f2`。四支均为定焦。黑卡使用内置镜头 `rx100_9_72`，物理焦距 9–72 mm，最大光圈随变焦从 f/2.8 逐档收至 f/4.5。G、E 与 RF 卡口的镜头不能互换。若希望全画幅从点测光开始且允许切换到 MULTI，可用 `Equipment(camera={"body": "sony_a7", "metering": ["spot", "multi"]})`。

`Equipment(camera="oracle")` 默认同时选择理想机身与镜头，使用 MULTI。也可用 `Equipment(camera="oracle", lens="prime_50_f14")` 单独替换机身，或用 `Equipment(camera="sony_a7", lens="oracle")` 单独替换镜头。手机和黑卡仍使用各自的内置镜头。

Oracle 机身采用 36 × 24 mm 的线性传感器，保留曝光和 ISO 增益，省去传感器噪声、满阱饱和及 ADC 量化。默认 ISP 保留 Bayer 采样、白平衡和色调映射，显示输出仍可能截断。Oracle 镜头支持 1–2000 mm、f/0.1–128，保留透视和几何景深，省去像差、衍射、暗角和散射。滤镜、手持抖动与运动模糊仍由各自的配置控制。

可选预设为 `smartphone`、`street`、`tourist`、`portrait`、`studio` 和 `a3pose_original`。`smartphone` 是使用 `apple_iphone_11` 机身的器材套装。显式配置器材且省略便携设备时，便携设备清单为空。机顶闪光灯独立于便携灯组，可用 `flash: false` 禁用。

- 相机支持 `body`、`modes`、`iso`、`shutter_speeds`、`metering` 和 `initial`。ISO 可列举具体值，或设置 `min`、`max` 和 `step_ev`。快门使用字符串列表，顺序从快到慢。自动曝光允许在该列表的端点之间连续选择。测光可列出 `spot` 和 `multi`，首项决定自动测光方式。
- 镜头用 `focal_length_mm` 和 `aperture` 指定单值或上下限。固定焦距时禁止变焦、滑动变焦和曝光变焦。限制只能在当前模拟器支持的范围内收窄。
- 便携灯用唯一 ID 指定 `area`、`point` 或 `spot`，支持 `power_w`、`cct_k`，前两类还支持 `size_m`。引擎功率上限为 200 W。反光板和黑旗用 `reflector` 和 `black_flag`，尺寸为宽高二元组。可通过 `surfaces` 限定反光板表面。
- 灯光预设按灯型匹配清单，优先匹配同名设备。设备不足时不提供相应预设。多设备共用工具的参数范围涵盖候选设备，执行时还会逐台核验功率、色温和尺寸，包括组调光的结果。任一动作越界会使整批回退。

## 手动与单次对焦

任务允许控制 `camera.focus` 时，Planner 可调用以下接口。

```python
p = env.planner
if "focus_uv" in p.action_schemas():
    p.camera.set_focus_distance(2.5)       # 沿光轴的距离，单位为米
    result = p.camera.focus_uv((0.35, 0.42))
    obs = p.observe()
    p.camera.set_auto_focus(True)          # 恢复 AF-C
```

两种调整成功后都进入 MF。移动或变焦时保持相对于相机的对焦距离。UV 与点测光一致，坐标范围为 [0, 1]，原点在画面左下角，不含状态栏。JSON 动作参数分别为 `distance_m` 和 `uv_point`。未命中或无法可靠定位时保留原有模式和距离，摄影反馈返回 `applied=False` 和 `reason="target_unavailable"`。对焦不改变测光参考或 AEL。

`camera_only`、`joint` 和 `available_light` 默认允许手动对焦。`composition_only` 保持自动对焦。如需在构图时开放手动对焦，可用 `Task(controllable=["camera"], automatic=["exposure.shutter"])`。

各镜头的最近对焦距离由模拟器内部限制。目标太近时，AF-C 持续跟踪，手动距离和 UV 对焦则进入 MF 并停在近端。受限时相机读数包含 `focus_limited=True`，`focus_distance` 为 `None`。这与 UV 未命中时原样保留对焦状态不同。

全画幅和 APS-C 可在初始化时通过 `Equipment(lens="prime_85_f14")` 选择[镜头型号](reference/equipment.md#lens-profiles)。各镜头自动模拟轻微暗角，收小光圈可减弱边缘失光。点测光、MULTI 和 TTL 预闪均考虑该效果。

## 白平衡

白平衡按独立权限 `isp.white_balance` 控制。默认手动 6500 K 保留原有相机增益。可在初始化时指定色温，或传入 `{"mode": "auto"}` 逐张自动估计。

```python
from physbooth import Equipment, PhysBooth

kit = Equipment(camera={"initial": {"white_balance": {"kelvin": 4500}}})
with PhysBooth(equipment=kit, task="lighting_exposure") as env:
    env.reset()
    p = env.planner
    if "set_white_balance" in p.action_schemas():
        print(p.capabilities["camera"]["white_balance"])
        p.camera.set_white_balance(kelvin=4200)
        fixed = p.observe()
        p.camera.set_white_balance(mode="auto")
        print(p.observe().camera["white_balance"])
```

手动色温为 2500–10000 K 的整数。同一场景下数值越大，图像越暖。自动模式从当前 Bayer 读数近似估计整体色温，单一主色可能影响估计。可用采样不足时回退至 6500 K 并返回 `fallback=True`。关闭 ISP 时不提供该能力，初始化时显式指定白平衡会报错。若实验需要锁定色温，请用手动初值并禁止此动作。禁用动作本身不会停止已经开启的自动白平衡。

## 相机模拟开关

宿主在创建会话时设置 `simulation`。可传 `SimulationConfig`、字典或配置文件路径。也可用 `PhysBooth.from_config("examples/simulation.yaml")` 读取[完整示例](../examples/simulation.yaml)。

```python
from physbooth import PhysBooth, SimulationConfig

with PhysBooth(simulation=SimulationConfig(isp=False)) as host:
    preview = host.reset()
    print(host.simulation)
```

- `isp=False` 关闭 Bayer 采样、去马赛克、白平衡、颜色矩阵、空间降噪和锐化。改为每像素独立读取三个通道，仍保留传感器读出和基础色调曲线。
- `noise=False` 关闭光子散粒噪声和读出噪声。仍会发生满阱饱和与 ADC 量化，Cycles 采样噪声也可能存在。
- `sensor=False` 自动关闭噪声和 ISP，跳过电子读出及传感器色调曲线。积分后的线性 RGB 直接应用光圈、快门与 ISO 对应的增益，输出标准 sRGB。显示端仍会截断超范围值。显式搭配 `noise=True` 或 `isp=True` 会报错。
- `handheld_blur` 控制手持抖动，默认开启。`motion_blur` 控制场景自身的动画模糊，默认关闭。主动变焦、旋转曝光继续由任务动作控制。
- 默认启用传感器、噪声和 ISP。配置随会话固定，适用于预览和成片，切换任务、回退快照均保留。Planner 没有修改这些开关的动作。

## 观测与用量统计

`photographic` 返回 RGB、相机读数、测光与执行反馈。`rgb_only` 只在观察中保留 RGB，禁用显式测光，工具列表、用量统计和失败信号仍然可用。

外部 Planner 或评测脚本决定何时停止、保留多少快照。`planner.usage` 和 `planner.task_usage` 分别返回会话和当前任务的统计快照，修改返回值不会影响模拟器。切换任务后，两个统计中的 `checkpoints` 都表示整个会话仍持有的快照数。

| 字段 | 计数规则 |
|---|---|
| `steps` | 每次成功的非空 `apply` 或 `step` 计一步，单次最多 128 个动作 |
| `captures` | 包含 `reset` 返回的首张观察、`observe`、`step` 的预览与 `shoot` |
| `metering_queries` | 每个显式测光动作计一次，自动测光不计 |
| `checkpoints` | 同时持有的快照数，释放后减一 |

相机移动时，后端沿路径连续检测半径为 10 cm 的球体。纯体积光的边界和被排除的装饰物不会阻挡相机，人物、实体墙和指定的房间边界仍会限制移动。平移碰到障碍时可以沿表面滑动。`orbit` 沿圆弧检测，遇阻即停，相机只转过实际完成的角度，保持环绕中心在画面中的位置。

如果环绕提前停止或实际终点偏离目标至少 0.1 mm，`photographic` 在对应动作的回执中加上 `"movement_limited": true`。正常移动省略该字段。`rgb_only` 不返回动作回执。

仅宿主端的 `env.usage` 和 `env.task_usage` 包含 `camera_travel_m`，按每个动作前后机位的直线距离累计。宿主的 `physbooth.camera` 日志和 Recorder 成功事件的 `camera_movements` 记录每次移动的请求距离、实际位移和终点偏差（米）。环绕和沿墙滑移也按起终点直线距离计算。批内动作索引从 0 开始。

恢复快照保留累计用量。切换任务后旧快照仅可释放，避免通过旧快照改变本任务已固定的状态。启动新会话时重置计数。若某次执行失败，检查 `SimulationError.rolled_back` 确认是否已回退。

从 0.1.3 开始，移除 `Budget` 导入，将 `PhysBooth`、`Task` 和 YAML 中的 `budget` 移到外部实验配置。旧字段会报错，避免实验在丢失限制的情况下继续运行。

下面的外部循环最多规划 30 轮、拍摄 40 次、保留 10 个快照。`propose` 由调用方实现，返回动作列表和是否保留这一步的标志。初始观察计入拍摄次数，最后留一次拍摄成片。

```python
def run_experiment(host, propose):
    obs = host.reset()
    planner = host.planner
    saved = []
    try:
        for _ in range(30):
            if planner.usage["captures"] >= 39:
                break
            actions, keep = propose(obs, planner.action_schemas())
            if not actions:
                break
            obs = planner.step(actions)
            if keep and len(saved) < 10:
                saved.append(planner.save_state())
        return planner.shoot()
    finally:
        for handle in saved:
            planner.release_state(handle)
```
