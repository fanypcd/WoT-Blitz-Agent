# 游戏数据来源与 BlitzKit 依赖评估

## 地图动作、事件和动态雾

数据来自 Steam `11.22.0.1379_7407169 release/11.22.0 WOTB_Win7`。诺曼底与矿山各有四个使用单根硬绑定的进场飞机网格。SC2 的启动动作指定实体、时间和重复数，SCG 的 `EVF_HARD_JOINTINDEX` 与批次绑定表必须完整一致，DVAF 按根关节 UID 选择对应的位移、四元数和比例轨道。输出 glTF 动画及 `scenes[0].extras.mapMotions`，记录 clip、持续时间、播放速率、触发延时、重复数和完成复位。重复数 0 表示循环。渲染端直接由时间轴采样，回退到触发前时恢复原静态姿态。地图预览用打开场景的时刻模拟开战。回放开战事件以实际记录的 period 3 为准。

诺曼底坠机的有限动作由 `onBattleStart` 启动。Steam 客户端在 `0xb907c7` 将 `act.event=3` 注册为 Motion Fragment Finish。动作类型 8 和 9 共用 `0xb7bcbe` 分支，经 `0xdc8cb0` 检查并排队切换。反序列化在 `0xb78dc1` 把 `act.stateActivated` 存入描述记录的 +0x0c，在 `0xb78dd9` 把 `act.switchIndex` 存到 +0x28。执行记录的类型和索引分别在 +0x04 和 +0x0c，对应描述记录 +0x20 和 +0x28。输出的目标状态读取 `act.switchIndex`。源动画约 9.700 秒，播放速率 0.8，约开战 12.125 秒切到作者声明的四件残骸网格，保留其贴图、光照图与 UV。 `mapVisibility` 通过 `node, at, before, after` 记录开战相对时间和两侧状态。地面扬尘和碎屑六层在第 11.6 秒启动。包含火星的空爆四层在两个目标上的动作片段结束和第 12.25 秒各触发一次，导出 16 条时间轴记录。DAVA 启动动作先执行 `Stop(true)` 再执行 `Start()`，更早一组由 `stopAt` 在重触发时切断。两层地面火光在第 13 秒启动。这些记录均包含 `startEvent: "battleStart"`。回放的起始状态始终可从时间轴重新求出。重开事件与缺少开战记录的回放没有可靠的触发时基。

同一 SC2动作结构也用于独立骨骼动作和静态场景切换。诺曼底的两架额外飞机各以 0.25 倍速单次播放约 9.7 秒的 DVAF 轨道，播放完成回到首帧。矿山的矿塔在开战 3 秒由完好切到作者指定的两个残骸批次，邻接倒塌网格在第 3.2 秒以 5 倍速单次播放约 15.042 秒的轨道。荷兰的风车在 3.6 秒由完好网格切换到两个破损批次。静态和带骨架的分支均核对全部作者网格批次，分支缺失或骨骼无法绑定时保留初始状态。

荒原 `26_holmeisk_hk/blitz/dynamic_fog.yaml` 声明 `fogStart` 和 `fogEnd`。客户端 `DynamicPropertySystem` 在 `0x19eb48f–0x19eb4b9` 用 420 减战斗剩余秒数，在 `0x19eb51c–0x19eb5d4` 按下一键的 delay 线性推进。导出 `dynamicFog`，累加得到每个绝对键时间。消费端核对 `VERTEX_FOG`、`FOG_LINEAR` 以及逐图颜色和限制，采用 `vp-fog-math.slh` 中的视空间欧氏距离和雾上限。未到开战时沿用地图静态雾参数。当前支持地形、常规布景、光照图、树和草。DAVA 材质键在粒子图层的 `enableFog` 关闭时屏蔽继承的全局顶点雾。导出将该布尔值记录为 `mapFog`。荒原候选的 46 层进场粒子均关闭此开关。渲染器对启用动态雾的粒子按实际混合方式合成，保留全透明像素。荒原无水体材质，半空间和大气分支暂不接入。

荷兰八层固定发光的线性透明度和颜色键保留在 glTF，主相机使用 `particle-materials-fp.sl` 的 `depthDifferenceSlope` 深度柔化。贴图和软深度仍各自走原源字段。 `ParticleEffectSystem::GenerateParticle` 先加发射器局部偏移，再应用保持长度的变换。现对同类发射器都按该顺序处理，影响梅德韦德科沃的十层和荷兰发光位置。

诺曼底和矿山的已覆盖一次性速率粒子保留 `birthWindow`。正常停止发射后，已经出生的粒子继续走完各自寿命。回放没有保存客户端全局粒子随机状态，有限窗按可重放的 60 Hz 发射步骤取样。地面扬尘保留原生枢轴和不受外力的速度拉伸，碎屑重力读取 `ovr_prt` 归一化寿命键。矿山共导出 20 个开战速率或固定精灵层。第 2.19 秒的炮口火焰来自 `StartShoot` 动作，保留常量透明度约 0.45、两个朝向位、速度拉伸和原生 Fresnel。DAVA 在每个朝向位内用速度和相机方向替换朝向基底，两个发射项因此覆盖同一四边形并分别贡献加色。Fresnel 使用拉伸后、未归一化的平面叉积。 [DAVA 粒子顶点生成与朝向循环](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Particles/ParticleRenderObject.cpp#L235-L374) [Fresnel 公式](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Particles/ParticleRenderObject.h)诺曼底的火星保留双风力、出生着色、独立尺寸曲线及随当前速度拉伸。DAVA 的 `ApplyWind` 用粒子寿命百分比采样两倍频的 59 × 59 噪声表，按方向、力量、偏置和两个时间步因子推进速度。浏览器按相同方程采样，游戏的粒子内存地址与全局随机种子在回放中缺失，使用确定性的出生索引。寿命色覆盖出生色，独立透明度曲线覆盖出生透明度。

诺曼底空爆的子发射器记录在 `ambientParticles[].nestedSource`。作者的 `Fire_treil` 父层含有阶段速度曲线、各向拖曳、频率风力和寿命简化力。DAVA 在父粒子出生时创建子组，在后续有效帧更新父源的位置与大小，粒子到寿命上限即跳过该帧，留下上一次有效源。烟在自己的出生点脱离父源，火和 Glow 继续读取随动位置，三类均在出生时乘父源尺寸。子发射朝向与场景实体朝向不同时，父粒子按后者推进行进方向。两次触发在两个目标上各有三类子层，共增加 12 条记录。固定 60 Hz 和可复现的出生种子承担回放缺失的客户端帧次与随机状态。

荷兰五个已覆盖网格流图层使用 `ambientMeshParticles`。保留 SCG 网格、原图集矩形、流速、带符号的流图偏移和原 Clamp 采样器。每层按发射窗口、最大寿命和发射率的关系确定所需网格槽，独立计算出生和透明度。候选文件与哈希见 [本地地图候选](data-inventory.md#本地地图候选)。

矿山九艘船和荷兰两艘船的 `State0` 用 SC2 的 Added 动作从场景进场起循环播放五秒 DVAF，保留各实例的世界变换与骨骼绑定。动作记录的 `destructibleId` 是父状态切换器的 SC2 实体 ID。客户端 `0xb90826` 注册事件 11 为 State Activated，船只的地图 LKA 把同一父 ID 连接到各变体的格子和槽位。回放沿用破坏事件解析，以相同 ID 和回放时钟在完整船体与残骸之间切换。摧毁态 `State1` 同样声明从 Added 开始循环五秒，单独读取 `node-Bone002` 轨道。DAVA 的场景注册给有动作组件的实体触发 Added，Steam `0xb011a0–0xb0128d` 切换原有分支的可见性并发布 State Activated，`0xafee10–0xafee55` 按运动状态推进关节。因此残骸从进场时间取样，收到破坏事件后才可见，倒带到事件前恢复完整船体。撞毁粒子由父实体的 State Activated 动作独立启动。矿山含 18 条尘土层，荷兰含两条。它们采用点发射，独立常量速度向量保留原始方向和长度，点原点不受外部发射方向旋转影响。`singleParticle` 在首个可发射更新出生一次，按原曲线计算角度、自转、透明度、尺寸、位移及外力。均匀正缩放且设置不继承比例时按原版保持向量长度。对象未收到破坏事件时尘土保持隐藏。碎片仍依赖运行期 `destroyDirection` 和 `destroySpeed`，Steam `0x162222d` 和 `0x16223a4` 写入这两个外部输入。现有回放解析能确定对象和时间，尚未证实冲击向量和速度的完整来源。 [DAVA 场景动作注册](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Systems/ActionUpdateSystem.cpp)

矿山与荷兰的 `BG_Glow` 使用 Added 动作，延迟来自作者给出的 0 到 5 秒变动范围。循环速率层的第一段由 `startTime/endTime` 决定，之后以 `deltaTime/deltaVariation` 计算停顿、以 `endTime - startTime + loopVariation×rand` 计算发射窗，到 `loopEndTime` 停止出生，已出生粒子保留到寿命结束或效果清理。完整效果在时长过后清理并重启。导出 `layerLoop` 和 `birthWindow`，只接受独立场景启动、会清理重启、无需按局部循环计时计算额外外力的速率层。客户端随机状态缺失，浏览器用 SC2 实体 ID 选定共用启动延迟，使用固定 60 Hz 回放循环中的随机继承参数。 [DAVA 生命周期](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Systems/ParticleEffectSystem.cpp#L523-L550) [DAVA 启动动作](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Components/ActionComponent.cpp)

其余开战粒子仍受具体格式和时序限制。诺曼底和其他地图剩余的带湍流粒子及未匹配的其他子发射器类别，矿山的一部分带外力炮击层，以及荷兰和工厂的其他循环网格、混合材质与条带需要相应模拟。荷兰飞艇在开战第 3 秒从完整模型切入十关节蒙皮，第 3.5 秒以 0.04 倍速播放一次。三个同时导出的风车使用同一套关节绑定和按 UID 匹配 DVAF 轨道的规则。SCG 批次 `targetsData` 为顶点索引映射到骨架的表，glTF 保留层级、逆绑定及逐顶点的硬绑定或软权重。飞艇动作结束声明一个给 `Entity` 的 `stop_motion` 转发。Steam `0xb7bd0e–0xb7bd44` 找不到目标时跳过转发，`0xb7fc20` 对当前实体、直接父级及层级路径查找目标。打包的 `16_holland_hl.sc2` 全树没有字面实体名 `Entity`，飞艇直接父级实际是 `env_hl_airship.sc2`。缺少运行期改名、重定向或者原始战斗的状态切换记录，因此暂未给状态 2 的残骸设置触发。

飞艇的 `MassiveSmoke`、`Noise`、`Glow`、`BigFire`、`Mesh` 和后段爆炸层挂在同一个 `pe.attachementToJoint=node-Bone001`。这批图层需要按每次出生采样挂点，依据 `inheritPosition` 决定是否继续跟随，也含网格流图和时变发射率。七组 `TankExplosionNew*` 有作者延时变化，并有第 40 秒的停止命令，回放缺少客户端的每条随机延时抽样。两条船的场景状态切换和附属动作也未接入。大气雾和半空间雾仍待接入。 [候选文件与校验](data-inventory.md)

## 百变魔术箱

11.22.0 客户端 `EmoBox.sc2` 保留六段 DVAF 动画，其中一段负责盒盖。其余五段由 `ActionComponent` 选择。开战弹出手掌，命中弹出拳套，未击穿或跳弹弹出鸭子，受击弹出旗子，击毁、弹药架击毁或撞毁弹出皇冠。车库按 0.05、3、6 秒先后弹出手掌、鸭子、皇冠，每段时长约 2.517 秒。

导出器以各个 `MotionComponent` 的首帧初始化这套挂件的关节，适用于当前事件没有启动的道具。运行时把客户端停止动作（`repeats: 0`）退回收起姿势。道具网格也跟随各自的启动、停止及单次播放结束时间，仅在本次事件的动作期间绘制。原 `joint.invBindPose` 继续作为蒙皮逆绑定，盒盖按源动作与道具联动。装甲查看器的浏览器门禁逐一验证九种状态的道具互斥，也验证了车库演出顺序和重播。

源 `EmoBox_Spring_mtr` 启用了 `AMBIENT_ATTENUATION_BOX`。导出保留材质参数及蒙皮前的模型局部顶点 `_WOTB_AMBIENT_LOCAL`。WotbTools 按 `pbr-fp.sl` 和 `pbr-lighting.slh` 的盒体公式衰减间接漫反射与间接镜面反射。 [本地资产清单](data-inventory.md)

## 魂引者条带

Steam 11.22.0 的 `0xb0ebc0` 从父发射器记录读出变换，`0xb10320` 按源 `stripeVertexSpawnStep` 距离加入条带节点。`0xb10c50` 更新头部变换，已有节点按各自的寿命和速度保留尾迹。双端淡出读取 `stripeFadeDistanceFromFront` 和 `stripeFadeDistanceFromBack`。查看器保留源贴图、UV 滚动、透视映射、宽度和颜色曲线、LOD 及 `depthDifferenceSlope=4`。与坦克外壳相交的部分按场景深度衰减。

Steam 11.22.0 的 `0xf67458–0xf67547` 把较低的 U 放在相机基向量的正侧，横向滚动量直接加在图集端点上。非零的纵向距离偏移会再叠加一次 V 滚动。顶点颜色按原生 `0xa1abf0` 截断到 8 位后插值。

常驻灵魂由球面父粒子驱动。风力使用客户端的 59×59 双倍频 Perlin 表，保留速度湍流、阻力和含随机目标点的点引力。浏览器以固定 60 Hz 步长和可重现的随机序列模拟。击毁时的 `LampSouls` 在源提灯骨架中找不到 `node-Lamp1:joint1_M`。原生 `0xafc0c6` 到 `0xafc162` 跳过骨骼覆盖，继续使用发射器实体变换。导出器区分源 UID 缺失和已经存在的骨骼未成功导出，后者继续报为缺口。该修改保留击毁变体的源位置和点引力击杀范围。

魂引者车库主体还保留原生场景雾和部分动作目标的诊断。战斗和车库条带使用局部深度软化，源资源中没有找到为这组挂件声明的整屏虚化。 [外观版本和资产清单](data-inventory.md)

## 挂件运行时扩展

火焰鱼叉按 `Flametharpoon.sc2` 保留两层火焰和一层烟。方向位掩码让两层火焰共绘制三个固定方向的平面。渲染端使用客户端的简化外力、世界阻力与重力、横纵尺寸曲线、旋转曲线及按视角变化的透明度。运动使用固定 60 Hz 积分。未显式给定发射角的圆形发射器按完整一圈采样，球形使用客户端的完整方位角。

评级指示器在无联赛分支显示两层主投影，保留 RGBA 顶点色、流图或噪声、遮罩和软深度。投影平面另外四层使用同一帧索引驱动 16 帧颜色、遮罩、噪声及顶点位移图集。位移按客户端顶点着色器沿网格法线计算。Steam 11.22.0 标量求值器 `0x8c92bf` 对编码 3 的中心和随机区间宽度分别做线性插值，然后在中心两侧各半个区间内取样。编码 3 的两个宽度均为零时，结果固定为线性插值的中心。Blitz mau5 受击轮廓和闪电使用这一曲线规则，单粒子层跳过连续发射率的随机变化。联赛分支播放各段位事件触发的剑和盾动作。源场景只在联赛分支提供通用击毁事件，三个需要段位上下文的预览未在无联赛菜单中出现。

超立方体的击毁、弹药架击毁、撞毁均在 0 秒切换到击毁方块，4 秒恢复待机方块和待机动画。同一个客户端动画文件可以同时驱动多个骨架。GLB 按各自的触发时间拆分轨道，共用解码后的源动画。雪人 Tanky 击毁时在第 1.38 秒发射雪花，并在第 2.5 秒恢复带帽子光的待机头部。受击时保留胡萝卜动作和第 1.7 秒开始的发光，第 3.4 秒恢复待机。粒子归属对应 GLB 状态节点，遵循该分支的可见性和各自原始启动时间。魂引者独立提灯的黑环保留三个客户端网格层，每层有两个发射粒子，对应滚动遮罩、流图和软深度。聚宝盆三叶草的 18 个精灵跟随有限的父级发射轨迹。

节日加特林的脚本触发、部分子发射器的随机轨迹、条带、部分网格材质组合与无法解析的骨骼挂点仍留在原始场景档案中。特斯拉炮另有四个以 `vehicle_speed` 调制发射率的闪光层，静止预览还没有运动输入。独立的炮口 `Lightning` 层还依赖瞬态发射率、裁切枢轴和每粒子颜色。逐场景诊断文件记录源场景、导出状态、节点、粒子层和缺失原因。 [本地包清单](data-inventory.md)

`r5` 的重导诊断覆盖全部 75 个场景，零导出错误。19 套挂件提供共 101 个可选状态，当时有 32 个标为部分覆盖。`r7` 接通魂引者条带后有 28 个标为部分覆盖。当前余下 3 个场景的未支持子发射器、3 个场景的未支持网格、1 个网格材质组合及 1 个使用场景雾的条带场景。各项按原因分别计数，场景可以重复出现。本地 `r9` 的逐场景复查仍有 28 个部分状态，记录位于 `release/.expanded-r9-attachment-diagnostics.json`。

## 表情符号灯与魂引者

表情符号灯的 `EmoProjector.sc2` 有两块绑在 `node-anim_rotator` 上的投影。它的图集帧率字段为 1，实际序列帧由 `animSpeedOverLife` 乘数决定。普通命中表情先停在首帧，然后以源曲线推进并再次停住。积分保留同一时刻的双键，包括接近 16 倍速率的跳变。车库展示依次在 0、4、8、12 秒触发表情，每 20 秒开始同一轮。战斗待机只有投影网格，命中等事件才播放约 1.33 秒的骨骼动作。

魂引者的 `set_ghost.sc2` 注册为车库限定，车库主体随 26.8 秒的入场动作播放并按源状态关闭。战斗使用独立的 `set_ghost_lamp.sc2`，击毁时只播放一次 4.02 秒的灯架骨骼动作，并在第 1 秒启动闪光和光晕。源 `pe.startFromTime` 是预模拟时间，灯烟已预热 5 秒、常驻光晕已预热 0.5 秒。灯烟保留横纵两个尺寸曲线和旋转曲线。车库灯芯通过源 SCG 网格绑定灯骨骼，按客户端网格粒子着色器的双相位采样扭曲底图。车库主体的两个 `PermanentGlow2` 源节点同名，`PermanentGlow3` 没有目标。重名和缺失的触发目标保留为覆盖缺口。

此次测试包有 84 个可选状态，46 个仍标为部分覆盖。75 份源场景中记录了 79 个网格层、54 个子发射器层、108 个条带层和 42 个场景脚本组件，其中含质量级别和默认关闭的分支。现有运行时支持精灵、速率粒子及若干网格路径。魂引者仍缺灵魂子发射器、灯尾条带，以及同时使用流图、遮罩滚动和软深度的 `MeshBlackCircle_Once`。独立提灯的 `LampSouls` 指向 `node-Lamp1:joint1_M`，该关节在对应骨骼绑定中无法解析。其它部分覆盖包括节庆加特林的子发射器、直升机的受伤电弧和有条件的场景脚本。 [测试包清单](data-inventory.md)

逐场景重跑导出器，75 个场景均可生成。诊断按场景去重后，有 6 个场景遇到未支持的子发射器，6 个遇到未支持的网格层，1 个遇到未支持的条带，1 个遇到无法解析的骨骼挂点。场景可同时命中多个原因。逐状态结果记录在本地 `release/attachment-emo-ghost-acceptance/.coverage-diagnostics.json`，该文件区分重导诊断与本地包已提供的状态。

## 挂件事件与运动网格

11.22.0（Steam `11.22.0.1379_7407169`）挂件导出器从 SC2 的 `ActionComponent` 识别加入场景、用户事件、状态切换及粒子启停。可选事件根据各部件的原始声明生成。目标的 `->` 按层级逐级解析，短名称必须有唯一匹配。有限的粒子动作携带 `repeatCount`，速率发射层同时携带实际出生时间区间。挂件的发射向量基底在渲染端与实体基底组合，环形和球形冲击波使用源层的径向或水平速度模式。地图使用原有的已组合基底。 [本地数据清单](data-inventory.md)

短时运动网格读取原始 SCG、点发射器的方向和圆锥、逐粒子的寿命与旋转、尺寸曲线，以及世界坐标下的无限范围重力和阻力。粒子轨迹按固定 60 Hz 离线积分，运行时按预览时钟插值。初始随机值采用可复现的种子，旋转顺序和缩放位置来自 11.22.0 客户端的网格粒子矩阵。雪炮命中生成 1 个雪球，MG 08 开火生成 6 个弹壳，聚宝盆每个预览状态生成 10 枚金币。

本地候选含 56 套挂件、145 个 GLB、9,579 个有效配对，其中 16 套给出共 84 个预览状态，47 个状态仍标为部分覆盖。延时状态切换、场景脚本、条带、嵌套发射器、流图及空间外力尚未完整复现。评级指示器的其它联赛分支目前展示相应模型，直升机的受伤预览已有状态入口，节庆加特林烟花仍缺子发射器，MG 08 仍缺炮口网格。原始的 75 个场景及粒子和动画依赖由 `attachments/effects` 清单归档。

## 其余挂件粒子覆盖

11.22.0 的源档案有 56 套挂件、75 个部件场景、151 个粒子组件。逐场景运行粒子与挂载导出后，本地候选 `11.22.0-attachment-fx-recheck` 更新六个部件 GLB。 [挂件数据清单](data-inventory.md)

| 挂件 | 接入的图层或状态 |
| --- | --- |
| 激光炮 | 四个原生定向精灵，含两面激光和两层光晕。保留超过八键的阶跃透明度、同刻跳变及独立尺寸曲线。 |
| Blitz mau5 | 五个静止网格层，含闪电底光、眼睛动画与闪光及口部动画。眼睛动画和遮罩的七帧按同一索引采样。 |
| 雪人 Tanky | 帽子的原生网格及循环亮度曲线。 |
| 魂引者 | 独立提灯通过源 `TankAliveInBattle` 切换动作进入已声明状态，新增三个速率层。 |
| 评级指示器 | 按 `VehicleHasNoLeague` 进入无联赛状态，加载模型与带 33 键透明度曲线的投影。原生图层关闭遮罩和噪声时，附属的 UV 标记不生效。 |
| 聚宝盆 | 三组共六层短时火星，保留出生窗口和长阶跃透明度。位移仍走现有速率粒子近似；源 Drag、Wind、Gravity 组合还待逐帧复现。 |

原始档案还保留未接入的粒子类型和事件。雪炮的翻滚雪球、MG 08 的炮口和弹壳网格、聚宝盆的金币网格需要运动与外力。石像鬼、MG 08、聚宝盆含嵌套发射器。魂引者仍有流图网格、烟雾、条带和事件层，猎人之月的附着烟雾和相机天气依赖流图、重力和点重力。Blitz mau5 的移动闪电和滚动点阵需还原 UV 滚动及采样器，击中状态也另有粒子。直升机、表情符号灯等由伤害事件单次触发，评级指示器的其它联赛状态需相应事件入口。 [源档案及历史覆盖](#全量挂件效果资源)

## 特斯拉炮固定精灵方向

Steam 11.22.0 的 `AppendSimpleParticles` 从 `0xf654d2` 调用基底计算，固定方向的 X、Y、Z 分别用 `(Y,Z)`、`(X,Z)`、`(Y,X)` 作为前两列，第三列取叉乘。网格粒子调用同一个基底函数时选择另一套顺序。固定精灵在裁切后的 UV 位置使用 `((0.5−u+px/2)×width, (0.5−v−py/2)×height)`，然后应用作者旋转和实体方向。原生计算的负 90 度 Z 轴旋转、`0.55×0.80`、枢轴 `(0,0.75)` 的 Z 朝向平面角点中，首末顶点分别是 `(0.275,−0.1,0)`、`(−0.275,0.7,0)`。

战斗待机 `Laser_Ready_battle` 也包含电弧精灵。Z 朝向采用错误的轴顺序时，电弧主要延伸到车体一侧，并离开炮身的网格光柱。车库与战斗另外各有按动作及 LOD 播放的 `Laser_sphere` 精灵。前端按现有源字段计算朝向和枢轴。

固定精灵及网格粒子新增 `sortOrigin`，在与各自图层相同的父节点坐标空间记录发射器实体的原点。DAVA 的透明批次按到发射器原点的距离从远到近排序，精度是毫米。查看器用该距离排序，同时保留画家排序的显式优先级。此前排序用的是投影后的网格中心。枢轴向炮身偏移后，模式 8 的青色圆柱可以在电弧之后绘制并将其盖住。 [DAVA RenderBatchArray](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Render/Highlevel/RenderBatchArray.cpp) · [资产版本](data-inventory.md)

## 特斯拉炮网格粒子

Steam 11.22.0 的 `TeslaGun.sc2` 在 `TankAliveInBattle` 分支使用 `Glow_sphere_battle`、`Glow_cylinder_battle` 和八个 `Glow_3_battle` 发射器。它们引用 SCG 264、267、318 和 319，共产生 20 个网格层。导出器将原生顶点、索引、UV 和图集与 `ambientMeshParticles` 一起写入战斗待机、普通击毁、弹药架击毁及撞毁的 GLB。车库分支的长电弧在 `Laser_sphere_hangar` 下，自身被击毁分支会关闭战斗粒子。

网格变换按 `MeshParticlesGroupIterator::GetCurrentTransform` 使用 Y 朝向的 Z、X、Y 基底，并在粒子角度旋转前应用作者枢轴。发射窗结束后仍保留存活粒子。充能阶段按三次曲线增亮，随后按源事件时间切换为持续发光。`mesh-particle-materials` 使用原贴图 UV、背面剔除和深度测试，模式 8 使用 `One / OneMinusSrcAlpha`。WotbTools 在无车库场景默认播放战斗待机，启用车库时默认播放车库分支，手动状态选择优先。

原始效果索引另保存五个尚未播放的速率层。四个读取外部 `vehicle_speed`，短时 `Lightning` 层同时用到 Drag、随机图集帧和阶跃尺寸曲线。 [本地数据与哈希](data-inventory.md)

## 挂件粒子骨骼挂点

Steam 11.22.0 的 `pe.attachementToJoint` 按 UID 查找直接父实体的骨骼。客户端 `0xafc051–0xafc13a` 依次组合父节点、当前骨骼姿态和发射器实体的局部矩阵，`0xafc16c–0xafc188` 在 `pe.inheritScale` 为假时将供粒子系统使用的比例重置为 `[1,1,1]`。导出器把这些图层写进对应 glTF 骨骼节点的 `extras`，使用局部坐标保留挂点位置。运行时从当前骨骼姿态得到位置和方向，并保留粒子的作者尺寸。

特斯拉炮 `Tesla_anim` 下的六个发射器绑定 `node-TeslaGun_Anim2`。旧包把局部平移误当整个挂件的坐标，中心距挂点原点 28.34–28.80 米。应用客户端绑定矩阵后，静止绑定姿态为 0.54–0.68 米。战斗待机和三个击毁敌车状态各有 24 个平面修正。车库和自身击毁状态采用各自的原始场景绑定。

## 挂件粒子合成

特斯拉炮的 `Glow` 和 `Spark` 原生图集含 alpha 为 1 的黑色边缘。`blending.slh` 对这些层声明 `src=src_alpha dst=one`，黑色给场景 RGB 增加零。此前网页画布透明，粒子的 alpha 让该区域盖住 CSS 底色，因而出现黑框。装甲查看器现在使用同一主题底色清空不透明画布，粒子直接在该底色和场景上混合。自动像素测试读取实际 `Glow` 图集，边缘在透明合成时为 `[0,0,0]`，修复后恢复为邻近底色 `[25,19,4]`，发光中心仍亮于底色。

模式 8 的 `fuseBlendAddEdges` 由 SC2 图层传入，导出为 `fuseBlendEdges`。未声明时使用 `particle-materials-fp.sl` 的默认 `[0.45, 0.55]`。运行时按该区间减小输出 alpha，并用原覆盖率乘入 RGB。特斯拉炮车库的 10 个融合平面、战斗待机和三个击毁敌车状态各 18 个融合平面使用 `[0,1]`。车库、战斗待机、普通击毁、弹药架击毁、撞毁和自身被击毁分别从自身动作组装配。 [网格粒子](#特斯拉炮网格粒子) · [候选包文件和哈希](data-inventory.md)

## 挂件软粒子

11.22.0 的 `softParticles` 源开关为真时，导出器随 `ambientSprites` 和 `ambientParticles` 写入 `softDepthSlope`。该值来自 `depthDifferenceSlope`，缺省为 `particle-materials-fp.sl` 声明的 `2.0`。查看器在装配相关挂件时采集当前相机的场景深度，按 `1 − exp(−slope × separation²)` 衰减粒子靠近遮挡表面的强度。RGB 加色模式衰减 RGBA，其余模式衰减 alpha。没有该字段的旧包沿用原路径。

本地候选 `20261203-attachment-soft-depth` 的 183 个运行时条目分布于特斯拉炮、Blitz MP Corps、石像鬼、魂引者、聚宝盆和猎人之月。特斯拉炮在战斗待机及三个击毁敌车预览中各有 34 个符合条件的精灵平面，车库和自身击毁预览没有此类平面。源效果索引另保留网格、条带和子发射器的声明。 [特斯拉炮后继网格契约](#特斯拉炮网格粒子) · [资产数量与哈希](data-inventory.md)

> 回答两个问题：**每一份数据到底从哪来**，以及**能否摆脱对 BlitzKit 数据源的依赖、
> 改由解析本机游戏文件自产**。文末附资产 origin（Alibaba；COS 为 legacy）发布流程与
> 运维陷阱。所有结论均有实测证据。

坦克涂装资产由 `tools/export_tank_camouflage.py --all` 生成。11.22 本地目录含 1,136 项注册、1,699 张投影图案（源 DDS 1,586 张 256²、113 张 512²，无更高精度共享变体）、1,402 张遮罩 PNG、742 份车辆绑定与 **441 个静态 GLB（441/441 预设）**。全量 17,669 个导出文件共 23,966,844,196 字节；运行时包 5,634 件 / 9,763,492,560 字节。打包器校验客户端版本和逐文件 SHA-256，并接入 `camouflage/`。[字段、覆盖范围与发布](tank-camouflage-client-re.md#1122-全量导出)

本地图卡测试集 `11.22.0-camo-card-preview` 增加 62 张 RGB 预览，共 6,901,138 字节。`camouflage/` 现为 5,696 件 / 9,762,432,481 字节（含 `patterns.json` 与 `inventory.json`）。`patterns.json` 用 `opaquePreviewFile` 关联原图与预览，前端按有效 `aniMask` 声明选择预览。[图卡语义](tank-camouflage-client-re.md#图卡预览)

11.22 装甲查看器资产包括 `camouflage/` 运行时版 5,634 件 / 9,763,492,560 字节、`attachments/` 1,052 件 / 242,176,396 字节（`index.json` `sha256:5f61d2ef…`、`inventory.json` `sha256:60fdc703…`），以及 `garage/` 17 件 / 404,025,275 字节（2026-12-01 IBL 响应重导：5 张独立 `environment.webp` 共 1,820,648 字节，`index.json` `sha256:0c0e988a…`、`inventory.json` `sha256:a741342f…`；已 stamp 的 `11.22.0-full` 仍为 12 件 / 402,104,547 字节，新车库暂只进入本地测试数据集 `release/test-data/datasets/11.22.0`）。挂件索引含 56 套和 9,012 个可预览的逐车配对（75 GLB；`set_defender` 恢复，`set_ghost` / `set_rating_power_holo` 的发射粒子/固定精灵由 `ambientParticles`/`ambientSprites` 渲染，mesh/superEmitter/条带层仍只保留效果索引；`set_dreams_ny24` 为 state-0/1/2 三变体）。涂装和挂件索引使用客户端库存顺序，补齐简中、英文及俄文名称。查看器展台复用默认车库的方向光与 IBL（几何暂不显示），5 座车库的 GLB、光照、环境全景与预览仍随包提供。另有 `glb/<tank_id>/phase.json` 742 份 / 985,483 字节（19217 / 20497 以当前导出器重导模型后补齐）。本地 `11.22.0` 测试数据集（release `20261202-particle-fix`）共 15,351 件 / 14,936,311,254 字节，content digest `sha256:21fa8b1e…`、manifest SHA-256 `609cfaac…`，`verify --full` PASS；`11.22.0-full` 候选（release `11.22.0-20261201-viewer10-full`）14,307 件 / 14,770.0 MB、digest `sha256:84d89b57…` 保留，`11.22.0-attach` 与已发布的 `11.22.0-20261130-viewer10-camo-all` 保持原样。[名称与顺序](tank-camouflage-client-re.md#库存页名称与顺序) · [车库资源](tank-garage-client-re.md)

本地 `11.22.0-cosmetic-motion` 将 75 个挂件 GLB 和 441 个传奇涂装 GLB 接入动效。挂件含 27 个动画模型、6 层发射粒子与 41 层固定精灵粒子，9,269 个逐车配对可加载，310 个配对缺少可播放部件。传奇涂装含 127 个带动效的预设，其中 102 个使用骨骼动画，20 个使用材质动效，22 个使用粒子，共导出 3 层发射粒子与 324 层固定精灵粒子。各类可在同一预设共存。动画投影图案另外保留了 280 张源 DDS 的 2,280 张低级别 mipmap PNG，共 13,796,355 字节。全量涂装导出为 20,011 件 / 24,176,361,366 字节，涂装运行时包为 7,976 件 / 9,973,009,754 字节，挂件导出为 1,052 件 / 242,176,396 字节。测试数据集为 17,631 件 / 15,146,888,527 字节，release `20261202-cosmetic-motion-particles`，content digest `sha256:65318e98…`，manifest SHA-256 `45d64a9b…`，通过完整文件校验。 [传奇涂装与挂件播放](#全量挂件效果资源) · [图案 mipmap](tank-camouflage-client-re.md#动态投影图案的原始-mipmap)

## 一、结论

**数据内容可以本地自产，运行期 11+1 项数据现已全部客户端化。** BlitzKit 降级为
"**交叉校验对象**"（`fetch-blitzkit` 保留，定期用本地提取结果与其 pb 做 diff，漂移即
告警），运行期与提取链都不再依赖它。

- 已由游戏文件替代：`tanks.pb` 全部内容、`models.pb` 全部内容、GLB 几何、坦克封面图、
  地图资产（场景/地形/底图/小地图/可破坏物）；
- `tank_id` ↔ 游戏模型名的桥：游戏本地文件**不含现成的表**，但
  `tank_id = (list.xml <id> << 8) | 国家基数` 可**纯客户端重建**（全量一致），桥表已
  固化入库（§三）；
- 提取链与对照链共用同一套口径，换源过程以"BK ↔ 客户端"全量对照收口
  （剩余 122 处差异全部定性，见 [data-inventory.md](data-inventory.md) §一）。

---

## 二、数据源清单

### 2.1 当前来源

| 产物 | 当前来源 | 本地可否替代 | 证据 |
|---|---|---|---|
| `data/tanks.pb` 坦克数据库 | 本机客户端解包编码（`tools/extract_vehicles.py` → `tools/emit_vehicle_pb.py` + 补充表；BlitzKit 降为对照校验源） | ✅ 完全 | §2.2 |
| `data/models.pb` 模型定义 | 同上（同批） | ✅ 完全 | §2.3 |
| `data/cache/models/{id}/*.glb` | **本机客户端**（`tools/export_tank_glb.py` 自产；BlitzKit CDN 仅缺失兜底） | ✅ 已实现并接线 | §2.4 |
| `glb/{tank_id}/track_damage.glb` | 对应游戏版本的客户端 SC2/SCG，精确选择 `chassis_track_crash_L` 和 `chassis_track_crash_R`。沿用 WotbTools 正常车模坐标、LOD0 与材质 | 可选，`export_tank_glb.py --track-damage-only` 可独立补导 | 11.22.0 本地候选 742 辆 |
| `data/cache/tank_images/{id}.webp` | **本机客户端**（`tools/export_tank_icons.py` 剥壳字节；BlitzKit 仅缺失兜底） | ✅ 已实现并接线 | §2.5 |
| `data/game_data/{id}.json` 装甲/碰撞盒 | 本机客户端 DVPL | — | §2.2/§2.3 |
| `data/tank_cache.json` | `tanks.pb` 派生（纯本地，**不经 WG API**） | ✅ 随 pb | — |
| 地图资产（底图/地形/小地图/场景；**2026-11-17 起含水体主体/Flora 网格、投影贴花 `decals.json`+图集、`lighting.json` `dynamicLights[]`**） | 本机客户端 | — | `tools/export_map_glb.py` + `tools/export_map_lighting.py` |
| 玩家战绩 | WG API | 不可（本来就不是本地数据） | — |

`fetch-tanks` 的实现是 `TankResolver::from_blitzkit()` 后落盘，`api_client.rs` 明确
"坦克百科数据已全部来自 BlitzKit，不走 WG 百科"——WG API 只服务战绩查询。

### 2.2 tanks.pb 的内容 ← 游戏 XML

来源是 `Data/XML/item_defs.zip`（3MB、892 条目）内：

- 车辆定义 `vehicles/{nation}/{model_name}.xml.dvpl`（约 790 个；其中 **6 辆**在
  `<extras><armorsStatesController>` 声明动态装甲状态，由 `tools/extract_armor_states.py`
  提取为 `data/armor_states.json`，运行时语义见 [data-inventory.md](data-inventory.md) §1b）
- 共享模块 `vehicles/{nation}/components/{guns,shells,turrets,chassis,engines,radios,fuelTanks}.xml.dvpl`（72 个）
- tier：`Data/Configs/TechTree/{nation}_tree.yaml.dvpl` 的 `position[0]`
- 名称（**两个字符串源**）：
  1. 随包基础快照 `Data/Strings/<lang>.yaml.dvpl` 的 `#<nation>_vehicles:<KEY>`——**必须按
     元素自带的完整前缀键字面查**（`gb_vehicles` 450 键与 `uk_vehicles` 478 键并存、逐条
     不同；裸键回退会跨系相撞），值里的 YAML 转义（`ä`→ä）需解码、值捕获须
     转义感知（`"` 正则会 被 `\"` 截断），A/B 尾字母重复条目的名字可回退其基础键；
  2. **运行时本地化覆盖层**：客户端从 CDN 下载并缓存到
     `%LOCALAPPDATA%/wotblitz/DAVAProject/cache/`——共两处、用途不同（全盘 token 扫描
     31300 个文件定界）：
     * `localizations/<lang>.yaml`（**车辆/模块名**所在，带 `.etag` HTTP 缓存；
       `Data/server_config_urls.yaml` 指向 conf CDN）；
     * `dynamicContentLocalizations/<lang>.yaml`（**活动/offer 文案**，键形如
       `2025-tank-12/Title`；2026-10-10 实测不含车辆/模块名——**该结论被 11.21.0_1 推翻**
       （2026-11-13）：新收藏车 Relic D3（Oth99_Relic）的车辆/部件/炮/引擎名键**只在
       dynloc**（`localizations/` 同步后仍 0 命中），随 `s11.21.0_1` 的
       `localizations/11.21.0_1_7405734/<lang>.yaml` 下发——**后期 SmartDLC 收藏车的
       名字键落在 dynloc**，提取器的名字回退链已把 dynloc 作第三源接入
       （`extract_vehicles.py::Names.OVERLAY_DIRS`，同款缺失键回退 + 拉丁值过滤））。
       **随包 strings 不含上线后新增的
     活动/BP 车与模块名**——BP 车在 `camouflages.yaml` 注册、名字键（`<stem>_Custom[_short]`）
     只在覆盖层里——这就是"游戏能正常显示名字、而只读 `Data/` 的解包查不到"的原因。
     覆盖层按客户端语言缓存（实测机为 zh-Hans），但**专名跨语言同形**（Turbo/Magnate/
     Panlong 等 24/24 与 BlitzKit 英文名逐字一致）；提取器把它作**缺失键回退、只接受拉丁值**。
     **研究导出（物品名）**另外把同一覆盖层按语言匹配用作缺失键回退（zh-Hans 取中文名，
     如 `#artefacts:tungstentip/name` → 钨心弹）；en 无本机覆盖层，5 个后期标准物品名由
     导出器补充（`ITEM_NAME_SUPPLEMENT`），ru 按既有约定回退 en。英文数据不会取中文覆盖层值。
     依赖注记：per-user 运行时缓存（需客户端登录同步过；新装/未同步时会缺）

**SmartDLC packs 持久叠加层（2026-11-13 实证）**：客户端把 SmartDLC 槽内容解包到
`%LOCALAPPDATA%/wotblitz/packs/`，**以相同相对路径叠加在 `Data/` 之上**（同路径覆盖、
新路径追加；退出不清除，随 DLC 槽位轮换——2026-10-08 为 Ferdinand 皮肤 45 件，
2026-11-13 登录同步 `s11.21.0_1` 后为 474 件）。**dvpm 实际含完整车辆数据**：
`XML/item_defs/vehicles/other/Oth99_Relic.xml.dvpl`（10.8KB 全量车辆 XML）+ other 国
组件全套覆盖层 + `list.xml` 注册 + `3d/Tanks/Parameters/` + 碰撞体/主模型 sc2/scg +
贴图 + Big/Small 图标——不只是"贴图/文案"（11-11 条目的定性不完备，BlitzKit 主站
即消费同一通道）。**客户端还会把"既有路径"的 DLC 文件原地写进 `Data/` 本体**
（组件/list.xml/根 yaml 等 135 件，mtime=登录时刻；packs/ 则是全量 474 件镜像）——
以 Data 目录为差异基线会漏掉这批原地覆盖件，**DLC 差异审计必须以 packs 快照为增量根**
（`plan_data_version.py --base <空> --new <packs快照>`）。路径解析统一走
`tools/wotbtools/dlc_packs.py::client_path()`（Python 侧）与
`game_extract.rs::resolve_client_path`（Rust 侧），packs 优先、缺失回退 Data。
11.21.0_1 的构建流程：packs 快照 → 硬链接合并根 → `--pb-dir` 预构建 739 pb →
plan(--strict)/apply_data_version 增量应用（详见 [index.md](index.md) 2026-11-14 条目）。

**11.22.0 起：主版本源根 = 纯 `Data/`，不叠 packs。** 11.21 的槽位内容（`s11.21.0_1`，474 件）
是上一版本产物；11.22 基础包**原生含 Relic D3**（`Oth99_Relic.xml`、`other/list.xml` id 98、
`Gfx/UI/{BigTankIcons,BattleScreenHUD/SmallTankIcons}/other-Oth99_Relic*`、`3d/Tanks/other`
模型/参数/皮肤），且同名文件（如 `camouflages.yaml`）与槽位字节不同——叠加会把 11.22 数据
降级。只有 **同版本** 的 SmartDLC 槽位（客户端登录同步、`s<ver>_<n>.yaml` 存在）才按上一节
流程作为覆盖层；主版本更新后旧槽位等待客户端轮换，不参与本仓导出（2026-11-26 实测
`packs/` mtime 停在 11-13、无 `s11.22.0_*` 清单）。

**定位陷阱**：共享弹种定义不在 `vehicles/` 顶层，按文件名搜 `*shell*` 会一无所获；
正确做法是解码整个 zip 后全文检索弹种名，命中 `components/shells.xml`。

**逐字段实测（T-34 样例，与 BlitzKit `tank_cache.json` 完全一致）**：

| BlitzKit 字段 | 游戏来源 |
|---|---|
| `penetration` / `penetration_far` | `guns.xml` 的 `<shots><X><piercingPower>85 72</piercingPower>`——一个标签两个值，近/远 |
| `damage` / `module_damage` | `shells.xml` 的 `<damage><armor>140</armor><devices>105</devices></damage>` |
| `shell_type`（`ap`/`hc_premium`/…，field7） | 同 shell 的 `<icon>`（9 值显示令牌） |
| 弹种权威枚举（field9） | 同 shell 的 `<kind>` → 0=AP/1=APCR/2=HEAT/3=HE（4 值闭集；与 icon 交叉表零矛盾，`atgm_heat`→HOLLOW_CHARGE 即 field9 修复的坑） |
| `velocity` / `range` | `guns.xml` 的 `<speed>` / `<maxDistance>` |
| `caliber` / `normalization` / `ricochet` / `explosion_radius` | `shells.xml` 的 `<caliber>` / `<normalizationAngle>` / `<ricochetAngle>` / `<explosionRadius>` |
| 装填/瞄准/散布/弹鼓/连发 | gun 级 `<reloadTime>` `<aimingTime>` `<shotDispersionRadius>` `<clip>` `<burst>` |
| `hp` / `hp_top` | `hp` = 车体 `<maxHealth>` + 顶炮塔 `<maxHealth>`（基础）；`hp_top` 仅 XI = `hp` + `<upgradeProgression>` 的 `ATTRIBUTE_NAME_MAX_HEALTH` 节点（顶级配置，见 §2.7） |
| 机动 | `<speedLimits>`、chassis 的 `<rotationSpeed>` |
| shell `id` | `shells.xml` 的 `<id>`，经 `loadout::blitzkit_shell_global_id` 换算到回放/BlitzKit 的全局弹种域 |

研究模块优先读取车辆 XML 中最后一次给出的内联数值，缺值时才查该国共享组件。StuG III 的固定炮塔重量为 0 kg。T26E4 的开炮隐蔽系数在同一个炮定义中出现两次，两个导出链都读取末项。

名册中的 `collectible` 标签确定收藏身份。A201_Jezevec 带有该标签，其最后一个价格条目为 0；保留收藏身份与生效价格两项独立事实。

XI 的逐弹槽旁路按 `tanks[id].slots[]` 保存穿深和伤害加成。缓存构建器也可读取旧的直接数组；文件存在但记录形状损坏时会报告数据错误。

**弹药列表的权威来源是共享炮定义**：`vehicles/{nation}/components/guns.xml`
的 `<shots><shell_tag><piercingPower>` 带弹道与穿深；车辆 XML 内联 `<shots>` 是价格/可用性叠加
（`<shell>shared<price>…`），个别车引用的弹种族与共享定义不同（`J24_Type_57`：内联 base 族在
客户端无任何弹道数据 → 穿深 0；共享 A 族 = 218/260/65 与 BlitzKit 一致）。解析规则：按共享
`<shots>` 列表迭代，内联同标签条目合并覆盖其余字段。

**其它名称/参数相关文件**（扫描所见，未接入）：`hangarBaseParamsPrecomputedData_generated.yaml`
（车库预计算表，含各车参数与 stem）、`DAVAProject/cef_data/cache/`（内嵌浏览器新闻缓存，噪声）。

### 2.3 models.pb 的内容 ← 游戏 XML + 几何

| BlitzKit 字段 | 游戏来源 |
|---|---|
| 逐板厚度 `plates` | 车辆 XML `<armor><armor_N>VALUE` |
| 间隙甲 `spaced` | `<armor_N>` 内含 `<vehicleDamageFactor>` 子节点（规则见 §四） |
| 主装甲 `primary` | `<primaryArmor>armor_1 armor_3 armor_12`（位置序 front/sides/rear） |
| 俯仰极限 `pitch` | gun 的 `<pitchLimits>-20 10</pitchLimits>` + `<extraPitchLimits><back>-20 3 27</back>` |
| 射界 `yaw` | turret 的 `<yawLimits>-180 180` |
| 炮塔/主炮→模型节点号 | 碰撞 `.sc2` 的节点名（`hull` / `turret_01` / `gun_01`） |
| 碰撞盒 / 原点 | 碰撞模型几何（需 DAVA 解析） |
| 炮塔初始姿态 `initial_turret_rotation` | 车辆 XML `<turretInitialRotation><yaw>/<pitch>/<roll>`（度）——与 models.pb field3 逐值一致（.sc2 的 TransformComponent 全是单位阵，不是来源） |
| 履带厚度 / 原点 | chassis 段；已按**逐底盘 map** 保留（C1 修复，见 [decoupling-status.md](decoupling-status.md) §2） |
| 炮管裁切平面 `maskSlice` | Parameters YAML `maskSlice.<gun_NN>`：`planePosition`(3D)/`planeNormal`/`planeAxis`/`planeSliceMode`/`frustumCone*`——models.pb 只带 `planePosition[1]` 标量；完整记录导出 sidecar `data/gun_mask_slices.json`（478 条，键 `tank_id:turret_local:gun_local`），包内 `data/gunMaskSlices.json`；与 gunRecoil/gunMarks 同组的**视觉/特效切片**参数，不作装甲判定边界（viewer 裁切仍用 BlitzKit 的 `gun_mask` 标量） |

**俯仰装备加成（2026-11-01 接入）**：客户端装备 **id=122 `improvedPitchLimitsSystem`**
（改进型垂直稳定器）的 `script.params.bonusValues` 为 `upperPitchLimitIncrease=4`、
`lowerPitchLimitIncrease=3`。上表 `pitch` 仍是 models.pb 的**基础极限**；回放解码时按
实体实际配件串（Type5 `0B`）叠加 4°/3°（基础与 front/back 扇区同增益，transition 不变）。
可用性由每车 `<optDevicePreset>` 决定：当前 11 辆 `AlternatePitchGrouserPreset`
+ Rinoceronte 的 `DrumGunPitchLimitsPreset`（共 12 辆）。数值锚定测试见
`crates/replay-core/tests/pitch_device_data.rs`；`tank/{id}.json` 不预计算有效值。

**逐炮塔/逐主炮装甲透出**（2026-10-17）：`tank/{id}.json` 的 `configs[]` 现在带
**additive** `turret_plates`/`turret_spaced`（按 `config.turret_index` 对应的 models.pb
炮塔变体）与 `gun_plates`/`gun_spaced`（逐主炮；`gun_thickness` 已有）。顶层
`armor_model.turret/gun` 仅保留为 tank 详情卡的**顶级摘要**。多炮塔/多主炮车（如 10625
stock `turret_01` plate 11 = 130 mm 主装甲 vs top `turret_02` plate 11 = 30 mm 间隙甲）
必须按当前 config 取表，不能把顶级摘要套到 stock——消费方按 `turret_index`/当前主炮
选表；字段缺失按 0/空 **fail-closed，不回退 `armor_model`**。

**厚度序列化精度**（2026-10-20）：`tank/{id}.json` 的 plate/track 厚度按 **0.01mm**
清洗（`round_armor_mm`），既去掉 f32 尾差又保留 `6.35` 这类真实板值；**不要退回
0.1mm**——那会把 6.35 舍成 6.3，HE/判定少 0.05mm。738 辆数据随本版重生成。

**枪序口径**：顶塔主炮列表按 **XML 文档序 = 游戏研发序**（末位 = 顶级主炮）导出；
BlitzKit 的 models.pb 是**模块 id 升序**（与研发序在 105 辆上序不同——92 辆末位主炮不同，
其中 15 辆末位主炮板集实际不同）。客户端 XML 每个 gun/turret 条目带 `<level>` 研发
等级与 `<unlocks>` 研发图，可作为交叉校验。

**空心碰撞盒口径**：43 辆无炮塔 TD（AT-SPG，固定战斗室车，如 StuG III G /
SU-85 / Hetzer / JPanther / Tortoise / T110E3）的**炮塔**碰撞盒两侧都只有空占位——客户端参数
YAML 无 `turret_NN` 段（实测 SU-85：`turret_` / `gun_` 0 处），item_defs XML 的炮塔 bbox 为全 0，
BlitzKit models.pb 也只有 **4 字节空消息**（`0a 00 12 00`，min/max 两个空 Vec3）。因此判据统一
为：**min/max 双双为空消息 = 无数据**，不是"零盒"。Rust 严格解析（`parse_vec3` 空 → `None`）
把它落成 `null`（包内这 43 辆 `collision_boxes.turret` = null，其余 chassis/hull/gun 三盒
738/738 齐备）；Python 对照器与 `extract_vehicles.py` 为对齐 pb 序列化而保留全 0
（该文件注明"全 0 bbox 不省略——实测 43 个炮塔"）。⚠️ 换源/对照时不得把空心读成实值。

### 2.4 GLB 几何 ← 客户端模型文件

**权威路径不在目录约定里，而在逐车的参数 YAML**：`Data/3d/Tanks/Parameters/<小写国名>/<模型名>.yaml.dvpl`
的 `resourcesPath.blitzModelPath`（碰撞走 `resourcesPath.collisionMesh`）。目录约定只是**回退**：

| 资产 | 权威来源 | 回退（按约定） |
|---|---|---|
| 视觉模型 | `resourcesPath.blitzModelPath` 指向的目录 | `Data/3d/Tanks/<大写国名>/<模型名>.sc2.dvpl` + `.scg.dvpl` |
| 碰撞模型 | `resourcesPath.collisionMesh` | `Data/3d/Tanks/CollisionMeshes/<小写国名>-<模型名>.sc2.dvpl` + `.scg.dvpl` |

**部件的 `collision_boxes` 不是这套碰撞网格的包围盒**：`tank/{id}.json` 的
`collision_boxes` **四盒全部直读** `Parameters/<小写国名>/<模型名>.yaml.dvpl` 的
`collision.*` 段（hull/turret 的**选段**仍用 models.pb 的模块→节点映射，但 bbox 数值
不再经 models.pb），是客户端的**部件代理盒**，也是回放 hash6 命中段
（`DecodeShotSegment`）的 1/255 量化框；`collision.glb` 则是
`CollisionMeshes/*.sc2/.scg` 的装甲三角网格（每顶点第 8 个 float = 装甲板号）。两者都是
本机客户端解包，但定义不同：全量 738 辆中 287 辆的 hull 盒与网格 AABB 完全相等，其余主要
在 +z 有差（中位 20.8mm、p90 81.7mm、最大 426mm）。射击复现/解码必须用部件盒，**不能**用
网格 AABB 替换，盒缺失时 fail-closed（本机审计换框后首发板匹配 488→457、部件匹配 577→502；
见 [回放与射击逆向总集](回放与射击逆向总集.md) 第四篇 §6.3「固有差异界限」——部件盒 vs 网格 AABB）。

**两套国名互不相同，按目录去猜必错**：

- `XML/item_defs/vehicles/` 与 `CollisionMeshes/` 用 **tanks.pb 的小写国名**（`germany`/`uk`/`ussr`…）
- `3d/Tanks/` 下的车辆目录是**另一套大写名**，且不是简单大写化——映射表在
  `tools/export_tank_glb.py` 的 `NATION_DIR`：
  `{germany→German, ussr→USSR, usa→USA, uk→GB, china→China, japan→Japan, france→France, european→European, other→Other}`
- 即便国名对了，`3d/Tanks/<国>/<模型名>.sc2.dvpl` 也**不普遍成立**（如 PzIV 的模型在
  `German/G79_Pz_IV_AusfGH/...`），所以必须走上述权威路径，别用约定拼。

导出实现 = `tools/export_tank_glb.py`（复用地图管线的 DAVA 原语：`wotb_sc2.py` 解
KeyedArchive 实体树、`wotb_scg.py` 解 PolygonGroup 顶点/索引流 + `GlbBuilder`）。
验收口径 = **逐字节 + 节点顺序**（见 [local-model-export.md](local-model-export.md)）。

### 2.5 封面图 ← 客户端本地

> 现役来源 = 本目录（`tools/export_tank_icons.py` 剥壳裸 webp；**默认 `@2x` 高清档**，
> 11.22 客户端 742/742；origin `11.22.0-20261126-r3`）→ 同步进 `data/cache/tank_images/`；BlitzKit `fetch-icons` 与运行期
> 懒下载退为缺失兜底。与 BK 同源同画：alpha 轮廓 100% 一致、RGB 差为 BK 二次重编码噪声
> （mean 1.79 / max 17）。`@2x` 不是 1x 放大：高频细节约为 1x 双三次上采样的 1.3–1.5 倍
> （2026-11-26 实测 T-34 / PzIV / Type59 / M48A1 / IS-7），展示层在 320×200 与 HiDPI 下
> 更清晰；代价是 742 张图标 4.0 MB → 11.3 MB（+7.3 MB）。

- `Data/Gfx/UI/BigTankIcons/<国家标签>-<名字>.packed.webp.dvpl`（11.22：2342 个 = 1171 基础
  + 1171 `@2x`，另有 `_skinN` 变体）
- `Data/Gfx/UI/BattleScreenHUD/SmallTankIcons/`（1474 个，128×32，作兜底）

**权威来源 = 客户端逐车声明**：`3d/Tanks/Parameters/<nation>/<stem>.yaml.dvpl` 的
`bigIconPath` / `smallIconPath`（764 份参数文件中 755 份为逐车文件、全含该字段）——
**按整文件名（含国家标签）精确解析**（`ussr-IS_2` 必须命中苏联图标，不能归一化后撞上
同键的 `china-IS2`），11.22 实测 742/742 全部由此命中、且 742/742 有 `@2x`。命名比
"标签-模型名"复杂，需一并接受的形态：

1. 国家标签有一处客户端错拼须一并接受：`britsh`（另有 `british`）；
2. 有些图标名**不带任何国家标签**（如 `Frankentank_event`）；
3. 有些用**内部代号/缩写**，单靠拼名字推不出（`ST_I` → `ussr-R63_ST_IBD`、
   `Pro_Ag_A` → `germany-Leopard_PT_A`、`M2_med` → `usa-M2_MT`）——走 `ICON_ALIAS`
   人工核对别名表（宁可缺失也不猜，且别名表**优先**于启发式匹配）。

备选来源（仅在声明缺失时使用，按序）：`camouflages.yaml` 注册表 → list.xml 短名/全名 →
模型名及去前缀变体 → stem＋显示名词 → 人工别名表；弱来源加**唯一性护栏**（会撞他车的
命中被弃），并加"剥编号须留 ≥2 词"约束。**刻意不启用模糊匹配**：实验里模糊匹配会落到
**别的车**（`PzV_PzIV`→`PzIV`、`GB24_Centurion_Mk3`→`Oth41_Centurion_Mk3_S2`），
宁可留空也不串车。对照诊断用 `tools/compare_tank_icons.py`。

**展示裁剪**：图标字节保持游戏原始画布（默认 `@2x`：512×256 或 256×256；1x 回退：
256×128 / 128×128；坦克锚定左上、右下留白），`export_tank_icons.py --emit-crops` 输出
逐车内容框（alpha>0，确定性、无统计判定）→ `data/cache/tank_icon_crops.json` → 包内
`tank_images/crops.json`（打包器 fail-closed）；消费方展示层按框缩放定位，**不得写死
256×128**（两种档位/方形画布的尺寸不同，逐车 `canvas_w/canvas_h` 才是权威）。图标重导后
须重跑 `--emit-crops`。

### 2.6 客户端关键路径速查

| 用途 | 路径 |
|---|---|
| 车辆与模块定义（DVPL 压缩，容器为 zip） | `Data/XML/item_defs.zip` |
| 逐车渲染参数（贴图变换/后坐/悬挂/掩体平面） | `Data/3d/Tanks/Parameters/{nation}/{model_name}.yaml.dvpl` |
| 科技树与 tier | `Data/Configs/TechTree/{nation}_tree.yaml.dvpl` |
| 本地化显示名 | `Data/Strings/{lang}.yaml.dvpl` + 运行时本地化覆盖层（§2.2） |
| 坦克图标 | `Data/Gfx/UI/BigTankIcons/`、`.../BattleScreenHUD/SmallTankIcons/` |
| 研发/装备/消耗品/补给定义 | `Data/XML/item_defs/vehicles/common/{devices,consumables,provisions}/list.xml.dvpl` + 逐件 `.xml.dvpl`；`optional_devices.xml.dvpl` / `optional_device_slots.xml.dvpl`（9 槽骨架）/ `consumablesDefault.yaml.dvpl`（按 tier 默认表） |
| 参数面板分组与格式 | `Data/hangarParamsStructureConfig.yaml.dvpl`（分组树）、`Data/hangarParamsConfig.yaml.dvpl`（keyedArchive：units/digits/biggerIsBetter） |
| 物品图标（装备/消耗品/补给） | 映射在 `UI/Styles/Lobby/Inventory/{InventoryBigStyles,InventoryNormalStyles}.yaml.dvpl`（`.equipment_item.<icon>` → `bg-sprite`）与 `UI/Screens3/Lobby/Inventory/OptionalDevices/OptionalDevicesItemImage.style.yaml.dvpl`；图像在 `Gfx/UI/InventoryIcons/{Big,Normal}/<cat>/<file>.txt.dvpl`（图集切片描述）+ `texture0.packed.webp.dvpl`，新版补给/装备在 `Gfx/Shared/tank-supply/**`、`Gfx/Lobby/tank-supply/**`（单图 `.packed.webp`） |
| 模块类型图标 | `Gfx/UI/ModulesTechTree/vehicle{Chassis,Engine,Gun,Hull,Turret}.packed.webp.dvpl`（64×64，客户端模块卡片同款） |
| 逐车模块与研发边 | `Data/XML/item_defs/vehicles/{nation}/list.xml.dvpl` + `<stem>.xml.dvpl`（`<unlocks>` / `optDevicePreset` / `<crew>` / `<invisibility>`）+ `components/{chassis,turrets,guns,engines,radios,fuelTanks}.xml.dvpl`；**读解包目录**，`Data/XML/item_defs.zip` 是过期快照 |
| 客户端版本号 | `Data/version.txt.dvpl`（`update-data` 的版本感知依据） |

逐车 yaml 的 `suspension:` 块（逐轮行程数组 + 履带折线 + 弯曲/铺放系数）已由
`tools/export_tank_suspension.py` 导出为包内 `suspension/<tank_id>.json`（728/738 辆；
9 辆无 `suspension` 块、1 辆空悬挂按 fail-closed 不产文件）；字节结构、节点绑定契约与
未定项见 [tank-suspension-client-re.md](tank-suspension-client-re.md)。

同文件族的 `treadParameters:` 块（地面履带印：印记条带宽/间距 + `texturePath`）
与 `Data/3d/Tanks/Common/images/*tread*.dx11.dds.dvpl` 贴图（13 张，256² 软边泥痕条带）
已由 `tools/export_tank_tread.py` 导出为包内 `tread/`（**738/738 辆**：authored + 国别主
贴图回落）+ `tread/textures/*.webp`（13 张 DDS 无损转码）+ `tread/textures.json`
（alpha 归一化表）；`.tex` 引用在数据面的落点规则 = `<stem>.tex` → `<stem>.dx11.dds.dvpl`
（与坦克贴图同）。定案口径见 [data-inventory.md](data-inventory.md) 履带印行；前端消费 =
WotbTools `scene/treadMarks.js` 几何贴花。

配置器数据（`data/research/` 的非图标部分：装备/物品/技能/参数/文案/涂装/meta +
逐车 `modules/{nation}.json`）由 `scripts/export_asset_pack.py` 导出为包内 `research/**`；
WotbTools 经 assetProvider 加载，**不进入前端 bundle**。全局图标集留在 WotbTools
`common/research/icons/`（构建期打 URL）。后续游戏新增坦克/物品时只需重跑研究导出与
打包、发布新的资产包 release，WotbTools 无需发版。

### 2.7 11.22 tier XI 超测预览 ZIP（非现役源）

XI 级预览车的封面来源是同版客户端的默认外观模型及贴图。对仍为黄鸭的 8 张封面，构建时按源客户端、车型、原图与模型配置摘要应用审定图；收到正式客户端图片后恢复 WG 原图。详见[渲染与打包命令](../data/tank_image_overrides/README.md)。

**当前预览源（2026-11-12 起）**：`http://cdn.static.wotb.app/win7/WotBlitz_11.4.0.138_t11r3.zip`
（20,878,922,119 B ≈ 19.4 GiB，Last-Modified 2026-11-12；`version.txt.dvpl` =
`11.4.0.138_7408695 11.22_supertest_tier11_6 WOTB_Win7`）。dataset **`11.4.0.138`**
（label「超测服 11.4.0.138」；2026-11-11 起规范 id 为 `11.4.0.138-r5`，`11.4.0.138` 为
退役别名）指向该包构建的 release `t11r3-20261113-r1` → 2026-11-13 时点现役
**`t11r3-20261113-r3`**（**6026 件 / 4482.5 MB / 747 辆 = 738 + 9 XI**，
`content_digest sha256:634da494…`；r1/r2 保留回滚；**现行 release
`t11r3-20261114-r7-ballistics`，见 §5.2 release 链**）。上一轮 dataset `11.4.0.130`
（`t11p2-20261106-r9`）保留作回滚。

**实装范围（t11p2）**：`list.xml` 共 5 辆 level 11：

| 车辆 | 国别 | list id | tank_id | 科技树 | 状态 |
|---|---|---|---|---|---|
| `Ch67_BZ_79` | china | 59 | 15153 | `[11, 3]` | t11b 已有；t11p2 仅数值 XML 变 |
| `R230_Object_432U` | ussr | 109 | 27905 | `[11, 8]` | 同上 |
| `R228_KR_1` | ussr | 110 | 28161 | `[11, 5]` | **t11p2 新实装** |
| `A179_Black_Rock` | usa | 118 | 30241 | 无（收藏车，不上树） | **t11p2 新实装** |
| `A183_XM69_Hacker` | usa | 119 | 30497 | `[11, 6]` | **t11p2 新实装** |
| `J77_Ho_Ri_4` | japan | 41 | 10593 | `[11, 2]` | **t11r3 实装**（t11p2 时仅登记） |
| `F135_AS_XX_40_t` | france | 91 | 23361 | `[11, 4]` | **t11r3 实装**（t11p2 时仅登记） |
| `G187_Taschenratte` | germany | 120 | 30737 | `[11, 7]` | **t11r3 实装**（t11p2 时仅登记） |
| `G189_Hirschkafer` | germany | 121 | 30993 | `[11, 3]` | **t11r3 实装**（t11p2 时仅登记） |

`tank_id = (list id << 8) | 国家低位`（ussr=1 / usa=33 / china=49 / france=17 / japan=81 /
germany=9——数值以各包 `list.xml` 实测 `(id<<8)|低位` 为准）。t11r3（11.4.0.138）
把这 4 个登记位全部实装，科技树 **0 pending**（312 节点 / 318 边）。注意 t11p2 从客户端
移除了英系收藏车 `GB144_Cutter`——它不在 11.21 基线里，对本仓无影响。

**提取纪律（t11p2 起，按 CRC 对比控制范围）**：完整包 20 GB 不做全量下载。先对
"基线预览 ZIP ↔ 新预览 ZIP" 的 central directory 做 **逐成员 CRC 对比**
（`fetch_t11_techtree.RangeReader` + CD 解析），只拉真正变化的成员：

- t11b→t11p2 实测：车辆定义 XML **94 changed + 3 added**，其余 780+ 辆逐字节相同；
  组件 7 国有变；`list.xml` 变化来自新 XI 与 `GB144_Cutter` 移除；9 国科技树
  `{nation}_tree.yaml` 逐字节不变（`prem_tanks.yaml` 变但不在消费链上）。
- `tools/fetch_t11_preview_assets.py`：按"共享元数据 + 预览车全套 + `--xml-list`
  变化车辆 XML"物化最小 Data 根（实测 327 文件 / 202 MB，12 并发 Range）。
- **新坦克复用旧车贴图**（BZ-79→WZ_114 履带、432U→T-60、KR-1→KV、Black_Rock→AEP_1、
  XM69→G165 履带 + M-6-Y 部件）：直接复用**本机 11.21 客户端**字节（与包内其余 738 辆
  同源；DVPL 容器级 CRC 与 t11p2 不同但按"11.21 基座 + XI 预览"语义属 11.21 侧），
  `tex_fail=[]`。
- ⚠️ 部分根 + 模糊匹配的坑：`extract-game` 的文件名模糊匹配曾把 `M6` 内嵌命中
  `A183_XM69_Hacker`（xm69 含 "m6"）、`T-43` 命中 `R230_Object_432U`（object432u
  含 "t43"），装上别人的装甲——匹配器已改为**词缀锚定**（前缀/后缀才允许包含），
  完整客户端 738 辆 game_data 逐字节无回归。

**t11r3 配置器数据（11.4.0.138）**。对于带有 `isVehicleAbility` 标记和
`script.params.gun` 的物品，`research/{consumables,provisions}.json` 的 `auxiliaryGun`
按同版客户端的国别枪械引用解析。`reference` 保留原引用，`reloadTime` 为秒，
`clip` 与 `burst` 在源中出现时记录 `{count,rate}`（发数及每分钟发数）。
`shots` 保留原顺序和弹种 stem，提供装甲伤害、初速和客户端定义的加速度。
车辆模块 `turrets[].guns[].stats.clip` 同样保留内联弹夹的 count/rate。
两种弹间隔均按各自的 `60/rate` 计算。

副武器 shots 逐弹保留 kind 对应的 type_id、piercingPower 两端的 penetration / penetration_far、maxDistance 和适用的 maxSpeed。弹道字段按 gun shot 优先、同版 shell 回退。t11r3 神官为 HEAT、342/342 mm、40 m/s，囊鼠为 AP、276/276 mm、1200 m/s。

**历史预览源（t11b，2026-10-22 核验）**：
`http://cdn.static.wotb.app/win7/WotBlitz_11.4.0.119_t11b.zip`
（20,666,565,975 B，`11.22_supertest_tier11_4`，Last-Modified 2026-10-19）；当时的
release（`t11-preview-*` 系列）全部保留在生产 `releases/` 作回滚。`cdn.static.wotb.app`
同时是现役客户端 `server_config_urls.yaml.dvpl` 的 `Location2`，域名属官方 CDN。

**产物与边界（t11r3，2026-11-13 已上线）**：

- `release/asset_pack_t11r3_r2/`（本地构建产物，gitignored）：11.21 现役基线 + **9 辆 XI = 747 辆**；
  manifest **6026 件 / 4482.5 MB**；`data_version` = `release/11.21.0+t11r3`（preview：
  client_version `11.22_supertest_tier11_6`，tanks 9 辆 ID）。dataset `11.4.0.138`，
  release `t11r3-20261113-r2`，`content_digest sha256:6e77f8d6…`；r1 为同日首发（保留回滚），
  r2 相对 r1 仅 2 件（`data/tank_cache.json` + `data/data_version.json`）；r3 相对 r2 仅 2 件
（`research/modules/japan.json` 的 `provenance.attributeDuplicates` + `research/meta.json`）。
- **两包 CRC 对比是本轮提取的定位依据**：t11p2 ↔ t11r3 的 central directory 逐成员 CRC
  比对（只读 Range，不下载 20 GB）得到 added 216 / removed 3 / changed 143；按平面：
  `vehicle-xml` 9 changed + 4 added、`vehicle-components` 18（france/germany/japan ×
  6 类）、`vehicle-params` 4 added、`vehicle-model` 100 added、`strings` 20 语言全变、
  `shared-xml` 20（`tank_upgrade_attributes.xml` + `vehicle.xml` + items 的 consumables/
  provisions）、`techtree` 1（`prem_tanks.yaml`，不在消费链）、`ui`/`hangar`/`other`
  为客户端界面与特效资源（不进资产包）。
- **7 辆既有车 XML 的变更经逐字 diff 定性**：全部是 `<unlocks><vehicle>…<cost>325000</cost>`
  研发边（`Bat_Chatillon25t`→`F135_AS_XX_40_t`、`G121_Grille_15_L63`→`G189_Hirschkafer`、
  `Maus`→`G187_Taschenratte`、`J20_Ho_Ri_type3`→`J77_Ho_Ri_4`）与升级节点 `<icon>` 重指
  （`icon_burst_mode` / `steady_aim_system` / `ram_damage`，XM69 的 `icon_elite*` 被移除）；
  **没有任何属性数值改动**，因此 738 份基线 `tank/*.json`、`game_data/*.json` 逐字节不变
  是正确结果。研发边由 `tools/update_t11_techtree.py` 外科重算（科技树 308→**312 节点 /
  0 pending / 314→318 边**）。
- **逐弹 `*_top` 旁路表（r2 的唯一数据面变化）**：`export_research_loadout.py` 的
  `upgrade_top_shell_bonuses()` 按 top 选择语义累加 `ShellPiercingPowerUpgrade`（近距）与
  `ShellDamageUpgrade` 的节点值，产出 `data/upgrade_top_shells.json`（`{tankId: {slots:
  [{pen, damage}…]}}`）；Rust `tank_resolver.rs` 读它写入 `tank_cache` 逐弹
  `penetration_top` / `damage_top`（仅 XI；旁路槽位数 > 顶级炮弹数 fail-closed）。
  口径 = **无配件 + 强化树点满**（与 `hp_top` 同语义），Rust 侧复用 WotbTools
  `projectTankUpgrades(mode='top')` 的同一语义；实测 Ho-Ri 4 AP 298→320、APCR 363→390、
  HE 84→90，与前端投影逐值一致。
- 4 辆新车的弹种数据与客户端 `shells.xml` 逐值核对通过（含 `_132mm_KwK_L66_Taschenratte`
  的 APCR/HEAT/HE 与 `_150mm_Rheinmetall_Geweih` 的 APCR 1700 m/s）；`tank_upgrade_attributes.xml`
  新增 **24 条属性图标引用**（SAS 4 / shell-overheat 4 / ram-damage 3 / burst-mode 3 /
  external-ammo 3 / aux-weapons 4 / unguided-rocket 5，其中 `icon_ammobay_and_boost` 被
  `icon_external_ammo_module_allow_non_damagimg_hits` 替换——客户端拼写 `damagimg` 原样保留），
  图标本体由 `tools/export_augment_icons.py` 从 ZIP Range 取出（@2x、alpha 裁边、无损 webp）
  落到 WotbTools `common/research/icons/upgrades/`。
- **客户端数据异常登记（r3）**：Ho-Ri 4 的 `tier11_dmg_main_gun_01` 在客户端 XML 里把
  `ATTRIBUTE_NAME_SHELL_DAMAGE_SLOT_2` 写了**两遍（30 / 55）且没有 `SLOT_3`**（9 辆 XI 全库
  仅此 1 处）。按客户端「同节点同名属性逐条叠加（MODIFIER_ADD）」语义，槽位 2 累计 +85，
  于是点满后 **APCR 625 > AP 600**、HE 拿不到那 +55（若 55 本意是 SLOT_3，HE 应为 700）。
  处置：**数值照原样导出**（不替客户端纠错），异常写入
  `upgradeProgression.provenance.attributeDuplicates`（`[{techName, attribute, values}]`；
  无重复的车辆不写该字段），`sync_preview_research.py` 在同步时打印告警。客户端一旦修正，
  数据自动跟随。
- **客户端 UI 事实（机制图标归属）**：`UI/Screens3/Lobby/Common/TankMechanics/TankMechanicsOverlay.yaml`
  给出 `eGameplayMechanics → *Icon` 的权威映射。物品 stem 与枚举拼写有两处不一致，已在
  `export_augment_icons.py` 的 `MECHANIC_ICON_ALIASES` 显式登记：`auxilliaryWeapons`
  （物品 `<script>` 的自有拼写）→ `auxiliary-weapons`；`externalAmmoModule` →
  `external-ammunition-supply`（枚举 `ExternalAmmunitionSupply`）。表外未命中即 fail-closed。

**产物与边界（t11p2，2026-11-05/06 已上线）**：

- `release/asset_pack_t11p2_preview/`（本地构建产物，gitignored）：11.21 现役基线
  （含 tank-burst 的 226 件数值件）+ **5 辆 XI = 743 辆**；manifest **6000 件 /
  4460.9 MB**；`data_version` = `release/11.21.0+t11p2`（preview：client_version
  `11.22_supertest_tier11_5`，tanks 5 辆 ID）。相对生产上一代
  `tank-burst-dpm-20261104` 共 **42 件变更**（≈19.7 MB）；GLB 全部 `tex_fail=[]`；
  两辆旧预览车（15153/27905）的 GLB/悬挂/履带**逐字节未变**（仅 `tank/*.json`
  数值更新），BZ-79 科技树新增 1 条整车研发边、M48A1→XM69_Hacker 新边由外科重算捕获。
- **2026-11-06 r2 重建**：改为基于 `11.21.0-20261106-r2` 全量重做（旧超测包基于 t11b 基座，
  738 辆基线车缺 burst 字段）；743 辆 tank JSON 统一，相对旧 `t11p2-20261106` 717 件变更
  （708 tank + 9 数据/索引），digest `sha256:89b5cc64…`。research 从纯 11.21 副本出发，
  先把预览树 8 个 XI 登记位补成 pending，再跑外科更新 + modules merge，避免污染
  `data/research`；最终仍为 308 节点 / 4 pending / 314 边。r3 补 `data/cache/models` 后重跑
  `dump-tank-data`，5 辆预览车 `model_gun/turret_count` 0→1/1（Black Rock 2/1），仅 5 份
  tank JSON 变化，digest `sha256:3c0a4b62…`。
- **t11p2 客户端弹道迁移（提取器已适配）**：piercingPower / speed / maxDistance 从
  炮共享定义的 `<shots>` **迁入 `shells.xml` 弹种条目本身**（guns.xml 的 shots 变空
  标签）。`tools/extract_vehicles.py` 改为：shots 有值时仍以 shots 为准（t11b 及以前
  语义），为空回落弹种条目。未适配的症状是全部 15 发弹穿深/初速为 0（首次上线
  `t11p2-20261105` 即此缺陷，已由 `t11p2-20261106` 修正）。`dump-shell-kinds`
  富表同样随 tanks.pb 重导（5 辆弹种行曾带 0 穿深）。
- 科技树（外科更新，`tools/update_t11_techtree.py`）：**308 节点（304 主树 + 4 预览
  定义车）/ 4 pending / 314 整车边**（t11b 基线 306/6/310 + 转正 2 + 边净增 4）；
  97 辆 CRC 变化车逐车重算研发边并替换，未变车辆边按定义不变。
- **预览 research 同步入口（2026-11-06，防遗漏）**：`tools/sync_preview_research.py`
  `--base data/research --out <research_work> --game-data <preview Data> --bridge ...`。
  它以现役 research 为基座（未变文件原样复用），依次跑
  `export_research_loadout.py --modules-only --merge`（预览车 modules +
  `upgradeProgression` + `upgrade_top_hp.json`）与 `--items-only`（consumables /
  provisions / consumables_default，含 tier 11 过滤器与 `isVehicleAbility` 识别），
  再校验 XI 升级树/provenance、`hp_top`、tier-11 物品可用性、技术树 census 与 meta
  计数；失败即退出。`<out>.sync.json` 记录逐文件 reused / updated / new。
  新增/变化的预览共享 XML 必须由该入口覆盖，禁止只跑 `--modules-only` 就发布。
- 配置器 `research/`：modules 合并至 743 辆（usa 109 / ussr 106），逐车
  `gameVersion` = t11p2 客户端版本；`meta.preview` 5 辆；穿深不在 modules
  （配置器弹种数据走 `tank_cache` / `tank/{id}.json`）。**r4 增量**：5 辆 XI 写入
  `upgradeProgression`（车辆 XML `<upgradeProgression>` + `common/tank_upgrade_attributes.xml`
  的属性定义；节点 id/techName/type、`alternativeGroups.choices` 由 techName 对号、
  `provenance` 记客户端路径 + 解码 XML sha256），`tank_cache` / `tank/{id}.json` 新增
  `hp_top`（顶级总 HP）；`consumables.json` / `provisions.json` 从预览客户端重导，
  `vehicleFilter.tiers.max` 10→11（65/89 件，common 14/38），`<isVehicleAbility>` 条目
  按战斗能力排除出配置器装配池；`consumables_default.yaml` 客户端仍未提供 tier 11 条目
  （配置器默认不预选消耗品/补给，不影响可选项）。
- **params 模块耐久增量（r5）**：预览客户端 `hangarParamsStructureConfig.yaml` 的
  `modulesDumpSection` 按 7 类部件（`trackDevice` / `engineDevice` / `gunDevice` /
  `ammobayDevice` / `turretRotatorDevice` / `surveyingDeviceDevice` / `fuelTankDevice`）
  各 6 个指标（`MaxHealth` / `RegenHealth` / `HysteresisHealth` / `RegenPerSec` /
  `BurnPerSec` / `RepairTime`）导出，共 42 个。`export_params` 修复预览 YAML 的
  `numeric.keyedArchive` 包装后读取 units/digits/biggerIsBetter；合并时只追加新键，
  保留现役 `crew`/`gunCommonReloadTime`，且不把 `modulesDumpSection` 放进
  `mainSections`——数据已随包发布，WotbTools 面板暂不展示。
- **strings/meta 预览同步（r6）**：r4/r5 的 `research/strings/{en,zh-Hans}/research.json`
  仍沿用 11.21 基线（`meta.gameVersion=11.21.0.1235_7376187`）。预览 11.22 的 strings
  variant 已去掉单位占位符的 `<text_units>%(units)</text_units>` 包裹（改为 `%(units)`），
  并新增 `unit_measure_short_meter_per_second_squared="m/s²"`（46→47 条）；`sync_globals`
  的 strings 平面按源清单更新两语文件与 `research/meta.json` 的 sha256/字节数、preview
  时间戳，其余文件保持复用。该差异由全量同步链首次检出并随 r6 发布。
- **XI vehicleAbilities（r7）**：车辆 XML 的 `<extras>` 同时承载普通外部配置与 XI 技能；
  导出器只保留客户端 item 目录中带 `<isVehicleAbility>` 的标签，写入 modules 的
  `vehicleAbilities`（5 辆：BZ-79 `rechargeableNitro`、432U `combatFrenzy`、KR-1
  `rammingConfiguration`、Black Rock `burstMode`、XM69 `steadyAimSystem`），并补
  `gameVersion`；`sync_preview_research.py` 对这 5 个绑定 fail-closed 校验。
- **生产已上线 r7**：`releases/t11p2-20261106-r7`（`content_digest sha256:f5a891f5…`；相对 r6 仅
  `research/modules/{china,usa,ussr}.json` + `research/meta.json` 4 文件，新增上述
  `vehicleAbilities`；r6（`ed940dfb…`，strings/meta）、r5（`1ec79041…`，42 个模块耐久参数）、r4（`1dcf3221…`）、
  r4-xi-items（`2820bbff…`）、r3（`3c0a4b62…`）、r2（`89b5cc64…`）、旧
  `t11p2-20261106`（`ea489ff1…`）与首发 `t11p2-20261105` 均保留可回滚），dataset
  通道为 `supertest`（超测服，显式选择）+ `11.21.0`（现役基线；default 于 2026-11-14
  移交 `11.21.0_1`）；`11.22` 通道于 2026-11-26 随正式版上线并接任 default（见 §5.2）。旧通道
  `11.21.0-t11-preview` 已 `dataset.sh unlink` 下线；`tank-burst-dpm-20261104`
  release 保留作超测通道回滚。弹种表 2090 → **2099**（+9 个新弹种 ID）。
- **XI 研发界面定位（2026-11-07，客户端 UI 事实）**：XI 车在车库车辆详情的升级页签
  （`TankImprovements/Tab/UpgradeProgression` = **AUGMENTS**）不是 1-10 的 ModulesTree
  模块研发，而是独立界面 `Data/UI/Screens3/Lobby/Inventory/TankProgress/UpgradeProgression/`
  （`UpgradeProgression.yaml` 96×96 网格矩阵 + `UpgradeAlternativeGroup*` 三选一增强组 +
  `UnlockUpgradeDialog` 经验解锁对话框；父屏 `TankUpgrades.yaml`，右侧 VehicleParamsPanel
  mode=`eTankParamsMode.UpgradeProgression`）。数据面 = 车辆 XML `<upgradeProgression>`
  （matrix rows×columns、nodes 的 id/techName/nodeType/xpCost/gridPosition/requiredNodes/
  attributes、`alternativeMechanicGroups` 组：xpCost/gridPosition/requiredNodes/
  alternativeNodes[3]）+ 全局 `XML/item_defs/vehicles/common/tank_upgrade_attributes.xml`
  （98 条属性定义：modifier/script/params/icon/titleKey）。与 1-10 的差异：**无模块研发/
  无银币购买步骤**，每个节点直接消耗经验（战斗经验 → 全局经验 → 精英经验，金币按
  `eliteToFreeXpConversionGoldRate=25` 兑换，对话框绑定表达式 `battleXpNeeded =
  min(tankXp, xpCost)` 等纯函数给出三态 FreeXp/EliteXp/NotEnoughXp，不足时按钮转
  `ProceedToStore`）；前置未研发时解锁报 `UnlockErrorDialog`（"Research all previous
  modules."）；节点渲染 COMMON=圆（r32）/ MECHANIC=45° 菱形（r8，notable 推断对应
  `NODETYPE_MECHANIC`），备选组安装后三枚六边 augment 节点（`t11_augment_*` 贴图）
  竖排右侧扇出，选中其一为该机制永久选择（组 26000–50000 XP；单车节点总消耗实测
  28–36.4 万 XP）。本版 strings 仅 7 条 `UpgradeProgression/*` 有文案（zh-Hans 亦为英文），
  `TankUpgrade/Attribute/*` 与组名/描述键未本地化（客户端原样显示原始键）。连线布线
  （正交 L、箭头方向）由客户端原生 VM 计算、数据层无路径坐标，属复刻推断；全量
  46876 个 ZIP 成员清单与界面/图标/贴图提取工具在 gitignored `tmp_analysis/`
  （`list_zip_members.py` / `fetch_upgrade_ui.py` / `fetch_upgrade_assets.py` /
  `build_replica_data.py`，产物 `.t11p2/ui_progression/`）。
- **XI 研发界面布局字段导出（2026-11-08，契约增量）**：`export_research_loadout.py` 的
  `upgradeProgression` 导出新增研发树布局事实——`matrix {rows, columns}`、节点
  `gridPosition [row,column]` / `xpCost` / `requiredNodes`（techName，导出时解析校验
  并做无环检查）、组 `xpCost` / `gridPosition` / `requiredNodes`。fail-closed：
  COMMON/MECHANIC 节点缺 gridPosition/xpCost、ALTERNATIVE 带这两者或 requiredNodes、
  格位越界、前置不可解析或成环一律报错（`tools/test_upgrade_progression.py` 覆盖三个
  反例）。消费方 = WotbTools `TankAugmentTree.vue`（XI 研发界面复刻，2026-11-08 起
  随 wotbVersion 4.9.0 发布）；旧消费方（stock/top 投影）字段全为增量，不受影响。
- ⚠️ 组包教训（`cp -al` 后的覆盖必须断链）：本地组包曾用普通 `cp` 覆盖硬链接共享
  inode，把基线包的 pb/tank_cache/research/manifest/version 一度写穿成 t11p2 内容
  （`version.json`/`manifest.json` 两侧 stamp/refresh 轮流互写）；已从仓库源/git HEAD
  **断链恢复**（rm 后重写），双包 `verify --full` PASS。生产不受影响（上传发生在污染
  前，主机侧 manifest/version/文件三方 sha 核验一致）。2026-11-07 主机复发同型事故：
  `asset_release.py` 的 `write_json` 原地 `write_text`，在 `cp -al` 克隆的 r8 上
  stamp/delta 把 r7 的 `version.json`/`delta.json` 一并改写；已断链恢复（catalog 快照
  回填 + manifest_sha256 实测校验），`write_json` 改 temp + `os.replace` 原子替换并配
  硬链接回归测试。任何往 release 树写元数据的工具都必须换 inode，不能原地截断。

**产物与边界（t11b 历史）**：

- `release/asset_pack_t11_preview/`：11.21 现役包 + 2 辆 = **740 辆**；
  `data_version` = `release/11.21.0+t11-preview`、`tank_count=740`；manifest 5780 件。
- `release/asset_pack_t11_preview_delta/`：**30 件**变更/新增（含 manifest 与 8 件
  0.01mm 精度补差），**14.9 MB**；用于在 Alibaba host 的现役 release 上做“硬链接复制 +
  覆盖”，不重传全包。线上 `initial-20261019` 与本地基线仅差这 8 个 `tank/{id}.json`
  （6.3→6.35、15.9→15.87），并入后 manifest 逐文件自洽（预检 0 mismatch）。
- **已上线 `assets.wotbtools.com`（历史）**：该 release 曾作为 `current`；当前
  `current -> datasets/11.21.0`（release `11.21.0-20261106-r2`，5965 件 / 4433.0 MB，
  738 辆）；超测通道 `supertest` 为显式选择（release `t11p2-20261106-r3`，743 辆）。
  `t11-preview-20261029-techtree` 由
  `t11-preview-20261027-research-t11` 硬链接复制 + **9 件 `research/tech_tree/*.json`**
  组成（9 国科技树坐标 + 整车研发边，含 11.22 XI 预览节点）；manifest **5920 件 /
  4430.1 MB、0 mismatch**，`delta.json` 9 件，公网 9 个文件逐文件回拉 sha256 一致，
  `deploy/assets/verify.sh` PASS。
- **上一代 `releases/t11-preview-20261027-research-t11`（保留回滚）**：由
  `t11-preview-20261027-research-all` 硬链接复制 + **3 件 `research/`
  增量**组成（`meta.json`、`modules/china.json`、`modules/ussr.json`）：
  BZ-79（15153）与 Object 432U（27905）的逐车模块并入现有国别文件（china 57 /
  ussr 105，合计 740 辆）；每辆预览车带 `gameVersion`，`research/meta.json` 增
  `preview` 清单与 `previewGeneratedAt`，文件级 `meta.gameVersion` 仍描述 11.21
  主数据集。manifest **5911 件 / 4430.0 MB、0 mismatch**，`delta.json` 3 件；旧
  `t11-preview-20261027-research-all` / `research-modules` /
  `t11-preview-20261022-destructibles` / `t11-preview-20261022` / `initial-20261019`
  均保留回滚。WotbTools 端模块经 assetProvider 懒加载（不随 bundle）；本地验收：
  `node scripts/serve_asset_pack.mjs 8124 release/asset_pack_t11_preview`
  （或本地重建包），前端
  `?assets=http://127.0.0.1:8124&view=agent-tankopedia&tank=15153`。
- **预览车模块导出**：`tools/export_research_loadout.py` 支持预览客户端 Data 根与
  增量 bridge，只改逐车模块、不重导全局数据：
  `--game-data <preview Data root> --bridge data/preview_tank_id_bridge.json
  --modules-only --merge`。`--merge` 保留既有国别文件里的全部车辆，仅覆盖/新增本次
  导出的车；逐车 `gameVersion` 是数据来源权威，`meta.preview` 汇总预览车清单。
  bridge 中任一 `(nation, stem)` 未落到输出（拼错/缺文件）时导出器直接失败，不静默成功。
  预览 ZIP 的 `Strings/*.yaml.dvpl` 对部分新模块只有占位键（值等于键本身），
  导出器仍按原样保留 `name_*`（前端回退 stem），**不臆造显示名**。
- **科技树 XI 节点（2026-10-27）**：预览客户端的 `Configs/TechTree/{nation}_tree.yaml`
  含 8 个 XI 新登记位（BZ-79 `[11,3]`、Object 432U `[11,8]` 已实装；`R228_KR_1`/
  `A183_XM69_Hacker`/`G189_Hirschkafer`/`G187_Taschenratte`/`J77_Ho_Ri_4`/
  `F135_AS_XX_40_t` 只登记、无车辆定义）。`tools/fetch_t11_techtree.py` 对该 ZIP 做
  **ZIP64 central directory + HTTP Range 按需提取**（不下载 20.67 GB；实测 ~7 MB）：
  默认产出 `data/research_t11_preview/tech_tree_extra.json`（9 国树坐标 + 中/苏
  list.xml 的 XI 车事实 + preview bridge 对号的 tankId）供
  `export_research_loadout.py --with-research-graph --tech-tree-extra` 合并；
  `--data-root <dir>` 额外物化**最小预览 Data 根**（version + 两国 Strings + 两车的
  XML/components/Parameters，23 文件）——20 GB 解包删除后 `--modules-only --merge`
  仍可复现。导出合并规则：主数据集（11.21）坐标优先，预览树只**新增** stem；定义车
  进 `nodes`（`preview: true`），未定义的 6 个进 `pending`（只有坐标，不造名称/价格）。
  注意：全量重导 `--with-research-graph` 会把 china/ussr modules 冲回 11.21 集合
  （740→738）——导出器现对已含 `preview` 合并的输出目录直接报错；正确工序：
  临时目录全量导出 → 复制 `tech_tree/` → 重跑 `--modules-only --merge`（见
  data-inventory §配置器数据）。
  预览模式只读 Data 子树：`version.txt`、`Strings/{en,zh-Hans}.yaml.dvpl`、
  `XML/item_defs/vehicles/{nation}/{list,<stem>}.xml.dvpl` 与
  `components/{chassis,turrets,guns,engines,radios,fuelTanks,shells}.xml.dvpl`、
  `3d/Tanks/Parameters/{nation}/<stem>.yaml.dvpl`（从 ZIP 的 `app/Data/` 去前缀
  落到临时根目录即可；无需整包 19 GiB）。


**口径注意**：

- 超测数据，非正式服；只在独立预览包，不并入 `data/tanks.pb`/`tank_cache.json` 的
  11.21 现役数据（WotbTools 生产资产 origin 已切到该独立 release）。
- 图标是预览包占位图：两辆的 128² 基础图与 256² `@2x` 逐字节相同；`crops.json` 按
  128×128 记录（不是现役 256×128 画布）。
- BZ-79 第二弹种 XML 名/icon 为 HEAT（`_152mm_HEAT_Po_152ZPL`、`he_premium`），但
  `<kind>` 写 `HIGH_EXPLOSIVE`；现提取链按 `<kind>` 得 `type_id=3`、`type=he_premium`。
  两者矛盾，接入穿透判定前必须确认，不能静默按 HE 或 HEAT 处理。
- HP 口径：`tank_cache`/`tank_data` 的 `hp` = 车体 + 炮塔（2770 / 2260）；
  `configs[].hull_hp` = 车体（2170 / 1760）。

### 2.8 炮声资产 ← 客户端 WwiseSound（3D 回放音效，2026-11-14）

**来源**（与 §2.6 同一 Data 根，Steam 客户端实测）：

| 文件 | 内容 | 用法 |
|---|---|---|
| `WwiseSound/SoundbanksInfo.json.dvpl` | Wwise 事件 → 媒体清单（事件名/衰减/时长/`ReferencedStreamedFiles`/`IncludedMemoryFiles`；媒体 `Id` 与 `Path` 文件名尾部 `_XXXXXXXX` 十六进制同域） | 事件闭集与媒体对账的权威表 |
| `WwiseSound/weapon.pck.dvpl` | AKPK 容器：103 个流式媒体（含小/中口径与 auto 炮声） | `.wem` 本体 |
| `WwiseSound/weapon_basic.pck.dvpl` | AKPK 容器：78 个流式媒体（主炮/大炮/巨炮层） | 同上；**两 pck 缺一即 3p 媒体不全** |
| `WwiseSound/weapon.bnk.dvpl` | 内嵌 105 个记忆体媒体 | 本管线不消费（3p 事件全部走流式） |

**AKPK（`.pck`）布局**（`eXpl0it3r/bnkextr` 的 `pck.bt` 契约；Python 侧
`export_gun_sounds.parse_akpk_streams` 与之一致）：

```
AKPK | headerLength u32 | version u32 | languagesLength u32 | banksLength u32 | streamsLength u32
[externalsLength u32 当 headerLength != 16+前三者和]
LANGUAGES{ count, {nameOffset,id}[], UTF16 names }
FILE_TABLE banks{ count, entry[]{id,blockSize,length,startBlock,languageId} }
FILE_TABLE streams{ 同上 }   ← .wem 索引在这里
绝对文件偏移 = startBlock * blockSize
```

**媒体编码**：`.wem` = RIFF/WAVE 容器 + **Wwise Vorbis**（`fmt` tag `0xFFFF`，
44.1 kHz；实测 monaural）。转换链：`vgmstream-cli <wem> -o <wav>` →
`soundfile`（libsndfile）编码 **OGG Vorbis**。

**事件闭集**（3D 回放只消费 3p；1p 车内视角不导出）：

```
play_wpn_{small|mid|main|large|huge|huge_extra|auto}_3p
```

- 全部 `MaxAttenuation = 500 m`（超过即不发声）；
- 每个事件按**距离分层** Close / Mid / Far，每层 3–5 个随机变体 →
  7 类 × 3 层 = **75 个流式媒体**（实测全覆盖；两 pck 合计 181 个流式媒体）；
- 客户端在 Wwise HIRC 内按距离切层的**阈值未取证**——当前消费方固定 close 层 +
  WebAudio 距离增益（产品近似，见 WotbTools `scene/playback/gunfireAudio.ts` 头注释）。

**炮 → 音效等级映射**（客户端文件级声明，不做统计推断）：

- 车辆 XML 炮元素 `<effects>wpn_shot_*</effects>`（内联优先、共享
  `components/guns.xml` 回退，与 `extract_vehicles` 同一 `DefResolver` 合并规则）；
- `_mb` 后缀 = 同等级变体标记，消费方并入同一等级事件；
- 全量实测（2026-11-14，738 车）：**736 车 / 1553 炮**有映射，
  覆盖 1557 个「local id + effects 双全」炮槽位中的 1553；
- 未映射（fail-closed 报告、不入表）：`wpn_Oth50_STT`（彩蛋车）、
  `shot_watergun_auto` / `shot_watergun_main`（水枪）、`shot_atgm`（导弹）各 1。

**输出**（`release/asset_pack/sound/wpn/`，随资产包发布，`release/` 整体 gitignored）：

| 文件 | 内容 |
|---|---|
| `{class}_{close|mid|far}_{nn}.ogg` | 75 个 OGG（实测合计 ≈3.8 MB），`nn` = 客户端变体序号 |
| `index.json` | `{class: {layer: [file, ...]}}`——消费方按表取文件，不猜命名 |
| `gun_class.json` | `{tank_id: {gun_local: "<effects tag>"}}`（736 车） |

**工具与依赖**：

- `tools/export_gun_sounds.py`（pck → wem → wav → ogg + `index.json`）——
  需要外部 `vgmstream-cli`（`--vgmstream` 或环境变量 `VGMSTREAM_CLI`；仓库不内置），
  以及 Python `soundfile`；
- `tools/export_gun_class.py`（车辆 XML → `gun_class.json`，无外部依赖）；
- 两者默认 Data 根同 `extract_vehicles.GAME_DIR_CANDIDATES`。

**边界**：

- 音频是 Wargaming 资产；公开发布口径已由产品侧裁定为发布（2026-11-19 随三现役 release 原地补发进 manifest，77 件对象硬链接共享，digest 见 release-log.jsonl `gun-sound-assets` 条目）。
- 两 pck 的其余流式媒体（UI/语音/坦克引擎等，181 − 75 = 106 个）不在事件闭集内，不导出。
- `play_wpn_damaged_1p` / `play_wpn_shell_last` / `play_wpn_shell_penult`
  无流式媒体（或仅 1p），不属 3p 闭环。

### 2.9 UI 单图元素 ← 客户端 Gfx（国家旗帜 / 勋章 / 技能图标，2026-11-25）

**模块与乘员状态**：`tools/export_ui_elements.py --group battle-damage` 使用客户端
`Gfx/UI/DamagedModules/` 下的 `DamagedModulesDamageTankIcon@2x` 与
`DamagedModulesDamageCrew@2x` 图集。保留黄色受损帧、红色损坏帧的原像素和透明画布偏移，
输出到 `ui/battle-damage/{部件}-damaged.webp` 与 `{部件}-destroyed.webp`。
两侧履带共用一组图标，各乘员角色保留原图形。

**其他资源形态**：下列资源是 `*.packed.webp.dvpl`，DVPL 壳内就是 RIFF/WEBP 裸字节
（VP8X，含 alpha）——**剥壳即得、无需重编码**，与 §2.5 坦克封面同一口径
（DVPL 校验契约见 §5.3）。`@2x` 是客户端独立资源，按原名保留。**枚举与读取经 DLC
覆盖层**（`%LOCALAPPDATA%/wotblitz/packs` 优先，见 §5.4）：本机 11.21.0_1 实测 2 个
`Gfx/Lobby/icons/icon_halloween_l[*].packed.webp.dvpl` 覆盖项（字节与 `Data/` 相同），
`_export_status.json` 逐条记 `overlay: true`。

| 资源组 | 客户端目录 | 文件 | 独立资源 | 内容 |
|---|---|---|---|---|
| `flags` | `Gfx/Lobby/flags` | 284 | 142（142 对 `@2x`） | 国家/子国家/金币旗帜，9 种角色前缀 |
| `medals` | `Gfx/Lobby/medals` | 360 | 180（180 对） | 勋章 / 奖励图 |
| `crew-skills` | `Gfx/UI/CrewSkillIcons` | 40 | 20（20 对） | 乘员技能图标 |
| `ribbons` | `Gfx/UI/RibbonsLobby` | 4 | 2（2 对） | 战斗结果缎带 |
| `tournament` | `Gfx/UI/Tournament` | 106 | 53（53 对） | 锦标赛元素（含 `markOfMastery1–3`） |
| `lobby-icons` | `Gfx/Lobby/icons`（递归） | 867 | 437 基础 + 430 `@2x` | 大厅通用图标（货币/设置/强化树/机制等） |

**旗帜角色**（`flag_<角色>_<sprite>`；sprite 全集 = 9 国 `usa/germany/ussr/uk/japan/china/
france/european/other` + 7 子国家 `finland/poland/sweden/italy/australia/canada/czech`
+ `gold`）。尺寸逐角色固定，`@2x` 恰为 2 倍：

| 角色 | 资源数 | 基础尺寸 | 客户端消费点（`Data/UI` 实测引用） |
|---|---|---|---|
| `carousel` | 17 | 256×128 | 车辆卡片 / 商店 / 宝箱（`ChestVehicleItem`、`OfferVehicleItem`、`OfferedTankCell` 等 7 份） |
| `event` | 15 | 256×512 | 剧情步骤（`Story/Components/Steps/Line.yaml`） |
| `filter` | 9 | 128×64 | 车库国家筛选（`NationFilterButton.yaml`） |
| `notification` | 16 | 128×128 | 新闻通知（`NewsNotificationCell.style.yaml`） |
| `profile-stat` | 9 | 32×32 | 个人战绩（`Profile/Common/VehicleNation.yaml`） |
| `tank-node` | 17 | 256×64 | 奖励 / 车辆卡片节点（`RewardBig`、`Vehicle` 等 11 份） |
| `tank-node_I` | 17 | 256×128 | 科技树/奖励长节点（`RewardBigContent`、`flagPath` 分支） |
| `tank-tree` | 9 | 64×64 | 侧栏科技树 / 教学（`SidebarTanksTreeMenu.yaml`、`NationItem.yaml`） |
| `text` | 17 | 32×16 | 小旗（`TankInfo/NationFlag.yaml` → `flag_text_<sprite>`） |
| `tutor-tank` | 16 | 512×256（`@2x` 1024×512） | 训练 / 商店背景（`SimpleContent`、`Repeatable` 等 6 份） |

国家选择按钮的 `bg-frame` 0–7 顺序见
`UI/Screens3/Lobby/Common/FlagButton.style.yaml.dvpl`（usa/germany/ussr/uk/japan/china/
france/other）；`NationFlag.yaml` 的 `nationSprite`/`subnationSprite` 是 sprite 名的
权威映射。**不做名称猜测**：输出名 = 客户端资源名，语义由这些 yaml 的显式绑定决定。

**输出**（`--out` 默认 `data/cache/ui`，本地缓存、gitignored）：

```
data/cache/ui/<group>/<客户端相对路径去掉 .packed.webp.dvpl>.webp
data/cache/ui/_export_status.json   # client_version / total/done/unchanged/failed/finished
                                    # + 逐文件 src/out/bytes/sha256/width/height（overlay 可选）
```

2026-11-25 实测（客户端 `11.21.0.1235_7376187 release/11.21.0`）：6 组 **1661 件 /
20.8 MB（逻辑字节；`du` 磁盘块占用 24 MB），0 失败**，逐文件与 DVPL 解包字节
100% 一致（1661/1661）。

2026-11-26 复测（客户端 `11.22.0.1379_7407169 release/11.22.0`）：**1665 件 / 19.8 MB，
0 失败**；相对 11.21 仅新增 4 件（`lobby-icons/icon_garagegear_m[@2x]`、
`icon_mark_garagegear_read[@2x]`），其余 1661 件逐字节不变（0 changed / 0 removed）。

**进资产包 / asset origin（2026-11-25 已发布）**：

- `scripts/export_asset_pack.py` 把 `data/cache/ui/**` 复制为包内 `ui/**`（按组白名单
  只收 `*.webp`；缺目录或空组 fail-closed，避免静默发布“没有旗帜”的包）。
- 发布到 Alibaba origin（`https://assets.wotbtools.com`）：两个 11.21 dataset 全量随包，
  超测 dataset 只补 WotbTools 实际消费的 34 条；基线 release 的全部既有条目与 UI 条目
  一起由对象库物化（无字节复制）：

| dataset | 新 release | 基线 release | manifest 条目 | content_digest |
|---|---|---|---|---|
| `11.21.0` | `11.21.0-20261125-ui1` | `11.21.0-20261106-r2` | 7810（6149 + 1661） | `sha256:0a3f619a…` |
| `11.21.0_1` | `11.21.0_1-20261125-ui1` | `11.21.0_1-20261114-r1` | 7817（6156 + 1661） | `sha256:f69f70f8…` |
| `11.4.0.138-r5` | `t11r3-20261125-ui3` | `t11r3-20261114-r7-ballistics` | 6244（6210 + 34） | `sha256:7ad865c2…` |
| `11.22.0` | `11.22.0-20261126-mechanics1` | `11.21.0_1-20261125-ui1` | 7843（11.22 全量 + 1665 ui） | `sha256:7edf65be…` |

- **超测补到 34 条并用预览源核对**：WotbTools 坦克目录实际消费的是 27 张国旗
  （3 `flag_carousel_{germany,usa,china}@2x` + 6 `flag_text_*@2x` + 9 `flag_filter_*@2x`
  + 9 `flag_tutor-tank_*@2x` 封面布旗）与 7 张类别/车种图标（3 category + 4 type）。
  ui2 已有 22 条；ui3 再补 12 条（9 cover + 3 filter），这 12 条从 11.4.0.138 预览 ZIP
  按 Range 取成员、DVPL 解包后与 11.21 提取结果 **12/12 字节一致**（此前 22/22 已核，
  合计 34/34），因此直接复用既有对象（`import` added 0 / reused 12，**零新增字节**）；
  其余 `ui/**` 未发布到超测（消费方未使用，也不按 11.21 猜测预览内容）。
- **去重**：1661 个包内路径只对应 **1648 个唯一对象（20.7 MB）**，13 个同内容路径
  （`tournament/tabpanel` 6、`lobby-icons` 5、`medals` 2、`ribbons` 2）硬链接同一对象；
  两个 11.21 release 共享这 1648 个对象，第二个 dataset 零新增字节；超测 34 条同样命中
  既有对象。发布后对象库 **8872 个对象 / 5307 MB**，38 个 release 逻辑 169322.1 MB
  （去重 96.9%）。
- **验证**：四个新 release `asset_release verify --pack --full` PASS（739 / 738 / 747 辆）；
  `asset_store verify --full --links` PASS（231955 条路径 / 8869 个对象）；
  `dataset.sh verify` PASS；公网 `versions.json` 指向最新 release，两个 11.21 dataset
  各抽 5 条 `ui/**`（含 `@2x`）逐字节 sha256 一致（10/10），超测新增 12 条公开回读
  sha256 与本地 36/36 一致（3 dataset × 12 条），预览 ZIP 实测 12/12。
- 消费路径 = `/ui/<group>/<客户端资源名>.webp`（如 `/ui/flags/flag_text_usa.webp`）；
  **WotbTools 已接入**（2026-11-25，`wotbVersion` 5.7.2）：坦克目录的 34 条素材
  （22 图标 + 9 封面布旗 + 3 filter 补全）改由 `assetProvider.url(remote)` 取用；
  列表卡片与详情封面用 `flag_tutor-tank_*` 作整幅背景（位于坦克图下层、不遮挡坦克），
  筛选控件统一用 `flag_filter_*`；`common/research/icons/**` 未改（另行裁切/重编码，
  与 `ui/**` 0 字节重复）。
- **已用内容核对（WotbTools 随包副本）**：`frontend/src/assets/tank-catalog/sources.json`
  已内置的 **34 条客户端素材**（3 `flag_carousel_{germany,usa,china}@2x` + 6 `flag_text_*@2x` +
  9 `flag_filter_*@2x` + 9 `flag_tutor-tank_*@2x` + 3 `icon_tank-{normal,premium,collectible}@2x` + 4
  `icon_tank-class_*@2x`）与 `ui/**` 对应文件 **sha256 34/34 一致**，远端路径分别是
  `/ui/flags/…` 与 `/ui/lobby-icons/…`。**WotbTools 已改为远端取用并删除全部 34 条随包副本**（含旧版
  用户素材 `nation-{usa,china}.webp`；2026-11-25，`wotbVersion` 5.7.2；bundle 无 `tank-catalog` 图片）；
  `common/research/icons/**` 170 张与 `ui/**` **0 个字节重复**
  （技能/物品图标是另行裁切/重编码的派生物，不存在内容去重空间）。

**工具**：`tools/export_ui_elements.py`（`--group` 可重复 / `--all` / `--list`；DLC
覆盖层优先）；回归 `tools/test_export_ui_elements.py`（webp 头解析、剥壳同字节、坏 payload
fail-closed、幂等、组目录白名单、DLC 覆盖/新增）。图集资源（`InventoryIcons/`、
`DamagedModules/` 等的 `texture0.packed.webp.dvpl` + `*.txt.dvpl` 切片描述）**不在本工具
范围**——消费方需按 §2.6 的图集链自行切片。

### 2.10 车辆机制（TankMechanics）← 客户端 Parameters + Strings/覆盖层（2026-11-26）

**逐车机制清单（权威）**：`Data/3d/Tanks/Parameters/<nation>/<stem>.yaml.dvpl` 的
`mechanics:` 流式列表（客户端 hangar `VehicleParamsPanel` 消费的
`vector<eGameplayMechanics>`）。现役 11.22 客户端 771 份 Parameters 中，17 个未进桥表的
stem（14 个教学 bot + `Cz30_TBT`、`GB144_Cutter`、`Oth99_Relic`）带 19 条声明被跳过；
导出到资产包的是 **187 辆 / 15 种 / 206 条机制声明**：`LTCamo` 120、
`AlteredSpotDuration` 13、`InternalTrack` 13、`ReserveAmmo` 13、
`ShotDispersionStabilizator` 12、`ImprovedDetection` 9、`MovableArmor` 6、`TrayShell` 6、
`WithoutCrew` 3、`DesertPower` 2、`ATGM` 2、`DraculaTrack` 2、`NotDamageModuls` 2、
`DoubleShot` 2、`TripleShot` 1（客户端原始 YAML 口径为 225 条，差额即上述未桥接 stem）。
条目除 `name` 外可带 `localizationValues`（客户端已算好的 `%(ParamNameN)` 文案参数；当前
只有 TrayShell 使用）与业务字段（如 DesertPower 的 `provision`）。

**TrayShell（突击弹）× 6**：`Pl120_Wz61_Ussar`（23169 Husarz）、`Pl27_SDP_Wz_66T`
（19841 SDP wz 66 Grom）、`Pl28_SDP_Wz_60`（19329 SDP 60 Gonkiewicza）、
`Pl29_NC_Wz_70T`（19585 NC 70 Błyskawica）、`Pl30_SDP_Wz58T`（19073 SDP 58 Kilana）、
`R121_KV4_KTT`（28417 KV-4 KTTS）。车辆 XML 的 `<guns>/<extras><trayShell>` 给出
`kinds=ARMOR_PIERCING_CR` 与 4 段 `{distance,factor}`：`50/1.4、120/1.2、200/1.0、
720/0.8`（同车所有炮副本一致）。`sector.distance` = 该段**上界**（文案 “50 m or
less”）；最后一段的 720 是最大射程，倍率从上一段边界（200 m）起算；只对 kind 命中的
APCR（标准/金币）生效。导出器把 4 段结构折算成 `ParamName1..10`，与 Parameters 的
`localizationValues` **逐字比对**，不一致即 fail-closed。

**机制文案**：`Data/Strings/{en,zh-Hans,ru}.yaml.dvpl` 的 `TankMechanics/<Name>` /
`...Description`（15 组标题 + 13 组说明），缺 `MovableArmorDescription` 与
`TrayShellDescription`，由**运行时本地化覆盖层**补齐——客户端从
`https://stufficons.wgcdn.co/localizations/<lang>.yaml` 下载到
`%LOCALAPPDATA%/wotblitz/DAVAProject/cache/localizations/`。导出时剥除
`%(highlight_start/end)`、`%%` 还原为 `%`，`%(ParamNameN)` 保留给前端替换。
`AlteredSpotDuration` 的文案键是 `ReducedSpotDuration`（客户端 UI
`TankMechanicsButton.yaml` 的 `mechanicsTitle` 映射；其余同名；未知枚举 fail-closed）。

**产物与消费**：

- `python tools/export_tank_mechanics.py`（`--fetch-localizations` 可下载三语覆盖层）→
  `data/tank_mechanics.json`：`mechanics`（15 种 × 三语标题/说明 + 文案键 + 来源
  sha256）+ `tanks`（187 辆，按 tank_id）。
- 打包器复制为包内 `data/tankMechanics.json`（缺文件 fail-closed）。
- Rust `tank_configs.rs` 读同一文件，把**车级** `mechanics` 原样注入
  `tank/{id}.json` 顶层（无机制省略；不复制进 config）；WotbTools 坦克百科详情头卡的
  机制标签（点击弹窗）按当前语言渲染，装甲查看器用 TrayShell 的 `sectors` 按交战距离算伤害。
- **origin（2026-11-27）**：dataset `11.22.0` → release `11.22.0-20261126-mechanics1`
  （基于 r3；7843 件，delta 188 = 187 辆 tank + `data/tankMechanics.json`；digest
  `sha256:7edf65be…`）。`asset_release verify --pack --full`、`dataset.sh link`、公网
  188/188 文件 sha256 与 WotbTools `deploy/assets/verify.sh` 均 PASS。
- `tools/test_export_tank_mechanics.py` 锚定 15 种机制、6 辆 TrayShell 的分段/参数与
  三语文案；Rust 单测 `tank_mechanics_follow_client_parameters` 锚定 28417 / 28689 /
  无机制车。

**边界**：机制文案是客户端 UI 文案，随客户端版本变化；新增机制/改文案必须重跑导出并
显式补 `MECHANIC_TEXT_NAME`（未知枚举 fail-closed）。TrayShell 段数固定 4（文案模板
10 个参数）；出现别的段数必须同步扩展文案模板与前端渲染，不得截断。

---

## 三、`tank_id` ↔ 游戏模型名的桥（可由客户端重建）

`tank_id` 是 WG 图鉴分配的编号（T-34 = 1、M4A3E2 = 10017），回放 `battle_results` /
`ARENA_INFO` 里用的就是它；提取时要定位 `vehicles/{nation}/{model_name}.xml.dvpl`，
必须把 `tank_id` 换成 `model_name`。

**桥的现状**：`data/tank_id_bridge.json`（738 条）由 `tanks.pb` 导出（`--emit-bridge`）；
**并可纯客户端重建**——`Data/XML/item_defs/vehicles/<nation>/list.xml` 每个车辆条目的
`<id>` 是国家内局部 id，全局 id = `(局部 id << 8) | 国家基数`（与 guns/shells 同一编码，
国家基数见 `tools/extract_vehicles.py::NATION_LOW`）。全量实测与 pb 导出的桥表
stem/nation 逐条一致，另多出 **20 辆** BK 没有的车（教程 bot、超测/开发车）。
工具入口：`python tools/extract_vehicles.py --emit-bridge --from-client`。`slug`（BK 专有）
无消费者，可留空——文件定位一律用 `stem`（游戏模型名）。

补充事实（全量扫描定界）：客户端**静态文件不含现成的 tank_id 表**——Data 下 31,516 个
文本容器按"已知 tank_id 字面量 ↔ 模型名共现"搜索 0 命中；`tank_id` 由 WG 服务器在车库
协议中下发（`wotblitz.exe` 协议字段名表 + 运行期缓存 `base_stuff_Asia.dat` 双向佐证），
客户端在运行期才知道。`tanks.pb` 每条坦克的主消息内 **field 1 = tank_id、field 32 =
游戏模型名**并列（field 2 = `dev_name` 是 slug，**不能用于文件定位**）。

---

## 四、间隙甲（spaced）判定规则（权威）

实测确认，与 BlitzKit 在板集一致处 **100% 吻合**（hull 729/729、turret 542/542、
gun 600/600）。规则共三条：

1. `plates[N]` = `<armor_N>` 的数值，**省略 0 厚板**——对齐 BlitzKit 的 pb 序列化器省零值语义
2. `spaced` = { N | `<armor_N>` 元素内含 `<vehicleDamageFactor>` 子节点 }，**零厚板保留**
3. `primary` = `<primaryArmor>` 的板列表，按位置映射到 front / sides / rear

**第 2 条的零厚板细节容易踩**：`plates` 是 map，零值被 pb 序列化器省略；`spaced` 是 id
列表，没有零值可省，所以同一块零厚板会"不在 plates 里、却在 spaced 里"。典型样例是
BT-2（1025）：`<armor_8>0<vehicleDamageFactor>0.0</vehicleDamageFactor>`，BlitzKit 的
`plates` 无 8、`spaced` 有 8。若在比对时把零厚板从 spaced 一并排除，会得出"BlitzKit
规则更宽"的错误结论。

---

## 五、运维：提取链与资产面发布

### 5.1 提取链的增量陷阱

- `extract-game` / `update-data` **默认只补缺失文件**（`out_path.exists() && !force` 即跳过），
  已存在的失效文件永远不会自愈——因外部约定变更导致的失效必须靠 `extract-game --force` 全量重跑
- `data_version.json` 只记一个 `game_data_updated_at`，从外部看像全量刷新过，实为混合版本
- 判定数据是否陈旧的**可靠指纹**：文件最后被哪个提交写过（`git log --name-only -- data/game_data/`），
  或批量统计 `gun.spaced` 非空率。注意 `hull_position` 为零值属合法，**不能当陈旧标志**
- `data/shell_kinds.json`（弹种反解表，`dump-shell-kinds --out` 产物）是 **tanks.pb 的直接
  派生**：每次 pb 刷新后必须同批重导，否则打包器物化的 `data/shellKinds.json` 与包内 pb 脱版。
  打包器对它 fail-closed（缺源即拒绝打包），但**同版性只能靠刷新链顺序保证**——先 `update-data`
  再 `dump-shell-kinds`，同一回合完成

### 5.1b 全量版本差异与 pack 复用（2026-11-06 起）

数据版本更新不再只靠人工判断“改了什么”，而是先做**全量源清单对比**：

1. `python tools/plan_data_version.py --base <上一个默认客户端 Data/ZIP> \
   --new <新客户端 Data/ZIP> --base-version <v1> --new-version <v2> \
   --out change_plan.json --base-pack-manifest <base>/manifest.json \
   --new-pack-manifest <new>/manifest.json --strict`
   - 目录按 sha256、ZIP 按 central-directory CRC32+size 做全量比较；
   - 按路径语义分类到 `vehicle-roster` / `vehicle-components` / `vehicle-xml` /
     `vehicle-params` / `vehicle-model` / `shared-xml` / `techtree` / `strings` /
     `tank-icons` / `maps` / `map-registry` / `ui` / `unmapped`；
   - plan v2 追加 `tanks`（bridge 解析的 tank_id/kinds/files）、`maps`
     （`map_index.json` 解析的 space → keys/map_ids）、`wholeTable`、`pins`
     （bridge/pb/map_index 的 sha256）；未解析 tank/map 在 `--strict` 下失败；
   - 输出逐平面 added/changed/removed、车辆 stem、`unmappedChanged`，以及
     `missingOutput` / `orphanOutput`（配合新旧 pack manifest）；
   - `orphanOutput` 豁免发布元数据/索引与 pack 内派生件（`data/models.pb`、
     `data/tank_names.json`、`data/shellKinds.json`、`data/gunMaskSlices.json`、
     `data/data_version.json`），避免真实车型变更被派生输出误报为“无源”；
   - `--strict` 对未识别变化、未解析 tank/map 或缺产物 fail-closed，不再静默跳过。
2. `python tools/apply_data_version.py --base-pack <base> --out-pack <new> \
   --game-data <new Data> --bridge ... --plan change_plan.json [--dry-run] [--only ...]`
   - 先以硬链接克隆 base pack（`research/**` 复制，避免写穿共享 inode）；
   - `research`：调用 `sync_preview_research.py` 做 modules/items/params/devices/
     camouflage/skills/strings 全平面增量，内容相同保留原文件；
   - `vehicle-assets`：按 plan.tanks 逐个调用原 `export_tank_glb.py --tank` /
     `export_tank_suspension.py --tank` / `export_tank_tread.py --tank` /
     `export_tank_icons.py --tank`；图标默认取 `@2x`（2026-11-26 起）并重新
     `--emit-crops`，只覆盖哈希变化的文件，被移除车同步删除；审定封面目录
     （`data/tank_image_overrides`）的字节比对仍用 `--use-1x`（目录以 1x 原图为基准）；
   - `core`（整表重建、只覆盖变化字节）：从 base pack 反向物化 `work/data/`（核心
     pb/cache、game_data、cache/models 等），在 `work/` 下按原顺序运行
     `wotb-agent update-data --force` → `dump-tank-data` → `dump-shell-kinds`；
     `tanks.pb`/`models.pb`/`tank_cache` 整表重写，`game_data/{id}.json`、
     `tank/{id}.json` 全量重算后逐文件 sha256 比较，只覆盖变化项。默认 `--offline`
     复用 base pb；`--core-online` 允许更新 pb，roster/components 变化在 offline
     下 fail-closed，需先准备新 pb；
   - `maps`：按变化 space 重导 GLB/ground/光照/IBL（`export_map_glb.py --map` 等），
     逐文件覆盖；`composite_overhead.py --map` 重合成；随后**整表**重跑
     `materialize_destructible_variants.py` 与 `export_2d_basemaps.py`（用户选定），
     重建 `index.json`/`map2d`/`cover` 索引；
   - `unmapped`/未解析 tank/map/`maps.yaml` 注册表变化直接拒绝 apply；
   - `--dry-run` 只打印各 handler 命令；`--only` 可单独排障；`--keep-work` 保留
     `.work/` staging；`--gun-mask-slices` 在 pb 变化时提供同批 sidecar；
     `--render-dir` 指定俯视渲染缓存；
   - `--refresh-manifest` 后输出 `<out>.apply.json`（逐 handler reused/updated/deleted）。

核心整表格式（`tanks.pb`/`models.pb`/`tank_cache`/`shellKinds`/`gunMaskSlices`）仍按原
编码器整表重写，因为无法安全按车打补丁；但最终 pack 只覆盖哈希变化的字节，未变文件
保持 base 硬链接。逐车 GLB/悬挂/履带/图标和地图 GLB/ground 只重导变化项；地图 2D/变体
按选定口径整表重跑。`data_version.json` 追加 `base_game_version` / `new_game_version` /
`source_plan_sha256` / `changed_planes` / `coverage` / `scope`（tanks/maps/wholeTable）/
`inputs`（pins），便于回读审计。

### 5.2 资产 origin（Alibaba）增量发布流程

**当前生产 origin = `https://assets.wotbtools.com`**（Alibaba 主机 `ali-sh-asset-01` /
47.101.141.111，`/srv/wotb-assets/current -> datasets/<default-id>`，dataset 再指向不可变
`releases/<release-id>`）。Web 与新 Android 都读这里；COS 桶
`wotbtools-assets-1478073677` 只保留给旧 APK 与临时回滚（legacy，见文末）。

发布链固定为 **重打包 → 俯视合成 → 2D 底图 → 变体目录物化 → `--refresh-manifest` →
新 release 增量覆盖 → 主机重算 manifest/校验 → 原子切 `current`**。`--refresh-manifest`
是必需的：合成器在打包之后改写 `ground.webp`，变体工具还会新增目录；不重算则 manifest
条目与包内件不一致。朝向契约、重烘与读回校验见 §5.5。

**变体目录物化**（2026-10-22 起）：
`python tools/materialize_destructible_variants.py --pack release/asset_pack --map-index map_index.json`
——多变体 space 的 lka 是每变体一张分段表，映射确有差异的变体（当前 7 个：
`medvedkovo_03`、`amigosville_03`、`rudniki_01/02/03`、`canal_01`、`neptune_02`）必须
有独立 `map/<key>/`；共享资产用硬链接，index 的该 map_id 指向本 key。其余 12 个变体
分段表与基础变体一致，共用基础目录。工具按 `instances`（含 serverId）逐项比较，
只物化真正不同的变体；不靠内容统计，也不改动共享资产的字节。

**发布（Alibaba）**：

1. 本地完成打包链并用 `--refresh-manifest` 重算；记录变更文件清单（只传这些）。
2. 把变更文件 `scp` 到主机临时目录（如 `/srv/wotb-assets/incoming-<batch>/`）。
3. 主机上 `cp -al releases/<current> releases/<new>`（硬链接复制，不重传全包）；
   需要新变体目录时 `cp -al releases/<new>/map/<base> releases/<new>/map/<variant>`。
4. 覆盖变更文件**必须断链**：`cp --remove-destination`（或临时文件 + `os.replace`）。
   新 release 里未变更的文件与上一 release 共享 inode，直接 `cp` 会同时改写回滚版本。
5. 主机上重算 manifest：遍历新 release 全部文件，排除 `manifest.json` / `version.json` /
   `delta.json`，保留 base manifest 的 `version` / `data_version` / `upstream_commit` /
   `worktree_dirty`，更新 `generated` 与逐文件 sha256；写 `delta.json` 记录相对 base 的变更。
6. **校验 0 mismatch**：重算全部文件哈希与 manifest 条目比对；核对上一 release 的
   `manifest.json` / `index.json` / 被覆盖文件的哈希未变（证明断链正确）；抽查变体目录
   共享文件哈希与基础目录一致。
7. `ln -s releases/<new> current.new && mv -T current.new current` 原子切换；公网逐文件
   回拉比对 sha256，并在 WotbTools 仓跑 `bash deploy/assets/verify.sh https://assets.wotbtools.com`。
8. 旧 release 保留回滚（至少保留当前 + 上一代）；`delta.json` 随 release 留存。

**按游戏版本的 dataset 发布（2026-11-05）**：

数据面不再只有一份 `current`，而是按游戏版本维护 dataset：

```
/srv/wotb-assets/
  releases/<release-id>/              # 不可变，内容同上一节
  datasets/<dataset-id> -> ../releases/<release-id>
  current -> datasets/<default-id>    # 旧客户端兼容入口
  versions.json                       # dataset 目录（前端选择器数据源）
```

- `dataset_id` 由 `game_version` 派生并进 URL：`release/11.22.0` → `11.22.0`；
  预览变体 → `11.4.0.138-r5`；客户端 SmartDLC 槽位 → `11.21.0_1`。
  字符集 = 小写字母/数字/`.`/`-`/`_`（均 URL 安全；2026-11-11 放宽 `_` 以容纳客户端
  `s<ver>_<slot>` 槽位命名），禁止 `+` / `/`。两侧同款正则校验：本仓 `asset_release.py`
  与 WotbTools `useDataVersion.ts`——**origin 的 `versions.json` 引入新字符集 id 之前，
  必须先部署放宽后的前端 bundle**（旧 bundle 对 catalog 整目录 fail-closed）。
  当前 dataset 登记：**`11.22.0`（default，2026-11-26 起——正式版全量，742 辆，release
  `11.22.0-20261129-map-dynamics`，7843 件）** /
  `11.21.0_1`（SmartDLC 槽位，739 辆，release `11.21.0_1-20261125-ui1`，保留回滚）/
  `11.21.0`（客户端基线命名，738 辆，release `11.21.0-20261125-ui1`，保留回滚）/
  `11.4.0.138-r5`（超测客户端版本号，label 超测服，747 辆，release
  `t11r3-20261125-ui3`；2026-11-11 由 `supertest` 改名，未打补丁基线不用 `_0`——
  客户端无该命名）。
- 每个 release 内的 `version.json` 是不可变身份：`dataset_id` / `game_version` /
  `variant` / `release` / `generated` / `content_digest` / `manifest_sha256` /
  `tank_count` / `preview` / `min_client` / `status`。
- `content_digest` = sha256(规范化 `{contract, data_version(语义子集), files[path,sha256]}`)；
  排除 `generated` / `upstream_commit` / `worktree_dirty` / 提取时间戳，因此同内容重建
  不改变 digest。`manifest.json` / `version.json` / `delta.json` / `overhead/` 不进入内容清单
  （`--refresh-manifest` 已同步排除 `version.json` / `delta.json`）。
- 工具（本仓）：
  ```bash
  python tools/asset_release.py stamp --pack release/asset_pack \
      --dataset-id 11.21.0 --game-version release/11.21.0
  python tools/asset_release.py catalog --root /srv/wotb-assets/datasets \
      --out /srv/wotb-assets/versions.json --default 11.21.0
  python tools/asset_release.py verify --root /srv/wotb-assets/datasets \
      --catalog /srv/wotb-assets/versions.json
  python tools/asset_release.py delta --old <prev-release> --new <release> --out <release>/delta.json
  ```
- 主机切换（WotbTools `deploy/assets/dataset.sh`，`flock` + 原子符号链接 + 自动重算
  `versions.json` + verify）：`link --dataset <id> --release <release-id>`、
  `default --dataset <id>`、`rollback --dataset <id> --release <release-id>`。
- 对外路径：`/v/<dataset-id>/...` 与 `/versions.json`；根路径仍是 `current`，
  旧客户端零改动。前端通过 `?data=<id>` 与显式下拉切换（WotbTools 实现）。
- **生产登记（2026-11-05/06 登记；2026-11-14 default 移交 `11.21.0_1`；2026-11-25 补发 UI；2026-11-26 `11.22.0` 接任 default；2026-11-29 更新地图场景资产）**：四个 active dataset——**`11.22.0`（正式版，release `11.22.0-20261129-map-dynamics`，742 辆 / 7843 件，`sha256:f2a4509a…`，**default**）**、`11.21.0_1`（SmartDLC 槽位，release `11.21.0_1-20261125-ui1`，739 辆 / 7817 件，保留回滚）、`11.21.0`（738 辆，release `11.21.0-20261125-ui1`，7810 件，保留回滚）与 `11.4.0.138-r5`（超测服，release `t11r3-20261125-ui3`，747 辆 / 6244 件，仅显式选择）。旧通道
  `11.21.0-t11-preview` 已 `dataset.sh unlink` 下线（release 保留回滚）；`current`
现指向 `11.22.0`，`supertest` 不再占默认入口。
  `asset_release.py delta` 对通道改名需显式 `--allow-dataset-change`（delta.json 记
  `dataset_changed_from`）。`/versions.json` 与 `/v/<id>/...` 需 WotbTools 的 Caddyfile
  redeploy 后生效（2026-11-06 已上线，回读 200）；新 Caddyfile 已在临时容器对真实 `/srv/wotb-assets`
  验证（index/version/versions/dataset 路径全 200）。

**存储去重（2026-11-05）**：release 树继续作为不可变的对外视图，但内容收敛到
`/srv/wotb-assets/objects/<sha[:2]>/<sha256>`（内容寻址对象库），release 内文件改为对象
**硬链接**——Caddy 仍按普通静态文件伺服，URL/ETag 语义不变。`tools/asset_store.py` 提供
`import`（完整 pack 或“manifest + 变更文件”增量）、`materialize`（按 manifest 生成硬链接树）、
`adopt`（已有 release 原地迁移/去重）、`gc`（无引用且无硬链接的对象）、`stats`/`verify`。
实测 11.21 单包 5965 条 / 逻辑 4432.9 MB → 5841 个唯一对象 / 4216.7 MB（包内去重 4.9%）；
11.21 与 t11_preview 的 5907 条共同路径中 5899 条逐字节相同；3 个本机包合计
13075.9 MB → 4237.4 MB（67.6%）。**生产迁移（2026-11-05）**：9 个 release 逻辑
**39449.5 MB** → **6107 个对象 / 4237.9 MB（去重 89.3%）**，`verify --full --links` PASS
（53035 条路径、6107 个对象全量哈希），release 树盘上 **4.0 GB**。**t11p2 发布后
（2026-11-06）**：10 个 release，**6147 个对象 / 4257.6 MB（去重 90.3%）**，盘上
**4.1 GB**。旧的 `cp -al` 流程仍可用
（之后 `adopt` 即可收敛）；`objects` 与 `releases` 必须同文件系统；备份用 `rsync -aH`
（否则硬链接会被展开）。完整布局、发布 recipe、迁移与 GC 见
[asset-store.md](asset-store.md)。

**11.22.0 发布基线（2026-11-27，mechanics1）**：客户端
`11.22.0.1379_7407169 release/11.22.0`（Steam buildid 26588673）→ dataset `11.22.0` /
release `11.22.0-20261126-mechanics1`，**742 辆，7843 件 / 4.53 GB**，
`content_digest sha256:7edf65be…`、`manifest_sha256 4976f44f…`。相对
`11.21.0_1-20261125-ui1` 的 manifest 差异 **26 added / 0 removed / 1432 modified
（1426 个唯一新内容 / 1317.6 MB）**。r2（相对 `11.21.0_1-20261125-ui1`）的族分布为
`tank/` 266、`map/` 107、`cover/` 40、`map2d/` 40、`research/` 29、`glb/` 20、
`game_data/` 13、`data/` 7、`suspension/` 4、`tank_images/` 4、`ui/` 4、`tread/` 3、
`index.json` 1（538 条路径 / 506 个唯一对象 / 1049.7 MB）；r3 在此之上替换 **2x 坦克图
（739 张图变化，manifest 743 件）**，mechanics1 再 **+`data/tankMechanics.json` + 187 件
`tank/*.json`**（`delta.json` base=r3，1 added / 187 modified）。提取链修复见
[index.md](index.md) 2026-11-26 条目（`is_collector` tag 口径 / `physicalWheels`）。
**r2 相对 r1 仅 34 条 `map/<base>/destructibles.json`**（0 新增/0 删除）：`MapsHandler`
的 `_materialize_map` 在逐 space 导出阶段就复制 destructibles，而全局类型库重导在其后，
导致 36 个 base key 一直是旧实例表、7 个变体目录却是新表（同 space 内两代数据并存）。
修正为导出后补写 base key（`_install_base_destructibles`，回归
`test_apply_data_version.py`），r2 `delta` 精确 34 条 modified。**11.22 地图面实际变化**
（base/变体统一后）：①26 个对战 space 的 `.sc2/.scg` 重序列化，导出语义仅
**`env_spaceship.sc2` 从全部 32 个 scenery key 移除**（每个正好 −137,360 B 网格；
`00_shared_content/environment/spaceship/` 7 张纹理被客户端删除）——terrain 高度图/
边界/实例数、grass、ground.layers 逐字节不变；②`holland`/`canyon`/`forgecity` 的 `.lka`
更新（serverId 变动 1/2/12 条）；③`XML/destructibles.xml` 83 条原型变化（7 个 space：
rudniki 20 / fort 7 / himmelsdorf 7 / karieri 11 / skit 5 / grossberg 14 / neptune 19；
health 3 条：5→150 与 2×5→1；matName 82 条：66 wood→ground、7 metal→ground、
7 stone→ground、2 wood→metal）；④碰撞边界实体 `invisiblewall.sc2`（977）/
`blocking_volume.sc2`（59）统一改名 `CollisionVolume`、`collision_type` 7→10、
z 位置随客户端变换更新——共 **1,036 个实例（20 个 base space 880 + 6 个变体目录 156）**，
另 base key 13 个实例 `type.health` 更新（rudniki 船 5→150、amigosville 3 个数字名对象
落到空 stem 条目 5→1；变体同值）。
发布链（r1/r2）：对象库 `import` 506 added / 7336 reused → `materialize` → `stamp` → `delta`
（538 处，`--allow-dataset-change`，`base_release=11.21.0_1-20261125-ui1`）→ `dataset.sh link`
+ **`default --dataset 11.22.0`**；r2：34 added / 7808 reused → materialize →
`dataset.sh link --dataset 11.22.0 --release 11.22.0-20261126-r2`。r3/mechanics1 为
origin 后续不可变 release；本机按 manifest 回拉 **931 件 / 13.4 MB**（r3 743 + mechanics1
188），逐文件 sha256 校验、全量 `verify --pack --full` **7843 件 PASS**。验证：release
`verify --pack --full` PASS（742 辆）；公网 manifest 与本地逐字节一致、29 条跨族抽样
sha256 29/29、r2 四张 destructibles 抽样逐字节一致、根 `current` 同验；对象库
**9412 对象 / 6423.3 MB（r2 时点）**，40 release 逻辑 178360.1 MB（去重 96.4%）。

**上一代 release（2026-11-25，UI 单图元素进包 + 封面布旗）**：两个 11.21 dataset 全量随包、
超测补到 WotbTools 实际消费的 34 条；均由对象库物化（既有 6149/6156/6210 条逐字节复用，
无字节复制）：
- default `11.21.0_1` → `11.21.0_1-20261125-ui1`：739 辆，**7817 件 / 4509.1 MB**，
  `content_digest sha256:f69f70f8…`；
- `11.21.0` → `11.21.0-20261125-ui1`：738 辆，**7810 件 / 4505.2 MB**，
  `sha256:0a3f619a…`；
- `11.4.0.138-r5` → `t11r3-20261125-ui3`：747 辆，**6244 件 / 4535.2 MB**，
  `sha256:7ad865c2…`（34 条 UI 经预览 ZIP Range 实测与 11.21 字节 34/34 一致；ui3 相对
  ui2 只新增 12 条：9 张 `tutor-tank` 封面布旗 + 3 张 USA/Germany/China filter）。

本次增量 = `ui/**` **1661 路径 / 1648 个唯一对象 / 20.7 MB**（13 个同内容路径硬链接同一
对象；两个 11.21 release 共享这 1648 个对象，第二个 dataset 零新增字节）；超测 34 条
（ui2 22 + ui3 12）`import` added 0 / reused 34（**零新增字节**）。入对象库 `import`
（1648 added + 13 reused）→ 按合并 manifest `materialize` 三 release → `stamp` → `delta`
（1661/1661/34 处 added）→ `dataset.sh link`。验证：四个 release
`asset_release verify --pack --full` PASS；`asset_store verify --full --links` PASS
（231955 条路径 / 8869 对象）；`dataset.sh verify` PASS；公网 `versions.json` 已指向最新
release、两 11.21 dataset 各抽 5 条 `ui/**` sha256 10/10 一致、超测新增 12 条按
3 dataset × 12 条回读 36/36 一致；根路径 `current` 同验。

**上一代 release（2026-11-17，共享地图 base 原地更新）**：当时三个 active dataset 共用同一套
地图资产，本次直接更新共享 map/ base（不新建 release）：
- default `11.21.0_1` → `11.21.0_1-20261114-r1`：739 辆，**6079 件 / 4484.5 MB**，
  `content_digest sha256:98946fac…`；
- `11.21.0` → `11.21.0-20261106-r2`：738 辆，**6072 件 / 4480.7 MB**，
  `sha256:b65fc15b…`；
- `11.4.0.138-r5` → `t11r3-20261114-r7-ballistics`：747 辆，**6133 件 / 4530.3 MB**，
  `sha256:65eb50d9…`。

本次地图增量：`map/` 669→776 件（+28 图草层 105 件、plant 投影贴花 2 件；86 件
scenery/terrain 等替换）+ 根 `index.json`（55 图变体目录）+ `map2d/index.json`，共 **195 路径 / 140 唯一对象 / 966.7 MB**
入对象库；三份 release 逐路径**硬链接到同一对象**（新 grass.bin inode 共享），
`tank/research/cover/data` 等按版本分叉内容未动。manifest 按磁盘重算后
`asset_release.py stamp` 重算 content_digest/manifest_sha256，`dataset.sh catalog`
刷新 versions.json（3 dataset 仍 active，default 与 `current` 仍 `11.21.0_1`）。
`dataset.sh verify --full` PASS；三份 `delta.json` 按各自 `base_release` 重生成（210/212/196 处变更）；公网 `/v/<id>/map/neptune/grass.{json,bin}`、
`plant/decals.json`、`map2d/index.json` 逐文件 sha256 = manifest；根路径（current）
同验；`deploy/assets/verify.sh https://assets.wotbtools.com` PASS。旧对象保留在
objects（回滚证据），三份 release 的旧 manifest/version.json 备份在
`_backup-mapbase-20261117/`。

**release 快照（2026-11-13；已被上方 2026-11-17 / 2026-11-25 块取代）**：默认 dataset `11.21.0` →
`11.21.0-20261106-r2`，**738 辆**（含 `research/tech_tree/**`），**5965 件 / 4433.0 MB**，
`content_digest sha256:9198d0ca…`；当时 `current` 指向它（现指向 `11.22.0`，见上）。
超测 dataset `11.4.0.138` → **`t11r3-20261113-r3`**（747 辆 /
**6026 件 / 4482.5 MB**，`content_digest sha256:634da494…`），仅显式选择；同名 dataset
上一代 `t11r3-20261113-r1` 与上一轮超测 `t11p2-20261106-r9`（743 辆 / 6000 件 /
4460.9 MB，dataset `11.4.0.130`）均保留回滚；首发 `t11p2-20261105` 因穿深缺陷
（弹道迁移未适配，见 §2.7）被同日替换，历史各代均保留。

**再上一代 release（2026-11-01）**：`2d-basemap-v3-20261101`，基于 `t11-preview-20261029-techtree`

**上一代 release（2026-11-04，超测通道回滚）**：`tank-burst-dpm-20261104`，基于 `2d-basemap-v3-20261101`
硬链接复制 + **226 件 `tank/*.json` 断链覆盖**（临时文件 + `os.replace` 换 inode）——
连发组（PomPom）DPM 的 `burst_group_*` 时序字段（36 件）与弹径权威修正后的 `caliber`
（207 件，47b980b 删除炮名解析 120 回退）随本地包上线；226 件 configs 外 deep-diff 零差异。
manifest **5978 件 / 逻辑 4238.5 MB、0 mismatch**（字节和口径；下文历史 MB 数为 du 块分配
口径），`delta.json` 226 modified，公网抽验 4 件 sha256 三方一致（served = manifest = 本地包），
`deploy/assets/verify.sh` PASS；回滚版本 manifest sha256 与 226 个被覆盖文件逐字节未变。
**发布注意（两代教训都适用）**：①`cp -al` 后 `manifest.json` 与上一代共享 inode，重算必须写
新 inode（临时文件 + `os.replace`）——原地 `open(w)` 会同时污染回滚版本的 manifest；②origin
各代 release 一律硬链接增量，`data/*` / `tank_images/crops.json` / 预览车资产只在 origin 侧
带 t11 预览合并键（740 辆），本地纯 11.21 包不含，**这些路径禁止从本地包覆盖**，否则预览
数据面回退；③`upstream_commit` 按发布程序保留 base 值 `4bfccf7c`，本次 226 件 tank 字节
实际产自 `cacb55ca` 工具链（本地包 manifest 记录），两条 provenance 并存见
[index.md](index.md) 2026-11-04 条目。此前（10-28→11-04）DPM 修复未上线即因发布链从未
覆盖过 tank 文件——增量发布时**每次都要核对差集是否完整**，不能只覆盖当批次主题文件。

**上一 release（2026-11-01）**：`2d-basemap-v3-20261101`，基于 `t11-preview-20261029-techtree`；`version.json` 登记 dataset `11.21.0-t11-preview`（通道已于 2026-11-06 unlink 下线）。
硬链接复制 + **14 件 map2d 增量（29→43 全量枚举首发布）+ 43 件 cover 全新目录** + 2 个索引
（`map2d/index.json` 43 条、`cover/index.json` 43 条）；旧 29 张 map2d 与上一代**逐字节相同**
（配方确定性），故为纯增量。manifest **5978 件 / 4444.3 MB、0 mismatch**，`delta.json` 59 件
（58 added + 1 modified），公网 14+43+2 件逐文件回拉 sha256 一致，`deploy/assets/verify.sh` PASS；
回滚版本 `t11-preview-20261029-techtree`（5920 件 / 4430.1 MB，manifest 已按磁盘重算并保留原
`generated`，校验 0 mismatch）。

**更早 release（2026-10-29）**：`t11-preview-20261029-techtree`，基于
`t11-preview-20261027-research-t11` 硬链接复制 + 9 件 `research/tech_tree/*.json`
增量（9 国科技树坐标 + 整车研发边，含两辆 XI 预览节点）；manifest **5920 件 /
4430.1 MB、0 mismatch**，`delta.json` 9 件，公网 9 个文件逐文件回拉 sha256，
`deploy/assets/verify.sh` PASS；上一代 `t11-preview-20261027-research-t11`（3 件
research 增量）与 `t11-preview-20261027-research-all` / `research-modules` /
`t11-preview-20261022-destructibles` / `t11-preview-20261022` / `initial-20261019`
保留回滚。

**历史批次（COS，legacy）**：2026-10-18 的 36 图 SpeedTree scenery 重导曾用
`--only map/` 局部发布 15 条 / 511.7 MB；2026-10-20 的 8 个 0.01mm 精度 `tank/{id}.json`
同理。此类记录只说明 COS legacy 的维护方式，不再适用于新内容发布。

**COS legacy 工具**：[tools/upload_asset_pack_cos.py](../tools/upload_asset_pack_cos.py)
（仅旧 APK / 临时回滚；`--only <prefix>` = 只登记本次上传的前缀，manifest 改为远端清单
就地补丁）。注意事项：跳过判定必须是桶内 manifest 的逐文件 sha256（**同尺寸不同内容
也要传**）；凭据只从 `COS_SECRET_ID` / `COS_SECRET_KEY` 读且注意 Windows 尾部 `\r`；
浏览器的 `max-age=3600` 缓存窗口只对 COS legacy 生效。新 origin 由 Caddy 用短 TTL
（`max-age=300, must-revalidate`）+ ETag 提供，App 端每次带 `If-None-Match` 条件重取。

`manifest.json` 的 `generated` 是本次更新时刻，可能与 `index.json` 的 `generated`
不同步（地图资产未变时 index 可保持原样）；`worktree_dirty=true` 的包**不等于**标注
commit 的原样工作区（见 [data-inventory.md](data-inventory.md) §2.1）。

### 5.2b 本机解包 → pb 编码器（现役数据源）

工具链（本仓）：

1. `python tools/extract_vehicles.py --all` → `data/cache/local_pb/{tanks,models}.json`
2. `python tools/emit_vehicle_pb.py --emit-supplement` → `data/local_pb_supplement.json`
   （客户端无对应概念/数据的字段集中登记：`dev_name` 738 与**名字 2 条**——1 枪 + 1 履带，
   两种字符串源都没有；`initial_turret_rotation` 已客户端化、不再需要）
3. `python tools/emit_vehicle_pb.py` → 编码为同格式 pb（只写 `blitzkit.rs` 运行期读取的字段；
   弹鼓按 field1×N + field2/3；全 0 向量/空心盒不写）
4. 对照/回归：`python tools/compare_vehicle_data.py [--pb-dir data/cache/blitzkit_pb_snapshot]`
   （换源前 pb 快照在 `data/cache/blitzkit_pb_snapshot/`，随时可复现 BK↔客户端对照）

**换源转正回归（三门全过）**：① `tank_cache.json` 逐字段对照仅 `10625`
explosion_radius 一处差异（客户端值，BK 错值）；② `armor_model.gun` × `game_data`
矛盾 **15 → 0**（turret 2 / hull 6 残留两源同数 = f32 量化）；③ GLB 节点号耦合抽样 5/5。
`tank_data` 18 辆差异 = 15 辆顶塔末位主炮板集（研发序）+ 2 辆 explosion_radius + 1 辆形状
——即 BK 源下"末位=顶级"误选的修复。弹种 id 常量偏移（`7009`/`12929`）经查为
**BK 侧按 gun module 塌缩 + 孤儿弹种族**所致，客户端数据自洽（共享炮 `<shots>` 为权威后
0 配对失败）。**BK↔客户端剩余差异共 122 处**（119 枪序＝研发序口径、1 explosion_radius＝
BK 错值、2 名字＝补表兜底）。

### 5.3 DVPL 外壳的校验契约（fail-closed）

提取链的每条读盘入口都过 `dvpl.rs`：装甲 XML / 碰撞 YAML（`extract-game`）、
`version.txt.dvpl`（`update-data`）、小地图与 `maps.yaml` / `en.yaml`（`map_assets`）。

footer 布局为 `decoded_size(4) + encoded_size(4) + crc32(4) + type(4) + "DVPL"(4)`，其中
**crc32 覆盖存储载荷（压缩后字节），不是原始数据**。解码器核对三条不变量，任一不符即
返回 `Err`：编码长度 == 实际载荷长度、存储载荷 CRC32、解压长度 == `decoded_size`。
Python 侧（`tools/wotbtools/wotb_sc2.py`）同口径——两端一致 fail-closed。

**LZ4 零偏移**：真机语料存在 `offset = 0` 的匹配序列，这不是规范 LZ4，但客户端确实产出、
参考实现（lz4 C，即 Python `lz4.block`）也照样解开——回引位置就是当前写出位置、且该处尚未
写出、缓冲区初值为零，等价于**写出 match_len 个零字节**。故两侧都按零处理而非拒绝。
全树 45016 个文件里仅 1 例：
`3d/Tanks/France/images_pbr/F114_Projet_4_1_skin_MISC.dx11.dds.dvpl`
——位于 `Skin_01` 配置里，`MaterialLibrary::_flatten` 只取 `configName == "Default"`，
**当前不可达**，属潜在陷阱；两端口径已一致，将来导出器支持皮肤配置也不会撞上。

复核探针（应全量零拒绝：本机客户端 `Data/` 45016 个 `.dvpl` / 20.3 GiB）：

```
WOTB_DVPL_PROBE=<Data 目录> cargo test dvpl_client_probe -- --ignored --nocapture
```

### 5.4 DLC 覆盖层（`packs/`）——读取优先级

客户端把 DLC 微更新写到 **`%LOCALAPPDATA%\wotblitz\packs`**，以**相同的相对路径覆盖**
游戏 `Data/` 下的同名文件（第三方 mod 工具文档明写 "its files override the base ones"）。
**微更新不落在 `Data/`**，所以只读 `Data/` 会拿到 DLC 应用前的旧版本。本机实测 45 个
`.dvpl`：5 个与 `Data/` 同名、内容不同（含坦克可视模型 `3d/Tanks/German/Ferdinand.sc2.dvpl`
与同车 `.scg.dvpl`）；另 40 个 `Data/` 里根本没有（全是 `G37_Ferdinand_skin` 皮肤资产）。

**约定：所有客户端资源读取都经统一解析器，packs 优先、缺失回退 `Data/`**：

- Rust：`src/wargaming/game_extract.rs` 的 `packs_dir()` / `resolve_client_path()`；已接入
  车辆 XML/YAML 定位、`version.txt.dvpl`、`maps.yaml` / `Strings/en.yaml`、地图 landscape 目录。
- Python：`tools/wotbtools/dlc_packs.py` 的 `packs_dir()` / `client_path()`；已接入
  `export_tank_glb.py` 的模型/碰撞/参数路径解析。回归测试 `tools/test_dlc_packs.py`。

非 Windows / 无 `packs` 目录（WSL、纯净检出）时自动退回只读 `Data/`，行为不变。

### 5.5 俯视合成（均衡档地面）的朝向契约与重烘

**契约：朝向是常量 `YX`（两轴各翻一次 = 180°），不搜索、不逐图特判。** 推导两侧都是固定
代码（与地图数据无关）：

- **渲染侧** `WotbTools/frontend/scripts/bake-ground-overhead.mjs`：`group.rotation` =
  qFrame `Ry(π)·Rx(−π/2)`，把游戏系 `(x,y,z)` 映到场景系 `(−x, z, y)`；正交相机
  `position(0,1000,0)` + `up(0,0,−1)` 俯视 ⇒ 屏幕右 = `+X_scene`、屏幕上 = `−Z_scene`，
  `readPixels` 再翻成图像行序 ⇒ **渲染图左列 = −X_scene、顶行 = −Z_scene**。
- **底图侧** `ground.webp` 契约（`tools/export_map_glb.py` 分层注释「前端采样
  `uv = (0.5−X/s, 0.5−Z/s)`」；`playbackScene` 的分层 ShaderMaterial 与均衡档
  `PlaneGeometry` + `TextureLoader`(flipY=true) 两路同式）⇒ **底图左列 = +X_scene、
  顶行 = +Z_scene（北）**，即「上=+z/北」。

两者相差 180° ⇒ 合成时对渲染图恒取 `YX`（`tools/composite_overhead.py` 的 `ORIENT`）。
低信号图上的梯度相关 argmax 会退化为噪声判决（曾把图形烘成上下镜像），因此
**该搜索已降级为 `audit` 诊断项**（不影响写盘，选中别的候选时在报告里标注）而不是判据。

**地面语义与合成权重**：烘焙**自己渲染地面**（共享模块
`WotbTools/frontend/src/scene/groundPass.js`：地形几何 + 分层地表 `cm×lm×tile/mask` 实时合成 +
水件/贴花按运行时同判保留渲染 + 贴地薄构件走廊掩码强制细分）——`ground.webp` 为
**"与 3D 档同源的正交俯视渲染"**。合成权重随 `<key>.meta.json` 的 `ground` 标志：
渲染含地面 ⇒ **覆盖即替换**（`out = rgb×a + ground×(1−a)`），无该标志的旧件沿用
`out = base×(1−0.92a) + render×0.92a`。剔除规则与运行时同式（天空=`/sky/`；
`dome/loonar/surroundings/^plane` 名字启发式与"≥90% 图幅壳"几何剔除**均已删除**——
穹顶建筑/外圈山体/大地壳/小件与运行时**逐件同判**保留）。具体剔除规则以
`WotbTools/frontend/src/scene/sceneryAssemblyRules.js`（运行时与烘焙同一份判定）为准。

**重烘（安全口径）**——重烘前**必须**让合成读**合成前底图**，否则会在已合成的图上二次合成：

```bash
python tools/composite_overhead.py --pack release/asset_pack --map himmelsdorf --write \
    --render-dir release/overhead-bake --base-dir data/cache/maps
```

`--render-dir` 直接读 `release/overhead-bake/` 缓存（不必把 64MB/图 的 `.rgba` 复制进包；
包内出现 `overhead/` 时上传工具会连它一起传，见 §5.2 第 4 条）。**重烘后读回校验**（应全为
`YX`、`ok=true`；负向对照：拿旧的镜像件跑同一命令会报 `applied=xY, ok=false`）：

```bash
python tools/composite_overhead.py --pack release/asset_pack --render-dir release/overhead-bake \
    --base-dir data/cache/maps --all --verify
```

⚠️ **渲染缓存必须与线上底图同世代（硬约束）**：地面 pass 世代（P2）的底图**只能**由
「地面 pass 世代的渲染件（meta 带 `ground=true`）」合成——旧世代渲染件（meta 无 `ground`、
alpha 覆盖率 ~20% = 只有俯视件）按本节命令重合成会把 36 张底图**回退一代**。判据是语义
标记而非统计：`meta.ground` 缺失 = 该渲染不含分层地面 pass。**两条硬约束**：

1. **归档助手**：烘焙把渲染件写进**包内** `overhead/`（合成器默认就从那里读），"合成完即清包内"是
   惯例而归档是唯一留存路径——用 `python tools/archive_overhead_bake.py [--verify-only|--clear-pack]`
   归档到 `release/overhead-bake/`：`<key>.rgba` 与 `<key>.meta.json` 必须**成对**（缺一半即整体拒绝，
   不部分归档）、拷贝后逐件字节数核对、逐图打印世代（缺 `ground` 键即警告）。
2. **合成器世代护栏**：`tools/composite_overhead.py` 对 meta 缺 `ground` 键的渲染件 `--write`
   **默认拒写**（fail-closed；每张图报告带 `generation` 字段），显式 `--allow-legacy-render`
   才放行（仅诊断/复现历史，不用于发布）；`--verify` 对旧世代渲染件附
   `generation_warning`（按 0.92 反解地面 pass 成品会失真，该 `ok` 不可用于判定）。
   回归锁：`tools/test_overhead_guard.py`（世代判据 / 拒写闸门 / 成对校验三组用例）。

**现役渲染件**：`release/overhead-bake/` 归档 = ground-pass 世代（与线上底图同代，
包内 == 归档 == 线上）；仅需线上字节时可用资产 origin 只读回拉
（`https://assets.wotbtools.com/map/<key>/ground.webp`；COS legacy 同路径仍可读），
逐张 sha256 对照 manifest。

**11.22.0 重烘（2026-11-26）**：客户端场景/材质变化（26 space 场景文件 + `Materials/**`），
36 个 base key 全部按新包重烘（`bake-ground-overhead.mjs --all`，ground-pass 36/36、
coverPct 100），再 `composite_overhead --all --write` 36/36、`--verify` 36/36 `YX/ok`；
旧 11.21 世代归档留在 `release/overhead-bake-1121-bak`（可随时回拉线上成品复核）。
重烘用一个只含 36 个 base `map/<key>/` 硬链接的镜像包（避免对 7 个变体目录重复渲染），
烘焙器仍以 `--map-index map_index.json` 解析 span/mapId。

### 5.6 2D 战术底图（WotbTools 前端资产）的派生链

2D 地图鸟瞰 / 战局回放用的底图不是客户端资产，也**不再**是外部 AI 增强件，而是本仓自产：
`release/asset_pack/map/<key>/ground.webp`（4096²，含俯视屋顶/树冠烘焙）经
`tools/export_2d_basemaps.py` 派生 → `release/2d-basemaps/`（canonical 1254² WebP q90 / method 6
＋ **cover 512² WebP q80**——picker 封面用轻量版，同一调色管线第二次采样，观感与 canonical 一致）
→ 交接 WotbTools `frontend/src/assets/maps/`（web 与 Android 共用这一份 canonical 字节；Android 不再派生，见本节结尾）。

**清单来源（v3，2026-11-01）**：资产包 `index.json` **全量枚举**（去重后 43 key）——不再依赖
WotbTools `mapImages.js`（手维护 29 张，新图/变体空间/老版复刻进不了循环，43 缺 14 的根因）。
pack 里每张图都有 ground.webp（打包链保证），原料齐备即全覆盖。

**冻结配方**（全 43 张同一套，参数 = 工具内常量）：LANCZOS 1254² → 全局对比曲线
`y' = softclip(128 + (y−128)×1.17)`（两端 24 级软肩）→ 饱和 ×0.9748 → 逐通道软肩（无硬裁切）
→ USM 1.0px/80%/thr2 → WebP q90 / method 6。

**取向/世界框 = 契约，不搜索**：`ground.webp` 顶行 = +Z_scene、左列 = +X_scene（与 §5.5 同一契约）；
WotbTools 的 2D 渲染把回放坐标按 `coordinateBounds = ±300` 线性映射（其 `utils/mapView.js`），
代入「场景 x = −游戏 x」的镜像后两侧同为「左 = −300(游戏 x)、上 = +300(游戏 z)」⇒ **无需翻转/裁剪**。
另做过 8 朝向结构相关作为诊断（29 张全部 identity 最优），但按 §5.5 同一纪律：诊断不参与判决。

**刻意不做的**：候选与旧 AI 增强批的色阶宽度差是**逐图属性**（中位 25.9 级，范围 −17…+46），
按 29 张聚合分布求的匹配 LUT 近似恒等；逐图配平会违反 AGENTS.md「同类数据同一变换、不做测量驱动的
逐项决策」⇒ 只用一条全局曲线按同一比例缩差，残余差距随 manifest 输出、如实记录。

**fail closed 前置条件**（工具内断言）：资产包 `index.json` 可解析且 key 去重后非空；
源 `ground.webp` 必须 4096²；`terrain.json.worldBounds` 必须 ±300 m；输出目录含清单之外的
webp 即拒写（防指错目录）。`--verify` 按 manifest 逐张重算并比对 sha256（确定性 + 保真），
cover 512² 按包内 `cover/index.json` 逐张校验字节。

**现役产物**：`release/2d-basemaps/` 43 张（2026-11-01 起 pack index 全量枚举，此前 29 张）
＋ `release/asset_pack/cover/` 43 张封面（512²，44–112KB）＋ cover/index.json；
`release/2d-basemaps-manifest.json`
记录配方、逐件 sha256 与源 ground 的 sha256；与用户对照页验收版本**逐字节一致**。
**WotbTools 侧不再派生**（2026-10-16 决定）：Web 与 APK 随包的就是这一份 canonical 字节，
像素完全一致（此前 Android 用的 ≤1024²/q72 派生链已整体删除）。

**资产 origin 免发版通道（`map2d/` + `index.json`）**：同一次导出还会把同样字节写成
`release/asset_pack/map2d/<code>.webp` + `map2d/index.json`（**schemaVersion 2**：`generated`、
`recipe`、逐图 `path/sha256/bytes/width/height` **＋几何契约 `worldBounds` / `orientation`**，
2026-10-16 起；schemaVersion 1 缺这两项，消费侧一律不换图），并在 staging 目录写下交接件
`map2d-source.json`（schemaVersion 2：`contentGeneratedAt` = 索引 `generated`、`indexSha256`、
`recipe`，以及**与字节的绑定** `maps: {code: {file, sha256}}`（43 条）与 `mapsDigest`）。
该交接件随 43 张 webp 一起进 WotbTools `frontend/src/assets/maps/`：**包内"内容时间戳"的唯一来源**
——运行时用它与资产 origin 索引的 `generated` 做单调比较（`index.generated <= contentGeneratedAt ⇒ 包内即最新`）。
**绝不能在消费侧改成构建时间**：stage 晚于资产发布才构建时会把真正更新的底图判成更旧而永久拒绝升级，
且同一 commit 重跑构建会产出不同字节的 bundle（破坏 stage 可重跑性与 APK 不可变性）。
**绑定是硬要求**：消费侧必须用本地真实字节重算 `maps`/`mapsDigest` 并 fail closed（WotbTools 构建期
比对随包字节、CI 测试比对仓库 canonical 字节；均不查远端 origin）。缺了它，"换图但忘了重跑本工具并同步
交接件"会让旧 `contentGeneratedAt` 配上新图，运行时据索引可能把包内更新的图 OTA 降级。
`--verify` 对这三方（交接件 ↔ 索引 ↔ canonical 字节）逐条同源校验。
复现同一批发布时用 `--generated <ISO-8601Z>` 固定时间戳（不加则每次导出都是新 `generated`）。发布走 §5.2 的
Alibaba 新 release 流程（json → `no-cache`、webp → 短 TTL；COS legacy 的 `--only map2d/`
仅用于回滚维护）。**索引是 App 的唯一判据**：
包内那份是否最新、远端该取哪张，全部按 `sha256` 比对；字节在使用前逐件校验，失败回落包内。
App 侧消费（WotbTools `frontend/src/data/map2dOverlay.js`）与"包内兜底 + 在线校验"的完整规则见
其 `docs/reference/maps.md` §2026-10-16。

**几何契约为什么必须随件落盘**：2D 渲染把回放坐标按注册表 `coordinateBounds`（±300 m）线性映射到
整幅图，**栅格分辨率不参与映射**（底图与标记同框拉伸）——所以 sha256/尺寸全对也仍可能"换了图但取景
变了"（裁剪、补边、换框后尺寸可以不变），只有世界框能判出来。索引 v2 的 `worldBounds` +
`orientation` 是消费侧换图的前置条件：与注册表逐值不符 ⇒ 该图不换，`window.__wotbMap2d.maps[code]`
记 `rejected: geometry`。`--verify` 同时回读**真实像素**：必须方形且与索引声明一致。
**本批（2026-10-16）配准证据**（补齐本批此前未做的几何校验）：29 张逐个与
`map/<key>/ground.webp`（±300 全幅渲染，取向/世界框由 `terrain.json` 契约校验）做零位移相关比对——
移位 (0,0)、取向 identity 最优、尺度 1.000、相关 0.987–0.998（残差 = 导出侧色调/USM 逐点滤波），
即**每一张都是包内渲染的全幅等比降采样**（一次性诊断，不入库；判据仍是契约，不搜索）。

### 5.6b 地图元素导出补全：水体主体 / 投影贴花 / 动态光源 / Flora（2026-11-17）

36 图 sc2 全量普查（`docs/map-render-align-audit.md` F2/B9/A5/H3/I5/J1 行）发现四类
客户端会渲染、导出器整类跳过的元素，本次随导：

- **水体主体 `WaterRenderObject`**（14 实例 / 13 图）：此前整类被白名单跳过 ⇒
  neptune/lagoon/holland/canyon/rudniki/lumber/rift/pliego/amigosville 九图完全没水。
  该类网格客户端不读 UV 流，UV 由 `dot(localPosition.xy, texCoordTransform0.xz/.yw)`
  推导（`water-vp.sl` WATER_RENDER_OBJECT 分支），法线恒 (0,0,1)、切线 = `inputTangent`
  属性。导出按 MEDIUM 档既有链路走，另把 UV 基两属性随 `extras.water` 下发
  （键**只对 WRO 类存在**，消费端以此区分 UV 来源）；属性缺失/字节退化 fail-closed
  整批不导（`water_wro_dropped` 计数，本机 0）。重导后全库水面批次 **40（Mesh 类）→ 60**。
- **投影贴花 `DeferredDecalComponent`**（490 / 仅 plant）：`<space>.decals.json`
  （blending 按 blending.slh 枚举直传 + blendingName、图集 UV 矩形、单位盒世界位姿、
  fade 字段、flatColor×54 如实随档）+ 解码图集 `<space>.decal_<名>.webp`（2048² RGBA
  无损）。贴图取 `atlasInfo` 槽——`decalComponent.decal` 的 `dec_N.tex` 全树不存在
  （陈旧引用），按存在性判定。打包器收 `map/<key>/decals.json` + `decal_*.webp`。
- **动态光源 `LightComponent`**（142 / 6 图）：`tools/export_map_lighting.py` 新增
  `dynamicLights[]` 进 `lighting.json`（type/flags/color/ambColor/intensity/radius/
  falloffExponent + 实体世界位姿，坐标 = 客户端世界系与 GLB 节点同帧）。`type` 枚举
  语义未从引擎源定版（观测全为 2）——原样直传，消费端接时需 A/B 定版。
- **静态 Flora 簇 `FloraRenderObject`**（4 图 × 4 批）：白名单纳入后走 Mesh 路径
  （材质族 = `StandardAllQualities` → pbr 族近似链，albedo 实测不撞 impostor 过滤）。

**第二批（同日）**：

- **草系统 `VegetationRenderObject`**（28 图，其余 8 图无 Grass 实体）：几何内嵌
  （`cgd.chunkSet`，4 变体 × 3 LOD；原型取 lod0 几何量最大的 VRO = 500 档 38/39/26/5 顶点、54–81 索引，60k/120k 档为 27/7/7/3 顶点稀疏三角）；材质 = `cgd.materialId` → 逐图 albedo；
  密度 = `vro.lightmap` 的 **alpha**（`densityMapChannel=4`、`useSeparateDensityMap=false`）；
  `vro.flippedDensityMap` = 16384 字节 / 128×128 逐格翻转位（实测值域 {0,1}，非密度；
  消费端按格做草簇几何镜像）。
  **放置** = 按密度纹理逐像素 alpha 做逆 CDF 分层采样（60k 实例，像素内确定性抖动）；
  密度纹理逐图 256²–2048²，实例保证落在 alpha>0 像素，不再按 128 格中心配额（旧实现
  会在道路/水边等亚格细节上多出草）。
  出货 60k 实例/图 → `<space>.grass.{json,bin,glb}`（**12 字节/实例**；原型 GLB 含 4 变体
  + albedo）；打包器收 `map/<key>/grass.*`。
- **地图边界 `MapBorderRenderObject`**（33 图）：材质 id=0（引擎内置，dataNodes 无节点），
  但几何在 scg（三角形带竖带，顶点对高差 = `mbc.visualHeight`）+ 组件带全部视觉字段 ⇒
  合并进主 GLB 的 `MapBorder` 网格 + `extras.mapBorder`（颜色/可见 z 区间/边缘淡出/z 偏移/
  距离淡出逐字段照抄）。
- **地图粒子 FX**：动作声明区分进场启动、开战启动及其余运行时事件。按源图层与发射器结构导出已支持的子集。 [地图动作、事件和动态雾](#地图动作事件和动态雾)


消费端（WotbTools）接线项见 [index.md](index.md) 2026-11-17 条目与
[map-render-align-audit.md](map-render-align-audit.md) 各行"成本"列。

#### 11.22.0 极致水面与天空动画

数据来源是 Steam build 26588673 的 `Data/Materials` 和注册地图 `.sc2/.scg`。
`WaterAllQualities.material` 的 `ULTRA_HIGH` 和显式折射模板启用 `REAL_REFRACTION`。
对这两个模板，GLB `extras.water.props` 随材质下发 `refractionDistortion`（缺省 0）、
`refractionTintColor`（缺省白色）和 `specular`（客户端 `SPECULAR` 旗标）。
`water-fp.sl` 用场景深度调节岸线处的波纹扰动和混合，客户端该分支输出 alpha 1。
WotbTools 极致画质捕获主相机场景色和深度，并保留镜像相机反射。缺折射字段的旧包沿用动态反射。

`Skyobject.material` 的 `FlowMap` 预设和 `flowmap` 槽共同确定材质资格。
`extras.skyFlow` 的 `texture` 指向 GLB 内线性 RG 流向 PNG，`speed` 和 `offset`
分别是客户端 `flowAnimSpeed` 和 `flowAnimOffset`。客户端使用两组错开半周期的 UV
位移进行混合，WotbTools 回放用环境时钟驱动，地图预览取初始帧。

36 个场景用 `tools/export_map_glb.py --scenery-only` 重导成功。新资产版本
`11.22.0-20261129-map-ultra` 从 `11.22.0-20261126-mechanics1` 的 GLB 保留原始网格、
材质索引与二进制数据，只追加天空贴图和上述材质字段。23 个基础场景有 28 个折射材质，
27 个基础场景有 27 个动画天空材质，共覆盖 34 个基础场景和 7 个变体 GLB 路径。
清单为 7843 件 / 4526.9 MB，内容摘要
`sha256:e8b3ad01e79d8c1f3e4a4c1c08b9cce4f5c0a13ef4e7f74280e2752c5deb56a3`。
该版本已发布并保留回滚，后继版本见下节。
主机全量校验通过，公网逐文件回读 41 个版本化 GLB 和 3 个根路径 GLB 的 SHA-256
全部一致。WotbTools 资产源门禁通过，回滚版本的 manifest 与 index 哈希一致。

#### 11.22.0 地表和效果层动画

客户端以 `Textured.material` 的 `FlowMap` 预设启用表面流向贴图，`MeshPaint` 与
`Outland` 会屏蔽该分支。导出器按有效预设和纹理槽下发 `extras.surfaceFlow`，
字段是线性 RG PNG 的 `texture`、`speed` 和 `offset`。`materials-fp.sl` 对透明层
混合两组错开半周期的 RGBA 采样，再乘静止 UV1 掩码。WotbTools 把同一乘积用于旧包
已支持的滚动效果层。滚动速度和偏移分别来自 `TEXTURE0_ANIMATION_SHIFT` 与
`TEXTURE0_SHIFT_ENABLED`，`TextureLightmap.material` 的滚动只作用于 UV0。
动画使用回放时钟，独立地图预览取初始帧。

36 个基础场景重导成功。`11.22.0-20261129-map-dynamics` 相对 `map-ultra` 更新 12 个
`scenery.glb` 路径（8 个基础场景与 4 个变体），FlowMap 覆盖 `idle`、`plant`、
`lumber` 中的 4 个实际输出材质，另有 3 个带光照图的滚动材质。
全包 7843 件 / 4527.0 MB，内容摘要
`sha256:f2a4509aa248df248e3fbd61c51b60f46484c6487e5ede58e2d31e6e55686016`。
阿里云默认 11.22.0 入口已切换，上一版本 `map-ultra` 保留回滚。主机全量校验、
WotbTools 资产源门禁和公网回读 12 个版本化 GLB、3 个根路径 GLB 的 SHA-256 均通过。

### 5.6c 场景常驻粒子 / 挂件动效 / 涂装相位数据（2026-11-30）

**`extras.ambientParticles`（场景常驻粒子，`tools/export_map_ambient_sprites.py`）**：
与固定火焰共用一个导出入口，但条目走"按速率生成、随回放时钟解析求值"的契约：

- 形状（DAVA `ParticleEmitter::eType`）：`point`（0，原点）、`rect`（1，`size` 三轴
  `vdc(i,3/2/5)-0.5` 采样）、`disc`（2 ONCIRCLE_VOLUME，半径按 `sqrt(rand)` 均匀采样）、
  `ring`（3 ONCIRCLE_EDGES，固定半径）、`sphere`（4，`theta=π/2·vdc(i,3)`、
  `phi=acos(2·vdc(i,5)-1)`，`generateOnSurface` 时固定外半径）。发射角 =
  `emissionAngle + emissionAngleVariation × vdc(i,3)`（缺省 0 / 2π）；速度锥 =
  `theta = vdc(i,3)×range, phi = vdc(i,4)×2π`（`emissionRange` 折半）；速度大小 =
  层 `velocity + velocityVariation×rand`（常数或 PropertyLine 在导出时求值）。
  出处：DAVA `ParticleEffectSystem.cpp` `PrepareEmitterParameters`
  （`ParticlesRandom::VanDerCorputRnd` 为逐位反序基数倒数）。
- `emissionVector`：客户端以行向量 `v × CreateRotation(axis=(y,-x,0), acos(z/|v|))`
  旋转出生位置与速度；导出器写等价的逆旋转四元数并与实体旋转合成 `basis`，
  运行时对 spawn 与锥方向同乘该四元数。指向 -Z 的特例按绕 X 转 π 处理。
- 缩放：实体与发射器实例只接受单位缩放；场景变换里的 float32 舍入（如
  `0.99999994`，判据 `|v−1|≤1e-6`）按单位处理，真正非 1 的缩放仍 fail-closed
  （当前契约不对粒子尺寸/位移做缩放）。
- 生命周期：`count/life/lifeVariation` 决定实例数 `ceil(count×(life+max(0,variation)))`，
  粒子 `i` 的出生相位 = `i/count` 秒；`alphaOverLife`/`sizeOverLife`（来自
  `sizeOverLife3ds[1]/[2]`，缺省常驻 1）、`velocityOverLife` 为线性关键帧（越界取端点值，
  `ParticlePropertyLine.h` Keyframes；速度按曲线积分推进位移）。`sizeOverLife` 必须始终是
  关键帧列表——源层没有 `sizeOverLife3ds` 时写 `[[0,1]]`；裸 `[0,1]` 会被运行时校验整层
  拒绝（挂件粒子曾因此只剩模型）。
- 颜色 / 帧 / 自转：`colorOverLife` 若是 `PropertyLine<Color>` 则导出 R/G/B 三条曲线
  （渲染时按 overLife 求值；alpha 由 `alphaOverLife` 覆盖，与客户端
  `ParticleRenderObject.cpp` 一致），打包为整数时仍导出 `color/alpha`。
  `frameOverLifeEnabled` 导出 `frameFPS`/`loopFrames`/`blendFrames`/`randomFrameOnStart`
  （图集全帧随 GLB 下发，运行时按 `animSpeedOverLife` 积分选帧并混合相邻帧）；
  `spin3d`/`spinVariation3d` 取 z 分量、`randomSpinDirection` 逐粒子随机符号。
- 风力：`wind`/`winds` = 最多 4 条 `{direction, power, scale=100, window, step=1/60}`。
  `ApplyWind` 每步 `v += dir × dt × power(1) × dt × 100`（dt 双重），固定 60Hz 下
  位移 `dir×(100/60)×windAge²/2`；多条风叠加。只支持 `turbulenceLine=0`、
  `forceWindFreq=0`、无 `forcePowerLine` 的 world-align 风（湍流/噪声风仍 fail-closed）。
- **与客户端的已知差异**（交付记录）：客户端用实时帧步与全局 RNG；运行时改为按粒子索引
  的稳定哈希与固定步长，暂停和回拖时可复算。连续发射的 `numberVariation` 采用逐秒窗口的稳定取样。
  `isLong`/`scaleVelocityFactor` 的拉伸四边形目前按相机朝向绘制。软粒子在主相机画面使用源深度坡度。
- **时钟接线**：回放/查看器用回放时钟写 `uTime`；地图预览没有回放时钟，`renderLoop.ts`
  的 mapMode 分支把**全部时间驱动材质**（水面、天空、地表流动、火焰与烟雾）统一按累积
  挂钟推进，有动画的地图预览持续渲染，空闲的暂停回放按需重画。地图预览保留匿名访问。
- Normandy 的进场层为 **28 层 `ambientParticles` + 10 个固定 `ambientSprites`**：三座
  FireHouse 的 `smoke1`、烟囱 `smoke`（colorOverLife 渐变 + 30FPS 帧动画）、掩体的
  长寿命 smoke / fire / glow、燃烧坦克的 fire / smoke / sparks（双风场 +
  velocityOverLife）。导出写 `scenes[0].extras.ambientParticles`，固定火焰继续写
  `ambientSprites`（两者互不混入）。导出器对所有地图按同一套进场动作、循环、发射器和图集契约处理。
  粒子与固定精灵继承最近一层实体客户端变体标签 `mdVariant`，与静态场景共用
  `variantByMapId`。附件仍使用原有独立发射器解析。

**挂件动效 `material.extras.wotbTextureScroll`（`tools/export_tank_glb.py`）**：
`{speed:[u,v], offset:[u,v], additiveTint?:[r,g,b,a]}`。`speed/offset` 来自
`tex0ShiftPerSecond`/`texture0Shift`（`TEXTURE0_ANIMATION_SHIFT`/`TEXTURE0_SHIFT_ENABLED`）；
`additiveTint` 仅对 `Textured.material + AlphaBlendAdditive` 写出，值即 `flatColor`（HDR rgb 原样，
蓝 `(0.4810,0.9521,1.8944)`、橙 `(1.3975,0.8325,0.2675)`、紫 `(0.9320,0.7622,1.8944)`）。
运行时按材质克隆 UV0 纹理、`uv0 += offset + frac(speed×t)`（负值 `x-floor(x)`），
加色层改为无光照 `SrcAlpha+One`、关深度写与投影。本批导出
`release/attachments-11220-effects`（56 套 / 75 GLB / 9,012 个可预览配对 / 567 个保留诊断，
1,050 件 / 214,488,726 字节，index `sha256:a53c7c86…`、inventory `sha256:fb5fa666…`）。
`set_defender` 的 `Shadow` 材质引用 PC 包不存在的 `images/Shadow_BC`，导出器以
`skip_missing_base` 丢弃该缺 albedo 批次（仅阴影平面），保留无人机本体，因此相比旧批新增 253 个配对；
`set_ghost` 与 `set_rating_power_holo` 只有 `ParticleEffectComponent`（`particlesStripe`/`mesh`/
`superEmitter` 等层），无静态几何，按 fail-closed 保留 542 条诊断。
`Birthday_Ten_Trace_mtr` 的材质确有 `(0,0.15)` 滚动声明，但其批次位于两层
`StateSwitcher activeState=0` 的非激活态，导出（按声明活动态）不含该几何——挂件状态选择
的语义待后续单独核对，运行时对该 GLB 无滚动效果。

「节日魔法」`set_dreams_ny24` 的 440 个已登记逐车配对现有三个 state GLB
（Star/SnowFlake/Tree），由 `tools/export_attachment_motion.py` 解析 SC2 的
`Added → Random(n=2) → ActivateState` 状态脚本生成：每个 GLB 含挂件主体、
两层加色光效网格、7 轨 DVAF 动画（11 s，loopStart 3 s）和
`wotbTextureScroll`/`angleBlend` 材质参数，`attachments/index.json` 在挂载点写
`variants`。旧静态导出（56 三角形光效网格、无主体）已被替换。WotbTools 每次
随机选一个形态，播放 GLB 动画，并把 `additiveTint` 材质切成 `SrcAlpha+One`
无光照 halo。

#### 全量挂件效果资源

`tools/export_tank_attachments.py` 在现有 GLB 和挂载点旁生成 `effects/index.json`。`items`
按挂件键映射相应的客户端场景 URI，`scenes` 按实际 SC2 路径列出结构化场景、原始 SC2/SCG
及其资源绑定。场景资料保留各画质和各形态、状态脚本、骨骼、材质、发射器、粒子触发和
网格绑定。`clips` 把原片段映射到解包后的 DVAF 文件，验证长度与 CRC，记录时长和轨道数。
`sprites` 提供解包图集、逻辑尺寸、原始裁边和每帧矩形，同时保留源描述文件。导出检查
画质发射器引用、克隆发射器及网格 ID。Maxim 的一个 `enableFlow=false` 槽引用了客户端
缺失的 `test/Noise/Noise_38`，索引保留该禁用引用，其余活动粒子纹理均有资源。

11.22.0 批次 `release/attachments-11220-effects` 共 1,050 件 / 214,488,726 字节，其中
`effects/` 975 件 / 137,543,185 字节。覆盖 56 套挂件、75 个场景、80 份动画、151 个
粒子组件、125 个精灵资源、94 张图集与 734 个精灵帧。`index.json` SHA-256 为
`6f51ba190d34bf2ec68d646964bd6e0b20bfbd776bb1fff7f7c90ea0672433bc`，`inventory.json`
为 `595db06c4453553070fa34a6a91a38deb2d7bb17b096fec5e7b9127875851688`，`effects/index.json`
为 `be8cd7c12638cdc983702bcb36bcdac94beb4e14effb2bf714f3ec68045cd9f3`。75 个 GLB（含 state
变体）与 effects 资源已并入本地 `11.22.0` 测试数据集（当前 release
`20261202-particle-fix`，content digest `sha256:21fa8b1e…`，`verify --full`
PASS；holiday 批次为 `20261202-holiday-attachments` / `sha256:3a41c1be…`）；WotbTools
通过 `attachments/index.json` 的 `variants` 读 state GLB，播放 GLB 动画与加色 halo。
`set_ghost` 和 `set_rating_power_holo` 的发射粒子/固定精灵现已写入场景
`extras.ambientParticles`/`ambientSprites`，mesh/superEmitter/条带层仍只有
`effects/index.json` 资源。

本地 `11.22.0-cosmetic-motion` 从场景活动节点输出 glTF 骨骼轨道和 `wotbTextureScroll` 材质动画。
挂件在 scene extras 中输出 `ambientParticles` 与 `ambientSprites`。传奇涂装按挂载部件将同样的
字段写入 DAVA 坐标系内的 GLB 节点，并沿用该节点的 `wotb.poseAnchor` 跟随炮塔或炮管。
只有特效的场景可独立导出。同一挂件有多个部件时保留成功部件并记录 `partial`、`warnings`，
因此「魂引者」可在 257 个配对播放车库主体和四层粒子。击杀事件驱动的灯、账号段位状态、
粒子网格、条带和嵌套发射器仍依赖客户端行为，原素材继续由效果索引提供。

#### 挂件动画与车库粒子预览

同一 SC2 可有多个同名实体。`attachmentSkins` 按实际导出的蒙皮实体记录关节 UID → GLB 节点，
共享 DVAF 文件可以向各自的骨架写入独立通道。「夜之翼」的三个 `MaxScene` 各得 15 条轨道。

挂件 SC2 如有唯一由自身触发的 `TankIsShownInNewScreen` 自定义粒子启动动作，装甲预览从该动作归属的
实体子树播放粒子，并使用其作者延时。在 `TeslaGun.sc2` 中，该动作位于 `FX_Hangar.sc2`，
延时 7.267 秒。共有两层光晕可按源图层参数播放。旧预览同时读取了战斗分支并把多种粒子
模式改成面对镜头的精灵，输出 144 层。新预览保留显式禁用状态，车库分支中无法还原的混合、
朝向和 Fresnel 参数由完整资源索引保留。
[DAVA ActionComponent](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Components/ActionComponent.h)

本地 `11.22.0-preview-actions-v2` 的挂件为 1,052 件 / 241,952,774 字节，含 75 个 GLB 和 9,269 个可加载逐车配对。数据集共 17,631 件 / 15,146,664,905 字节，release `20261202-preview-actions-v2`，content digest `sha256:c9c5a799…`，manifest SHA-256 `d2cee2fd…`，已通过完整文件校验。

#### 特斯拉炮状态预览与车体阴影

`TeslaGun.sc2` 的 `ActionComponent` 将 `TankIsShownInNewScreen` 与车库特效相连，
将 `TankAliveInBattle` 与战斗效果及 `TeslaGun_anim_Base.anim` 相连，三个击毁事件各自
触发含 3.767 秒源动画的 `TeslaGun_anim_Shoot.anim`。普通击毁还单独启动炮口效果。
`TankDeadInBattle` 停止已启动的粒子，源动作没有在该事件停止基础骨骼动画。
资产索引的 `states` 指向独立预览，车库的启动延时为 7.267 秒，击毁动作为一次播放。
同一状态可重播。此处使用命名动作组构建独立预览，完整事件时序由客户端运行。

可播放的固定粒子使用原始距离 LOD、朝向和颜色曲线。出生窗口结束后，已生成的粒子继续到寿命结束。
客户端 `blending.slh` 标明模式 8 为 `BLENDING_FUSE_BLEND_ADD`，`particle-materials-fp.sl`
负责原颜色乘覆盖率及 alpha 的平滑衰减。共享精灵渲染器实现该混合公式。11.22.0 的粒子运行代码在条带分支中才把 `randomOffsetOnStart`
用于纵向纹理偏移。固定四边形有独立的 `randomFrameOnStart`，同一源层的多个投影平面共享起始帧。
`fresnel-shlick.slh` 的偏置和指数来自源层，按摄像机方向与粒子平面法线得到透明度。
尺寸曲线按源记录区分直线和三次 Bézier，后者用本段的两端斜率；车库电弧和随寿命缩小的光晕由此进入预览。
客户端 `GenerateParticle`（`0xaf3ee9`）按 XYZ 保存出生角，`AppendSimpleParticles`
（`0xf65150`、`0xf654d2`）在朝向基底内以 Y、X、Z 顺序组成旋转。Web 端沿用该基底与旋转，
并用旋转后的法线计算 Fresnel。车库 `Lightning_1` 的两张精灵含 X 或 Y 分量，
此前仅支持 Z 时这两张没有应用任何原始旋转。
透明度沿用原标记的阶跃、线性或三次曲线。粒子动作的 `stopAfterNRepeats=1` 停止出生后允许存量粒子自然消失。
车库和战斗开场的炮口闪光为单次动作，普通击毁敌车重启该粒子时为循环动作，弹药架击毁与撞毁仍沿用开场规则。

战斗分支另有 20 个采用 SCG 网格的圆柱和球状放电层、5 个速率发射层及 32 个声明
`softParticles` 的固定精灵层。固定精灵渲染目前缺少客户端深度差衰减，导致其与炮体相交时可能仍出现硬边。
速率层包含 4 个读取 `vehicle_speed` 的层，网格及发射器数据仍保存在效果索引。

车库主光位置与目标均基于车库锚点，再应用逆锚点变换。旧展台将车库空间的零点当作光照目标，
导致 IS-4 的阴影相机对准约 167 米外。修正后使用原方向光为炮管、车体和接影面生成阴影。
接影面放在可用履带几何底面以下 2 厘米。浏览器在离屏渲染中只切换炮管投影并只保留车体接影，
检测到 IS-4 车体有 328 个像素受到炮管遮光。

本地 `11.22.0-tesla-native-orientation` 包含 80 个挂件 GLB 和 9,269 个可加载逐车配对。`attachments/` 共 1,057 件 / 250,917,857 字节，测试包共 17,636 件 / 15,155,629,988 字节。release `20261202-tesla-native-orientation`，content digest `sha256:72c2ca1008d4919da16db2e0999285f5333001f86cd2ec2e631e0e1e1e8d82e2`，manifest SHA-256 `20e6c0323922b18d6f144742d0097a55c78c4645fe6bf1d74c497762ef8d617b`，通过完整文件校验。特斯拉炮车库含 13 个固定精灵平面，战斗待机及三种击毁敌车状态各含 159 个（105 个随视角衰减），自身被击毁后停止粒子。源距离 LOD 决定哪些平面出现。

#### 装甲查看器车库相机

默认使用无车库的装甲相机。选择车库后，WotbTools 采用客户端 `Data/optionsGlobal.yaml` 的 `Hangar 3D`
参数。滚轮与双指缩放线性改变水平视野角（0.1°/px，限制 30°–64°），转换为 Three.js 的垂直视野角。
镜头默认俯角参数 20.1°，高度目标 1.17 米，轨道水平半径 12.09 米，垂直比例 0.73。
回到无车库时恢复原相机的位置、目标及距离上限。装甲查看器保留用户的方位角和手动距离工具，
也保留适合装甲几何的近裁面。

#### 挂件混合与涂装反射

客户端 `blending.slh` 的粒子模式 1、2、3、5、7、8 对应普通透明、RGB 加色、alpha 加色、相乘、预乘透明、融合加色。挂件导出器按模式写入，WotbTools 的固定精灵和发射粒子共用混合状态。模式 4 和 6 未在该 shader 文件中定义混合因子，源声明保存在效果索引。真实导出中，「魂引者」额外接入 3 层 RGB 加色。浏览器像素断言验证黑色样本在纯加色和覆盖率为 1 的融合加色下保持原背景值 128，在普通 alpha 混合下变为 0。

`Textured.material`、`PBR.material` 和 `BlinnPhongAllQualities.material` 的 `AlphaBlend` 预设声明透明渲染。挂件导出的节日加特林玻璃、探照灯玻璃、`set_tesseract` 玻璃和 `set_defender_drone` 螺旋桨各有一个材质恢复为 glTF `BLEND`。`Textured.material` 使用 `KHR_materials_unlit`，有 `BLEND_BY_ANGLE` 的同类透明层沿用客户端角度衰减公式。

「缤纷」的 `anim_ny2022_camo_BC` 保留红色与近中性灰白底色。其 `anim_ny2022_camo_RM` 依客户端 RG 通道声明取粗糙度和金属度，贴图含粗糙度为零的全金属纹素，会放大反射取样差异。WotbTools 投影材质依据 `pbr-lighting.slh` 极致档公式，将按投影粗糙度计算的反射方向限制在原几何法线的正半球，并依 `pbr-fp.sl` 的顺序完成切线法线混合。环境图由浏览器 PMREM 预滤。

本地 `11.22.0-cosmetic-blend` 包含 80 个挂件 GLB、9,269 个可加载逐车配对、255 层固定精灵和 23 层发射粒子。`attachments/` 共 1,057 件 / 250,534,389 字节，测试包共 17,636 件 / 15,155,246,520 字节。`attachments/index.json` SHA-256 `336f37cb153148cb0ea1a113a4f5dd5a429117fed8a19a8a533029e2ca626281`，`attachments/inventory.json` SHA-256 `38dcc695c5e6dd37795063272b8e59c07a9a8e156b1338cbc128621bfa8411ae`。release `20261202-cosmetic-blend`，content digest `sha256:dd20b469a8bb5ac39f284daa653ab0838e0c170d8efe458b224e64bb99ffa08a`，manifest SHA-256 `a7c438c2a4486987a39f20e5be34834566fbb5c242b55d2180c5f3976f3e8adc`，完整文件校验通过。

#### 挂件蒙皮矩阵

DAVA 的 `SkeletonSystem` 逐级组合本地关节变换，再乘 SC2 原生 `joint.invBindPose`。
SC2 的 `Matrix4` 序列在导入列向量约定时转置，矩阵转四元数保留所选主分量的比例。
设顶点的导出烘焙变换为 `M`，GLB 的关节保留 `M` 父节点，逆绑定写成
`joint.invBindPose × inverse(M)`，使烘焙顶点的蒙皮结果与客户端一致。
「魂引者」的车库主体和提灯分别有 96 根骨骼，共两套蒙皮。绑定姿态及 DVAF 首帧
逐矩阵比较的最大误差分别为 `6.98e-8` 和 `1.92e-7`。
[DAVA SkeletonSystem](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Systems/SkeletonSystem.cpp#L140-L165)

本地 `11.22.0-native-bind` 重导 1,052 件 / 242,176,396 字节挂件，含 75 个 GLB 和 9,269 个可加载逐车配对。「魂引者」主体和提灯的绑定姿态与 DVAF 首帧均按原始逆绑定验证；SCG 权重存在 0.961–1.0000001 的量化偏差（另有少量 0.5 接缝顶点），导出统一按正权重和归一，主体 3 个批次与提灯 1 个批次全部写入 JOINTS_0/WEIGHTS_0，不再回退为静止网格。测试数据集为 17,631 件 / 15,146,888,527 字节，release `20261202-native-bind-particles-fix`，content digest `sha256:65318e98…`，manifest SHA-256 `af39e6fc…`，通过完整文件校验。新「魂引者」GLB 的 SHA-256 为
`81a7626dd172…`。

**涂装相位 `glb/<tank_id>/phase.json`（`tools/export_tank_camo_phase.py`）**：
`{schema:1, batches:{<部件节点名>:[a,b,c,d]}}`——把导出批次顶点 Y 还原到客户端波函数读取的
变换前空间（`nativeY = a·x + b·y + c·z + d`）。生成时对每辆车以 `capture_phase=True`
重导并与候选包内 `model.glb` **逐字节比对**，一致才写；742 辆中 740 辆通过，19217 与 20497
不一致（无文件，动画涂装按部分支持提示）。批次节点在 GLB 内全叫 `0000`，故按父部件节点名
索引（同部件批次共享同一烘焙矩阵，部件名逐车唯一）。

**候选包（本地）**：
- 装甲查看器 `release/viewer10-native-motion/datasets/11.22.0`，release
  `11.22.0-20261130-viewer10-camo-all`，14,304 件 / 14,768,365,840 字节，内容摘要
  `sha256:be2e36fbc6785dbe8308ad08f9394a95ceac8ea280a150901f8ef821b9568f34`，
  manifest `sha256:c0df2db9…`；相对旧 viewer10（14,168 件 / `sha256:4d838177…`）仅
  `camouflage/**` 变更（441/441 预设模型 + 裁边图卡，5,634 件 / 9,763,492,560 字节），
  挂件、车库与 740 份 `phase.json` 逐文件哈希不变；`asset_release.py verify --full` PASS。
  旧涂装目录 `release/camouflage-viewer10-11220-old` 保留回滚。
- 挂件/相位完整候选 `release/viewer10-native-motion/datasets/11.22.0-full`，release
  `11.22.0-20261201-viewer10-full`，14,307 件 / 14,770.0 MB，内容摘要
  `sha256:84d89b571b90431e9cd0af9a7ff61086b7c8cc3b561f34d20f37d793ef1271c4`，
  manifest `sha256:21e07ceb…`；相对 `11.22.0` 变化 `attachments/**`（73 GLB / 9,012 配对 /
  567 诊断）、`glb/19217` 与 `glb/20497` 的重导模型及恒等 `phase.json`（742/742 覆盖），
  `asset_release.py verify --full` PASS，未发布。原 `11.22.0` 保持已 stamp 内容不变。
- Normandy `release/11.22.0-normandy-particles-local`，release
  `11.22.0-20261130-normandy-particles-local`，7,843 件 / 4,545.9 MB，内容摘要
  `sha256:c0704e8c2b3da5b258b0769c4c93cccd27428181f02563ad41b152d372c65468`；
  `map/neptune/scenery.glb` 与 `map/neptune_02/scenery.glb` 换为新导出
  （52,794,108 B，`sha256:ac3f622824edc0693f26e077f9c922d48279cc8b8f4f04a2fcc59d250bdeef2c`，
  10 个 `ambientSprites` + 28 个 `ambientParticles`，nodes/meshes/materials 与基线完全
  一致），其余全部硬链接；verify --full PASS。上一候选 `...-normandy-smoke-local` 保留回滚。
  **尚未发布**（待用户视觉验收）。

### 5.7 客户端小地图（`map/<key>/mini.webp`）——**已退出地面链路**（2026-10-16 裁定：以 ±300 为准）

`src/wargaming/map_assets.rs` 把小地图 DVPL **原样**写成 `data/cache/maps/<space>.minimap.webp`
（`MiniMapSmall@2x` 优先），`scripts/export_asset_pack.py` 再拷成包内 `map/<key>/mini.webp`。

**实测（2026-10-16，36 张）**：把 `mini.webp` 与同图 `ground.webp`（±300 全幅渲染）对齐，36/36 都
**不落在 600 m 方框上**——小地图内容需要**放大约 3%–7%** 才能与契约全幅对齐（canal/himmelsdorf/
malinovka/mountain 聚在 0.962–0.968 ≈ 覆盖 620 m；medvedkovo 0.926），且外围"均匀带"只有 0–3 px
⇒ 多出来的**不是边框，是真实内容**（水面/场景可以超出 Landscape 的 ±300 框；canal 湖面在
`ground.webp` 里被切在画面外、在小地图里完整闭合）。**即：Landscape `worldBounds = ±300` 是地形框，
不等于客户端 HUD 小地图的覆盖范围。**

**处置（用户裁定，路线 B：以 ±300 为准，外圈不呈现）**：3D 地面贴图**四档统一改用契约化的
`ground.webp`**（`frontend/src/scene/playbackScene.js` 不再按画质档选 `res=mini`；`map-mini`
路由已从 `replaySource.js` 移除；守卫见 WotbTools `playbackScene.test.js`「地面贴图四档统一用
契约化的 `map`」）。历史影响：最低档曾把约 620 m 的小地图按 600 m 铺，内容被压缩约 3% 且圈外内容
摊进边界；2D 底图一直只有 ±300 框 ⇒ 低档 3D 与 2D 对不上（2026-10-16 用户报障）。

**仍在包内的 `mini.webp`**：保留（资产面 `res=mini` 与 `map_minimap_response` 的"提取缓存 → 客户端
随取随解 → 高清底图兜底"链未动），但**没有运行时消费方**；若要省包体（36 张合计约 3.6 MiB）可整体
下线提取与打包，属独立决定。**不要**按像素测量值给 `data/maps/<key>.json` 填逐图 `size_m`
（AGENTS.md：不做测量驱动的逐项决策；无权威判据时 fail closed 并上报）——若将来要走"呈现外圈"的
路线 A，须先取到客户端小地图的**权威世界框**（HUD/地图 UI 配置），再统一归一化重出。

---

### 5.8 版本变更 diff 通道（`/diffs`，2026-11-27）

**目的**：给 WotbTools 的「版本变更」页提供**相邻主线 dataset** 的语义差异，不把整包
逐字节差异直接丢给 UI。输入是两个已发布的 dataset 包（`version.json` / `manifest.json` /
`data/tank_cache.json` / `tank/*.json` / `game_data/*.json` / `research/**` / `map/**`），
不读客户端 `Data/` 源树。

**主线链是显式的**：`data/version_lineage.json` 写死每个 dataset 的前驱；工具**不猜**
上一个版本（缺前驱或链断裂 fail-closed）。当前链：`11.21.0 → 11.21.0_1 → 11.22.0`。

```bash
python tools/version_diff.py \
  --lineage data/version_lineage.json \
  --datasets-root release/datasets \
  --out release/diffs --all --strict
```

**输出布局**（`schema: 1`）：

```text
release/diffs/index.json
release/diffs/<from>__<to>/<fromRelease>__<toRelease>/
  meta.json          # tool/toolVersion/generated/pipelineChanged
  summary.json       # counts + 逐车/逐图卡片 + modelOnly + unresolved
  tanks/<tankId>.json
  maps/<mapId>.json
  items.json
```

`index.json.pairs[]` 同时带 `from/to` 的 `dataset/label/release/gameVersion/variant/
tankCount/contentDigest/manifestSha256/manifestGenerated/upstreamCommit/worktreeDirty`
与 `path`、聚合 `counts`。地图行（2026-11-28 additive）带**实例计数**：`scenery`（scenery.glb
带 mesh 节点数 = 导出器逐实例契约，节点名 = 来源 sc2 物件名；按名字多重集给出逐名
added/removed）与 `grass`（grass.bin 每实例 12 字节），UI 据此展示"场景物件/草地实例多了还是少了"。前端只依赖 `path` 与两边 `release`；页面会回读
`<origin>/v/<id>/version.json` 校验 release，不一致时告警（防止旧 diff 冒充新包）。
`summary.json.tanks[]` 与 `modelOnly[]` 每行带 `premium`/`collector`
（照抄 `tank_cache` 的 `is_premium`/`is_collector`，2026-11-27 additive；只用于前端
百科同款车名配色，diff 语义不读它）。

**语义配对（唯一权威，禁按样本统计分类）**：

- 坦克按 `tank_id`；新增/移除是真实增删。
- 配置按 `(turret_local, gun_local)`：`tank/*.json` 的 `turret_name` 为空，名字只作
  显示与回退；同键重复 fail-closed（进 `unpaired`，`--strict` 失败）。
- 弹种按 `type`（AP/APCR/HE/…），发动机按名字。
- 研发模块按 `(category, name_en, level)`；`unlock` 的 stem 先解析成显示名，避免 11.22
  客户端批量重命名引擎 stem（`Maybach_HL_*_N`）造成假变更。科技树 `sourceModule` 同法解析。
- 地图按仓库 `map_index.json` 的 `space` 聚合，**不按 `variantKey`**：11.22 的变体目录
  把 `variantKey` 写成自身，43 个目录会被误判成 7 张新图；真实图数是 36 space。
- destructibles 逐实例比较 `collision.health`、`type.health`、`collision_type`、原型
  文件/段、名称与位置；把「厚度/生命值变化」与 `CollisionVolume` 改名分开计数。
- 内部 ID（`shell_global_ids`、`localId`、`stem`、`gameVersion`）不参与语义比较。

**输出分桶**（避免把导出器世代变化当成玩法改动）：

- `changes`：真实参数/结构变化（按 `category` 分 firepower/mobility/survivability/armor/
  research/geometry/identity）。
- `schema`：只在单侧出现的字段，按**字段路径聚合**计数（`mechanics:187`、
  `stats.clip:249`、`skills.effects.lobbyIcon:20`），提示消费方 schema 升级，不逐车展开。
- `modelOnly`：仅 `glb`/`suspension`/`tread`/图标变化、参数无变化。
- `technicalOnly`：只有内部 ID/时间戳类差异的车辆数。
- `presentation`：`tank_images`（含 2x）、`map2d`、`cover`、`ground` 等展示层重生成。
- `artifacts`：模型 / 悬挂 / 履带变化，及 `data/` 新增/删除文件。
- `items`：consumables/provisions/devices/skills/camouflage 的逐项增删改 + schema，
  科技树节点/边单独计数。
- `unresolved`：未能配对的引用；非空时 `--strict` 失败，不允许静默丢弃。

**已发布结果（2026-11-28）**：`11.21.0→11.21.0_1` 仅 +1（Relic D3），0 语义变化
**当前实测（本机，2026-11-27）**：`11.21.0→11.21.0_1` 仅 +1（Relic D3），0 语义变化
（Rinoceronte 仅模型）；`11.21.0_1→11.22.0` +3 / -0 / ~19 辆（装甲 5、配置 10）、仅模型 7、
地图 36、schema `mechanics:187` + `stats.clip:249`、unresolved 0；物品 consumables 4 /
provisions 9，科技树边 0。回归 `tools/test_version_diff.py`（15 例）。

**炮管和配置覆盖修复（2026-11-28）**。`export_research_loadout.py` 将客户端逐炮 `<maxHealth>`
导为 `research/modules` 的 `turrets[].guns[].stats.maxHealth`，沿用 `DefResolver` 的内联覆盖共享、
同层重复标签取最后一个。比较器沿用逐炮塔的模块配对，两边均有数值时将差异输出到坦克 `changes[]`，
路径为 `research.gun:<炮塔>/<炮名>:<等级>.stats.maxHealth`，类别为 `survivability`，供 WotbTools
参数区和详情显示。单边字段保留在 `schema.stats.maxHealth`；历史版本对需从各自客户端补导两边。
仅配对配置的数值变化也会生成坦克条目，重复配置键仍归未解析；概要装甲按 `TankResolver::ArmorData`
的扁平字段（如 `hull_sides`）读取，沿用 `armor.hull.sides` 等输出路径。回归 18 例。

BlitzInfo 的 `11.22.0_1` 页面默认比较上一槽位 `11.22`，本次读取显示 0 辆数值变化及 1 个传奇涂装。
实际同口径对照是 BlitzInfo 的 `11.22` 页面（底稿 `11.21.0_1`），其 12 辆参数变化里，旧结果漏掉
Lycan（`_120mm_Kaliburn`，700→999999）和 Morbid（`_100mm_Gun_Oth96_Morbid`，100000→999999）。
数值变更已从两版客户端 `other/components/guns.xml.dvpl` 的 `<shared>` 核实。Equalizer 的模式系数
仍缺少已验证的双版本数据源，现有资产包的常规坦克装甲字段不包含该系数。
[BlitzInfo 11.22](https://blitzinfo.app/en/wg/11.22/changes) · [BlitzInfo 11.22.0_1](https://blitzinfo.app/en/wg/11.22.0_1/changes)

本地候选的同一版本对严格重算为新增 3 / 变化 21（装甲模型 5、配置 10）/ 未解析 0。
按客户端车辆 stem 对齐，BlitzInfo 的 3 辆新增、12 辆参数变化和 5 辆装甲变化均可定位到候选条目。
Equalizer 的两条系数分别为 Lorraine 120 Alby `1.18 → 1.15` 和 Matilda `3.64 → 3.10`。
两份候选用独立 release id，生产版本对与其来源包继续按既有 release id 对应。

**逐车装配（2026-11-28，比较器 0.1.2）**。用同一车辆 ID 在两版 `research/modules` 中的国别、
stem、等级、标签和槽位配合各自的物品目录计算可装配集合。消耗品／补给按客户端 `common` 模式、
`isAbility` 和 `vehicleFilter` 筛选，匹配块内条件用 AND，多个块用 OR，排除优先；`clip` 取车辆的
弹鼓／连发配置标志。装备取车辆 `optDevicePreset` 或默认预设的左右选项。仅两边都能识别的目录、
车辆，以及可判定的物品参与比较。以 stem 匹配，物品重命名、全局数值变化和目录顺序不产生逐车增减。
`changes[]` 与摘要 `chips[]` 使用 `loadout.<consumables|provisions|devices>.<stem>`，物品所在一侧携带
`stem` 和可用的 `name_*`，另一侧是 `null`。消耗品和补给槽位用 `loadout.consumableSlots`、
`loadout.provisionSlots` 的前后数值。类别 `loadout` 足以让车辆进入参数区。11.22 实测新增一条既有车辆
装配变化，Lorraine 120 Alby 的 `newAutoloader`（炮弹装填加速）。全局物品比较仍从 `items.json` 读取。

**物品字段详情（2026-11-28，比较器 0.1.3）**。`summary.json.itemChanges` 给消耗品与补给保留
物品身份、图标 stem、变更状态、字段路径与前后值。适用或排除规则各只有一个子句且其他谓词一致时，
以车辆 ID 列表的集合差输出 `vehicles.added/removed`，并用对应版本的国别与客户端 stem 解析车名。
规则结构或其他谓词变化时保留整项前后值。逐车 `loadout.*` 也携带物品目录的 `icon`，WotbTools
复用其 `common/research/icons/items/` 图标。`items.json` 保持原字段路径契约。

客户端车辆标签 `no_voiceover` 属语音元数据，在研发差异中统一排除，物品适用条件仍读原标签。
11.22 的 IS-2 Pravda SP、Firefly Saunders SP、Hetzer Kamesan SP、Tiger Kuromorimine SP、
Pz. IV Ankou SP 仅增加此标签，因此从研发列表移至技术记录。真实版本对为新增 3、变化 16、
技术记录 496、未解析 0。物品详情为消耗品 4 条、补给 9 条，均为车辆范围更新。

#### 本地资产伺服

`scripts/serve_asset_pack.mjs` 打开资产成功后才返回 HTTP 200。文件缺失时返回 404，文件权限错误返回 403，其他读取错误返回 500。传输开始后发生读取错误时，中断该响应并继续提供其他资源。

`scripts/serve_asset_pack.mjs` 第 5 个参数是 diffs 根目录（默认
**本地伺服**：`scripts/serve_asset_pack.mjs` 第 5 个参数是 diffs 根目录（默认
`release/diffs`），路径 `/diffs/...` 与 `/v/<id>/...` 共用同一 origin：

```bash
node scripts/serve_asset_pack.mjs 8129 release/asset_pack release/datasets release/diffs
# WotbTools: ?assets=http://127.0.0.1:8129&view=agent-version-diff
```

**发布约束**：`/diffs` 不是 dataset manifest 的一部分，也不进对象库的
**静态 `/diffs` 发布约束**：`/diffs` 不属于 dataset manifest，也不进对象库的
release 树。发布到 `https://assets.wotbtools.com` 时必须满足：

1. 两边 dataset 的 release 已上线且不可变；
2. diff 目录名含两边 release id，整棵树按该 pair 不可变，**禁止原地改写**；
3. 页面 release 校验通过（`/v/<id>/version.json` 的 `release` 与 `index.json` 一致）；
4. 旧 pair 保留回滚，不做「只保留最新」的清理；
5. 发布动作属对外变更，需单独确认。先落地不可变版本对目录，再原子更新索引。

生产 Caddy 的独立路由由 [WotbTools #1127](https://github.com/A158Coke/WotbTools/pull/1127) 部署。索引用 60 秒重新验证，版本对文件用 300 秒。
2026-11-28 14:22（北京时间）生产 Caddy 部署生效后，`/diffs/` 的 62 个文件（140,079 字节）已全部从公网回读。SHA-256、CORS 和缓存策略均匹配，两个版本对的目录、摘要与三份线上 dataset 版本戳一致。索引 SHA-256 为 `5a59983bf5e332ed3aa493589e9c233a128c49343c51c125821f3e7abea38d86`。
5. 发布动作属对外变更，需单独确认（本轮只落本地通道与 WotbTools 页面）。

**即时比较（2026-11-28）**。资产 origin 的 `/versions.json` 列出可选版本和发布身份，
`/v/<id>/{version,manifest}.json` 提供逐版本清单。服务 `tools/serve_version_compare.py`
从发布目录读取这三层元数据，核对 `dataset_id`、release、manifest SHA-256 与内容摘要后，
按选定方向调用同一个语义比较引擎。允许 active/deprecated 正式版和超测版组合。请求前缀为
`/compare/v1/<from>/<fromRelease>/<to>/<toRelease>/`，下面提供 `summary.json`、`items.json` 和
逐车、逐图明细。发布身份变化返回 409，浏览器重新读取版本目录。服务按两端有序发布身份缓存
最近 8 组结果，同一冷请求共享计算，最多同时计算两组。结果只缓存于进程内。

本地启动示例从 Agent 仓根目录运行。资产脚本将 `/compare/v1/` 转给本机比较服务，默认端口为 8135。

```sh
python tools/serve_version_compare.py --datasets-root release/datasets
node scripts/serve_asset_pack.mjs 8123
```

生产把比较服务接到资产 origin Caddy，读取只读的 `/srv/wotb-assets`。WotbTools Android 5.9.0
起用在线摘要做发布就绪检查，原生代理对 `/compare/v1/` 透传状态并跳过磁盘缓存。
旧客户端仍用上述相邻版静态 `/diffs`。资产服务的部署文件在 WotbTools 的资产 origin 分支。

比较器读取导出的资产包，`Data/` 源树和几何级差异由其他工具处理。WotbTools 负责页面与预览窗口。

---

## 六、许可


从游戏文件提取的数据（装甲数值、模型、图标）版权归 Wargaming，README 已有声明。
解除 BlitzKit 依赖只把来源从"第三方整理"换成"第一手提取"，**不改变权属**。

## 地形附加数据（让位掩码 / 贴地结构脚印）——已全部撤销

让位掩码（`cover.u16.bin`）与贴地结构脚印（`structs.u8.bin`）两代地形附加件均已撤销
（裁示：**只对齐客户端，不自行发明处理方法**）。**最终态：地形没有任何客户端之外的附加
数据**——包内 `map/<key>/` 只含 `terrain.u16.bin` + `terrain.json`（客户端高度图与元数据）
+ 场景/地面资产；打包器在 sidecar 化时清除历史 cover/structs 字段。地形渲染 = 纯客户端
口径（三判据 LOD + 两通道 morph + 真值高度场一份到底，前端侧实现见 WotbTools
`terrainMesh.js`）。

## 地形高度图布局与提取链（`terrainLayout` 2）

高度图自客户端 `3d/Maps/<space>/landscape/` 下唯一 `*heightmap*.dvpl` 提取（`fetch-terrain`
命令；size/tile 非 512/16 一律拒绝），经 `parse_heightmap` 两步：tile 块重排（块行主序 →
行主序）+ **corner 口径列镜像** `out[c] = grid[min(size−c, size−1)]`——引擎顶点 k 在游戏
x = min + k/size·span（`Heightmap::GetPoint` / `tilemask-vp.sl` 同口径），场景 x = −游戏 x
⇒ 输出列 c 的位置 (c/n−0.5)·span 对应源列 n−c，c=0 夹取到源列 n−1；源列 0（场景 +x 包围盒
边缘、可玩区之外）整列丢弃（n 列表示不下 n+1 个顶点）。产物 = u16 LE 行主序（行 0=南），
以 `map/<key>/terrain.u16.bin` 进包，配 `terrain.json`（`X-Terrain-Meta` 头的 sidecar 化，
写 **`terrainLayout: 2`** 与 **`terrainBinSha256`**——bin 的逐文件 sha256，与 manifest 同源：
`terrain.json`（no-cache）与 bin（max-age=3600）是两个独立请求，发布切换期可能错配
（旧 JSON+新 bin = 双重补正、新 JSON+缓存旧 bin = 漏补正），前端按该 hash 对 bin 的
URL 做缓存破坏即可保证配对；服务端 `/api/playback/terrain` 同链伺服（bin 与
X-Terrain-Meta 同响应返回，天然配对，无需该字段）。

- **缓存自描述**：`data/cache/terrain/{key}.hm.c2.u16.bin`（文件名带布局）。打包器仅无 c2
  时兜底打包且**不写布局标记**（消费端读不到 `terrainLayout` 会 fail-closed 回退 2D——
  必须重跑 `fetch-terrain --force`；不再按旧布局猜）；服务端不再伺服旧名（视作未命中走
  实时提取重写）；`fetch-terrain` 成功写入 c2 后清除旧名。
- **标记必须与字节一致**：消费端（WotbTools `terrainMesh.js`）要求
  `size`/`terrainLayout`/`zmin`/`zmax`/`span` 齐全；`terrainLayout: 2` 原样使用，
  `terrainLayout: 1` 仅作显式旧布局平移一列；缺字段/未知布局 fail-closed 回退 2D——
  不再按缺省 `layout=1`/`zmax=100` 解码（那会把 layout 2 的 bin 平移一列、高度缩放错）。
  `worldBounds` 必须是居中正方形（当前消费口径）；2026-10-18 对 36 张 `terrain.json`
  实测全部 `[-300,300]²`、`terrainLayout: 2`、0 违反。json/bin 两个请求的 HTTP 缓存错配
  窗口（见上）由前端按 `terrainBinSha256` 配对根除；有 sha 但无 WebCrypto 时也 fail-closed。
  **blitzinfo 的 `landscape.crop`/`m` 不在本仓契约内**：当前高度场按 `worldBounds` 全幅
  解释；若未来客户端数据出现非恒等 crop/矩阵，需先补契约字段与测试，不能按字段名直接猜。
- 手动覆盖 `data/maps/<key>.heightmap.u16.bin` 的契约 = corner 口径镜像数据（即
  `parse_heightmap` 的输出格式）。
- 重导链：`fetch-terrain --force` → `export_asset_pack.py` → `composite_overhead`（重导会
  覆写 overhead 烘焙地面，必须重烘——见 §5.5 世代硬约束）→ `--refresh-manifest` → 按 §5.2
  发布到 Alibaba origin 的新 release；
  地形件 ~512 KB/图 × 36 图，模型/地面纹理/场景 GLB 不受影响。
