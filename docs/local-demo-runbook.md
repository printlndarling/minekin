# 本地 1.20.1 Demo：启动说明与已知限制

这条入口给用户的是三件事：**一个能看的后台**（只读投影 + Dashboard 面板）、**一套可执行的基础资源技能**（从眼前看到的资源取木、拾取掉落物、按真实背包界面合成）、**一条自己决定下一步的游玩闭环**（没有人写下动作序列，做什么由世界读数决定）。

入口只有一个文件：`test-orchestrator/runner/demo.sh`。它不是第二套测试框架，而是 `run.sh` 的组合——里面每一步都走产品自己的代码路径。

## 一、这台机器需要准备什么

| 东西 | 怎么确认 | 怎么补 |
| --- | --- | --- |
| Docker，以及受控运行镜像 `minekin-runner:local` | `bash test-orchestrator/runner/run.sh doctor` | `docker build -f test-orchestrator/runner/Dockerfile -t minekin-runner:local .` |
| 一份 1.20.1 官方服务端 jar（离线模式专用） | 环境变量 `MINEKIN_SERVER_JAR` 指到的文件存在 | `uv run python tools/verify_supply_chain.py --version 1.20.1 --save-server .tmp/mc-1.20.1-server.jar --max-bytes 60000000` |
| 客户端 bundle（1.20.1 的 Fabric + 桥 + 版本库） | 入口会自己装进卷里 | 无需手工准备；首次冷装约 740 MB，15–25 分钟 |
| Node + pnpm（**只有 `--browse` 需要**） | `pnpm --version` | Dashboard 的依赖装在 `dashboard/` 下，`pnpm install` |

服务端 jar 是宿主机上的文件，路径用 `MINEKIN_SERVER_JAR` 给；`.tmp/` 只是本机缓存，不属于仓库。

## 二、四个入口

```bash
# 0) 只核对运行环境，不动卷
bash test-orchestrator/runner/run.sh doctor

# 1) 脚本化底座演示：加入、按住前进键走、向右转视角、交还按键
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar bash test-orchestrator/runner/demo.sh
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar bash test-orchestrator/runner/demo.sh --again  # 同卷同 Kin 根，跳过冷装

# 2) 基础资源技能：按 examples/skill-plan-gather-and-craft.json 取木 -> 拾取 -> 合成
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar bash test-orchestrator/runner/demo.sh --skills

# 3) 自主闭环：没有人命名步骤，PlayerMind 每一步看完读数再决定下一个技能
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_AUTONOMOUS_STEPS=8 \
  bash test-orchestrator/runner/demo.sh --autonomous

# 4) 看完这次会话：一条命令起只读投影、等它真的应答、再把面板对上它
bash test-orchestrator/runner/demo.sh --browse
```

`--autonomous` 与 `--skills` 的差别只有一处：前者交给会话的是 `--autonomous`，后者是 `--skill-plan`。因此**这条命令无法提前告诉你 Kin 会试哪几个技能**——序列是这次运行的结果，不是它的输入。`MINEKIN_DEMO_AUTONOMOUS_STEPS` 给一个步数上界（默认 12），因为每一步都是真实世界里的真实动作，走错一步要花掉它的超时。

`--skills` 读的是那份 JSON，操作者可以用 `MINEKIN_DEMO_SKILL_PLAN` 换成自己写的；它按原样传给容器里的会话，而工作树是以 `/src` 只读挂进去的，所以那个值必须是 `/src/...` 下的路径（把计划文件放在仓库里再指它）。其中 `craft` 一条可写 `"craft_all": true` 或 `false` 来点名要哪一笔点击：默认 `true` 是把成品放进背包的那一笔，`false` 是配方书的单点、成品停在光标上；写非布尔值会在解析期具名拒止（`skills[i] (craft) needs craft_all to be true or false`），而 run 文档的 `details.craft_all` 会写明那一次实际发出的是哪一笔。第五节第 10 条是这件事的判据依据。

固定种子的平坦世界不长树，所以 `--skills` 与 `--autonomous` 都会自己向 harness 要一段可破坏的资源（入口在内部设 `MINEKIN_DOMAIN_RESOURCE_TRUNK=1`，把橡木原木堆在 Kin 正前方）；没有可看的东西，选择器就无从选择。操作者**不需要也不应该**再手工设它：`demo.sh` 已经设了，而它和 `MINEKIN_DOMAIN_USE_TARGET`/`MINEKIN_DOMAIN_PROBE_SECOND` 同设会被 `domain.sh` 具名拒止。

想吃东西的场景另有夹具：`MINEKIN_DOMAIN_HUNGRY_KIN=1`（直接设在 demo 命令的环境里，`run.sh` 按名转发）会在 Kin 入服时给它三只苹果，再用一发短促高浓度饥饿效果把饥饿条清空——食用技能的前提是"饥饿条有空间"，而平坦受控世界不会在任何有用时限内自己把条耗下来。它与 `MINEKIN_DOMAIN_USE_TARGET` 同设会被具名拒止：使用键会先打中准星上的方块，那会让每一次进食都成拒绝。仓库里的确定性探针计划是 `examples/skill-plan-eat.json`（先转向空处让准星落空，再吃苹果）：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DOMAIN_HUNGRY_KIN=1 \
MINEKIN_DEMO_SKILL_PLAN=/src/examples/skill-plan-eat.json \
  bash test-orchestrator/runner/demo.sh --skills --again
```

自主入口同理，把目标留空就是"没有常驻目标的 Kin"（选择器自己决定先吃）：`MINEKIN_DOMAIN_HUNGRY_KIN=1 MINEKIN_DEMO_GOAL_PRODUCT= bash test-orchestrator/runner/demo.sh --autonomous --again`。两发都还没跑过活体（2026-10-03 首发被本机后台内存守卫中断），读数落地后按第五节编号补登。

## 三、跑完之后在哪里读结果

1. **终端里的 run 文档**。会话退出前，`domain.sh` 会把 Core 的 run 文档原样打印一行。`--autonomous` 那次要读的是 `run.autonomous`：`direction`（这次的目标）、`steps[]`（每一步的 `intent.skill / intent.reason / result / reason / attribution / result_observation_ref`）、`stop_reason`、以及 mind 自己的账（`decision_source`、`model_enabled`、`model_refusal`、`model_calls`、`model_spent_micro`）。
2. **面板**。`demo.sh --browse` 之后打开 `http://127.0.0.1:5175/?adapter=gateway&gateway=/gateway`。技能步那一组显示的是**最后一条已收口的步骤**：目标、当前动作、实际结果、失败原因、决策来源、模型拒止码。Ctrl-C 会把面板和只读投影一起带走。
3. **判定与证据**（可选）。这条命令的卷名必须和 demo 一致：demo 写在自己的 `minekin-local-demo`，而 `run.sh --shell` 默认挂的是规范卷 `minekin-runner-data`，不带卷名去查就是查错了地方。
   `MINEKIN_RUNNER_DATA=minekin-local-demo bash test-orchestrator/runner/run.sh --shell "python -m minekin_core evidence verify <run_id>"`。

步与证据里 `result` 的读法必须记住一条：CONFIRMED/FAILED/UNKNOWN 只由**后来的世界读数**判定，桥自己报的 SUCCEEDED 不算数；UNKNOWN 不会被自动重试。

## 四、把大模型接进来（可选，默认不接）

PlayerMind 读这几个变量，全部由宿主机传给容器，**仓库里不出现任何一个值**：

```bash
export MINEKIN_MODEL_PROVIDER=<提供方>
export MINEKIN_MODEL_BASE_URL=<服务地址>
export MINEKIN_MODEL=<模型名>
export MINEKIN_MODEL_API_KEY_ENV=<存放密钥的那个变量名>   # 注意：这里放的是变量名，不是密钥
export MINEKIN_MODEL_TIMEOUT_MS=8000
export MINEKIN_MODEL_RUN_COST_CAP=200000
export MINEKIN_PERSONA_SEED=<人格种子>          # 不设就是一个不同的 Kin
export MINEKIN_RUNNER_FORWARD_ENV=<存放密钥的那个变量名>  # 逗号分隔的“变量名”列表
```

`MINEKIN_RUNNER_FORWARD_ENV` 只接受变量**名**（字母/数字/下划线，不能以数字开头），名字不合法就直接拒（退出码 2），不会被拼进 docker 的参数里。密钥的值自始至终不进仓库、不进日志、不进任何提交物。

一个都没设的时候，这次运行仍然完整跑通，只是每一步的来源是 `local_reflection`，并且 run 文档与面板都会写出 `MODEL_NOT_CONFIGURED`——**这是明说的降级，不是假装问过模型**。

2026-10-05 本机实测（两条都可行）：①在 git bash 里 `set -a; . ./.env; set +a`，再 `export MINEKIN_MODEL_PROVIDER=openai_compatible MINEKIN_MODEL_RUN_COST_CAP=200000 MINEKIN_RUNNER_FORWARD_ENV="MINEKIN_MODEL,MINEKIN_MODEL_PROVIDER,MINEKIN_MODEL_BASE_URL,MINEKIN_MODEL_TIMEOUT_MS,MINEKIN_MODEL_RUN_COST_CAP,MINEKIN_MODEL_API_KEY_ENV,${MINEKIN_MODEL_API_KEY_ENV}"`，然后按第二节跑 `demo.sh --autonomous`（密钥只在变量里，回显与日志不出现）；②或直接用 `uv run python tools/run_real_model_demo.py --log .tmp/model-run.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json`——POSIX 形态的 profile 现在在脚本文本内 export，绕开 MSYS 对原生环境值的路径改写（`7be108d`）。**受控世界在 normal 难度、游戏内夜间会刷敌对生物**（2026-10-05 run-89 被史莱姆击杀 9 次、无反击/逃跑）；只验合成链的 run 给 `MINEKIN_DOMAIN_DIFFICULTY=peaceful`。

## 五、已知限制（具名，不用测试数量掩盖）

1. **合成这一步在 2026-09-29 那次运行里拿不到确认。** 那次真实运行的读数是：`break_seen_block`（取木）和 `collect_dropped`（拾取）都是 CONFIRMED，而 `craft` 是 `UNKNOWN / NO_CONFIRMING_OBSERVATION`，归因 `INSUFFICIENT_INFORMATION`。当时量到的边界是：配方点击确实发出去了，客户端进程和服务端连接在整段 5 秒判据窗口里都还活着（服务端日志里能看到加入与 15 秒后的断开），但那一步窗口内**没有任何新的被采纳读数到达** Core。**当时记下的那句"要区分就得扩 run 文档 / 封存 schema，那是主控保留的决定"已经按新读数作废**：run 文档本来就带 `details` 这个自由字段，现在它把三种收尾分开说（`newest_checked_tick` 等于 `pre_tick` ⇒ 通道安静；大于 ⇒ 帧到了而背包同步号没动；`gui_open=false` ⇒ 界面根本没被看见打开），schema 一格没扩。**"通过真实背包/GUI 制作基础工具"这一项目前的完成度**：点击已发出并被桥接受、判据窗口会说明它为什么没确认、默认点击已换成会把成品放进背包的那一笔（下面第 10 条），而"世界确认合成成功"那一格仍待活体读数。**那一格在 2026-09-30 由第 11 条的技能补上并量到了**（run `e1e981553a0d4ea69468f6bc07a88fb5`：木板与木棍两步 CONFIRMED，服务端存档背包 4 根木棍 + 2 块木板），而 `craft` 这一条本身按第 12 条停在 `UNKNOWN`。
2. **合成产物落在结果槽之后无人取走——这一格已经在 2026-09-30 关掉。** 原先的说法（Core 没有"从结果槽点击取物"这个技能、契约里也没有）**按读数作废**：1.20.1 的桥在**已封的字节上**就吃槽位点击（`docs/validation/v1201-autonomous-loop-and-registry-renewal-2026-09-30.md` 第八节有 file:line），而 Core 侧现在有了 `craft_take_result`（第 11 条）。它读到的确认不靠桥自报：run `e1e98155…` 的 `details` 写明两笔点击、revision 1699→1732→1754，服务端存档背包 4 根木棍 + 2 块木板。仍然在的是第 11 条末尾那一格——光标存放的第三笔在活字节上还没被需要过，也就还没被活字节验证过。
3. **面板上的技能行不带模型的配置与花费。** `model_enabled`、provider、`model_calls`、`model_spent_micro`、`model_cap_refusals` 只记在 run 文档的 mind 段里；台账的技能行不携带，这两格对只读投影恒为 `not_wired`（措辞与 `mockFixtures.ts` 逐字镜像，防两侧漂移）。**行为参数是这次唯一从 bundle 的 run 文档解析出来的一格**：`behaviorParameters` 读的是 `run.autonomous.steps[].intent.arguments`（脚本运行没有自主段时退回 `mind.executing_arguments`），所以只有**已封且 `verify_addressed_bundle` 校验通过、bundle 里带 run document** 的 run 才有读数，未封的活 run 与不满足任一条的 bundle 一律写成具名缺口而不是空串。投影仍然不改写历史封证，只在读取侧解析已被摘要钉过字节的那份 run document。
4. **本次演示里"里程碑/目标"不是大模型选的。** 这里要分清两件不同的事，别把它们混成一句。其一，**答的是哪一步技能**：这台机器先前确实没有可用的模型凭据，所以那一阶段的意图全部来自 `local_reflection`（`MODEL_NOT_CONFIGURED`）；自 §四 那条 OpenAI-compatible 配置接上之后，这一句作为"当前事实"已经不再成立——真实端点已在游戏内逐步作答，run `151e7dc1a64e4d94a66061904f7ce937` 每步的 `decision_source` 都是 `model`、`model_refusal` 为空（见六之十二），`local_reflection` 的读数原样保留为历史。其二，**目标里程碑本身**（要哪件产物、几件、朝哪个方向，即 `hold_stick` 那一条）：它自始至终由操作者用 `MINEKIN_GOAL_*` 递进去，Core 不读任何默认物品，大模型选的是"当前 attempt 哪个技能"而不是"要什么里程碑"。所以"由大模型自主选定里程碑/目标"这件事**仍未在真实游戏里验证过**；已经验证的是：没有人类逐步指令、没有预设动作序列，Kin 依然按读数一步步试下来，并在失败后调整。2026-09-30 的那次自主运行把"调整"量到了名字这一层：七步里前四步 CONFIRMED，随后 `turn_to` 连撞三次 `AIM_STALLED`，mind 段于是写下 `excluded_skills: ["turn_to"]`、`retry_budget: 2` 并以 `NO_FEASIBLE_SKILL` 具名收尾（见六之二）——这是改线，不是重试同一笔。
5. **桥字节与已封证据不一致这件事已经闭合（2026-09-30）。** 起因是本轮修了两处桥缺陷（界面其实没打开；观察者采集器在界面真打开后会让客户端崩一次），bundle 摘要变了，而 `tests/fixtures/registry/reviewed-tested-bundles.json` 那条 1.20.1 行还指着旧的 recipe/bridge 摘要。当时不是推测：2026-09-29 在本机用默认（registry）路径跑了一次 demo，安装在取 bundle 前就具名拒止并以 rc=11 退出，逐字读数：
   `{"category": "SUPPLY_CHAIN", "component": "launcher.provision", "operation": "fetch", "retryability": "OPERATOR_ACTION", "message": "recipe tests/fixtures/runtime-input/bundle-candidate-1.20.1.json digests to bd6afaee…, not the reviewed 8ce43e26…"}`。
   那两天里本说明的 2)、3) 因此带上 `MINEKIN_DEMO_BUNDLE_PROFILE`——这个旋钮是为"字节已经动了、封证还没续"准备的**证据中立的读法**，不是绕过。V1201 六案在新桥字节下续封、registry 行 renew 之后（读数见 `docs/validation/v1201-autonomous-loop-and-registry-renewal-2026-09-30.md`），默认路径已实测恢复：2026-09-30 本机 `demo.sh --again` 不带任何 profile 旋钮跑通，run `f19caae6a1be42608b0f833fe79dfbdb` 的 `auto_bundle` 段是 `{"bundle_id": "1.20.1-linux-x86_64-offline-java21", "recipe_path": "/src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json", "launch_plan_digest": "924931e574de…6cc0", "registry_revision": "c2aace9aed0b…", "status": "ready", "reused": 3639, "installed": 0}`，随后 `the session is playable`，前进与停止都被服务端看到，退出码 14 是 harness 到点停问（正常收尾），rc=11 的供应链拒止没有再出现。2)、3) 的命令因此回到默认路径；`MINEKIN_DEMO_BUNDLE_PROFILE` 仍然可用，用途是下一次"字节动了、封证未续"的窗口。旧封证与上面那条 rc=11 读数作为历史读数保留，不改写。
6. **会话是被停下来的，不是自己收尾的。** 本次 run 文档：`stop_reason: CONTROL_CHANNEL_LOST`、`outcome: BRIDGE_LOST`、`input_release_failed: true`（停止指令里那把租约 `unconfirmed: [290]`）。也就是说"交还按键"这一步在自主收尾路径上还没有确认闭环。**这一格在 2026-09-30 的自主运行里量到了闭环**：run `1d681c16750d4805a7603973f7175f99` 是 `input_release_failed: false`、`session_state: STOPPED`、`connection_state: PLAYABLE`，停止指令逐字为 `{"asked": [385], "released": [385], "unconfirmed": [], "nothing_held": [], "left_alone": [], "terminated": [385], "unresolved": []}`，而它的收尾原因是 `autonomous.stop_reason: NO_FEASIBLE_SKILL`（心的改线自己停下来的），不是控制器丢通道。历史上那次 `unconfirmed: [290]` 的读数原样保留，不改写。
7. **只在 loopback 上跑。** 不连接、不修改任何远程测试服；无 HOST/PERSIST、无在线认证、无公网访问。Dashboard 的通用写控制端点未开放，唯一已授权的写面是身份改名。
8. **`--gateway`/`--browse` 需要宿主机能起容器端口**，且 `--browse` 会在本机监听 8787 与 5175；脚本只会关掉自己起的那个容器，已经在跑的容器原样保留并报告。

9. **拾取现在会追着掉落物迈步，并且写明自己追了几步、判读到哪一帧。** `collect_dropped` 过去只按动作计划里的 `walk_seconds` 走一步，然后原地把整个判据窗口听完：2026-09-30 的 run `974a2d19a0a741ad9514437bbee7fc14` 就是这样在木头还看得见的时候结束成 `UNKNOWN / NO_CONFIRMING_OBSERVATION`（同一技能在 2026-09-29 的 run `0c10d0774f704f47a909728cf745135e` 里是 CONFIRMED，所以这一步不是恒败，是那一步没走到跟前）。现在它每读到一帧就重新朝掉落物当时的位置迈步——第一步仍是计划给的长度，之后每步 0.5 秒——并且只在剩余窗口还容得下"一步路 + 一帧可判读"时继续迈；否则停在最后一步留下的位置，把剩下的窗口用来听。无论成败，`details` 都带 `steps`（发出过几次迈步）和 `newest_checked_tick`（判读到的最新一帧的 tick）：`newest_checked_tick == pre_tick` 说的是通道安静（一帧都没到 Core），大于 `pre_tick` 说的是帧到了而东西没进包。这两种解释要改的东西不同，而只看 `post_tick: null` 分不出来——这也是这次改动的主要目的。同步的两格（`cognition_refusals`、`snapshot_rejections`）如果非空，还能进一步指出是感知门在拒帧还是客户端没再报。**这条只动 Python 字节，没动 bridge-1201，因此不触发 V1201 六案的重封；它的活体读数本轮还没取到（受控 runner 的容器引擎此刻对 `docker version` 返回 500，跑不了真跑），下一次 `demo.sh --skills` 的 run 文档可以直接判读。** 引擎恢复后读数取到了：`collect_dropped` 在 run `615eb862eb754aebb6a555904709821d`（`steps=1`、`newest_checked_tick=19068`）与 run `e1e981553a0d4ea69468f6bc07a88fb5`（`steps=1`、`newest_checked_tick=1699`）都是 CONFIRMED，`details` 那两格按设计把"追了几步、判读到哪一帧"写进了 run 文档；同一天也量到一次 `FAILED / NO_SEEN_DROP`，见第 14 条。
10. **合成的默认点击换成了那一笔会把成品放进背包的交易。** 依据是量出来的两件事：配方书的单点（`clickRecipe` 的非 craftAll）把成品留在**光标**上，而 Core 读得到的 `inventory` 与 `GuiScreenValue` 都不报光标那一格（`src/minekin_core/domain/perception.py`），于是 §4 那条「材料减少与产物增加同时出现在同步后的 revision 上」的判据在那一笔点击之后不可能满足——这正是历次 demo 把 `craft` 收尾成 `UNKNOWN / NO_CONFIRMING_OBSERVATION` 的形状。现在 `craft` 默认发 `craft_all=true`；技能计划可以逐条写 `"craft_all": false` 要回单点，非布尔值会在解析期具名拒止（`skills[i] (craft) needs craft_all to be true or false`），而 run 文档的 `details.craft_all` 写明那一次实际发出的是哪一笔。**这批只动 Python 字节**：`craft_all` 早就存在于 proto 与 bridge-1201 的**已封字节**里（`proto/minekin/v1/control.proto` 的 `GuiRecipeClick`、`BridgeIpcWorker` 的 `clickRecipe(..., craftAll)`），所以 V1201 六案的封证不受影响，证据 schema 也没动。**活体读数仍未取到**：`craft` 是否真的转成 CONFIRMED 要看下一次 `demo.sh --skills` / `--autonomous` 的 run 文档——2026-09-30 复量时受控 runner 的容器引擎仍对 `docker version` 返回 500（客户端 29.5.3 / API 1.54 那半有答复，Linux 引擎那半没有），跑不了真跑。**这一格后来量到了，答案是否定的**：引擎恢复后冷卷 run `615eb862eb754aebb6a555904709821d` 的 `craft` 仍是 `UNKNOWN / NO_CONFIRMING_OBSERVATION`，`details` 说 `craft_all=true`、`gui_open=true`、revision 19068→19167（帧到了而背包没给出确认）。默认点击不是收口，收口在第 11 条。
11. **仍欠的一格是「取走结果槽/光标那一笔」的显式技能——这一格已经在 2026-09-30 补上。** `craft_take_result` 按既有 GUI/输入契约发三笔：先 `GuiRecipeClick(craft_all=false)` 让配方书把材料铺进网格，再对结果槽 0 发 `GuiSlotClick(button=1, mode=QUICK_MOVE)`，只有在读数说材料已减而产物始终没进包时才补第三笔 `mode=PICK` 的存放点击，且只放进**最新一帧读数报为空**的那一格（放不进去就具名停在 `CRAFT_NO_EMPTY_SLOT`，因为"光标上那件东西无处可放"和"根本没合成"在读数上长得一样）。槽位坐标是换算的：读数报的是 PlayerInventory 的格子号（0–8 快捷栏、9–35 主包、空的不报），而界面点击吃的是当前容器的格子号（玩家 2×2 界面：结果 0、网格 1–4、主包 5–31、快捷栏 32–40）。**活体读数已取到**（run `e1e981553a0d4ea69468f6bc07a88fb5`，热卷，同一卷的上一次运行是 `615eb862eb754aebb6a555904709821d`）：`oak_planks` 与 `stick` 两步都是 CONFIRMED，`details` 为 `clicks=recipe_fill+result_quick_move`、`craft_all=false`、`gui_open=true`，第二笔之后 revision 1699→1732→1754 就满足了 §4 的判据，因此第三笔存放点击没有被需要。**服务端自己存下来的 player.dat 是独立的一格证据**：那次运行结束时背包里是 `minecraft:stick ×4`（槽 7）与 `minecraft:oak_planks ×2`（槽 8），没有 `Carried`——成品确实进了背包，而不是桥自报成功。
12. **craft_all 这一笔在活字节上仍不足，这一次是有名字的。** 冷卷 run `615eb862…` 的三件证据把范围收到一处：客户端日志里 `bridge clicked recipe minecraft:oak_planks (craftAll=true)` 说点击确实发出并被接受；`advancements/…/oak_planks` 的 `done: true`（`has_logs` 在点击前两秒达成）和存档 `recipeBook` 里的 4 条配方说明配方书侧是开着的，"配方书不认识这笔点击"那条猜测被排除；而同一份 player.dat 里 `Inventory` 是 **0 格**、没有 `Carried`。合起来的读数只支持一种说法：材料离开了 PlayerInventory（进了 2×2 网格），到存盘那一刻没有任何东西回到背包。于是第 10 条那句"默认点击已换成会把成品放进背包的那一笔"在活字节上并不成立，`craft` 保留原样而收口改用第 11 条的技能。
13. **木镐这一步卡在 2×2 网格，不在技能上。** `craft_take_result` 已经在 2×2 里连过两配方（木板、木棍），但 `minecraft:wooden_pickaxe` 需要 3×3 工作台的网格；玩家自带界面装不下它，而本项目还没有"放下一个工作台"的技能（`SKILL_OFFER` 里没有放置这一步）。也就是说"最终取得木镐"这一目标欠的是**放置技能 + 木板数量**（一次采木 = 4 板，镐要 3 板 + 2 棍，还要先摆台），不是合成判据。这一条留给主控决定要不要把 S2 的收口范围扩到放置。**2026-09-30 起这一格多了一层：Core 不再把 3×3 的配方发给只开 2×2 的技能。** 配方现在按产物从 `src/minekin_core/domain/recipe_catalog.py` 解析，装不下的形状具名返回 `CRAFT_GRID_TOO_SMALL`（归因 `SKILL_NOT_IMPLEMENTED`），心因此永远不会为木镐发出那一笔点击——见第 16 条与六之四。**2026-10-01 更正首句并追加活体读数：** 上面那句“还没有‘放下一个工作台’的技能（`SKILL_OFFER` 里没有放置这一步）”按现字节作废——`use_target`（第 16 条）已进 `SKILL_OFFER`，act 路径的 `build_plan` 会为净欠的 3×3 形状按 `Recipe.opens_grid_side` 预留 `crafting_table` 这一步，合成技能再按打开界面的有效边长（`crafting_grid_side`）取配方，所以工作台是被通用计划排出来的一步、也是能在开好的 3×3 窗口里点的配方，不是产物专用链。真机 run `f016077a47f54596ae53acf15d1c2a36`（demo2 就绪卷、缓存命中，真实模型 `model_enabled=true`、12 次调用）把这条链走通到了“选中要放的台”：break oak_log → collect oak_log → craft oak_planks → close_screen → craft `minecraft:crafting_table` → close_screen → `select_hotbar slot=8 expected=crafting_table`，这七步逐笔 CONFIRMED，没有一步是产物专用链。它停在下一手：`use_target_refusal` 只在准星报出 BLOCK/ENTITY 时才接受放置，而 Kin 站在原木被砸的位置向前扫视、准星迟迟没落到地面方块，于是 `use_target` 从未进入可行集；模型连发 `turn_to`（pitch −18、yaw 135/180/225）找落点，三次 `AIM_STALLED` 耗尽 `retry_budget=2` 后按名排除 `turn_to`，收尾 `stop_reason=NO_FEASIBLE_SKILL`、`goal_met=false`。所以“最终取得木镐”这一目标此刻仍记为未完成，欠的是**放置之前取到一个可放置朝向这一步的健壮性**（turn_to 在该俯角反复把已达成的转向判成停），而不是合成判据、也不是缺放置技能。排在下一轮：修正该俯角一带的转向停顿判定，或在心侧给“手持可放置方块却无准星目标”补一个朝脚下地面取朝向的通用手。
14. **`collect_dropped` 现在会追掉落物，但它要求的"看得见"并不恒成立。** 三次运行里两次 CONFIRMED（`615eb862…` 的 `steps=1, newest_checked_tick=19068`；`e1e98155…` 的 `steps=1, newest_checked_tick=1699`），一次 `FAILED / NO_SEEN_DROP`（run `8b8412ca182c4bb7b3764df5a5304d76`：`break_seen_block` 在 tick 1640 就 CONFIRMED，紧接着的 `collect_dropped` 在同一个 tick 的一帧里没读到掉落物）。所以这一步不是恒败，但也不是恒过——它把"那一帧里看得见"当成了前提，而木头从被破坏的那一格掉到地上时可能正好在视野锥之外。这一步的健壮性还欠一次改动（要么允许多帧重试，要么在破坏后重新瞄准掉落点）。
15. ~~面板说不出"心自己按名字停的线"~~ **已收口（2026-09-30，活体）**：台账加了 `AutonomousRunHalted` 一行，`goal / stop_reason / error / steps / confirmed / excluded_skills` 六个具名成员按 allowlist 投影进时间线，`action_id`、`lease_id` 与异常文本都不外泄（契约 §10、六之三）。面板那一格现在是 `decision AutonomousRunHalted | goal=hold_a_wooden_pickaxe, stop_reason=CONTROL_CHANNEL_LOST, error=ConnectionResetError, steps=4, confirmed=4`。仍然没收到的答案是"那个客户端 JVM 为什么走"——`error` 说的是哪一侧断的手（`ConnectionResetError` ⇒ 客户端那一侧重置了套接字），不是它离开的原因。

## 六、本次演示的读数（2026-09-29，run `0c10d0774f704f47a909728cf745135e`）

`--autonomous`，`MINEKIN_DEMO_AUTONOMOUS_STEPS=8`，热卷（同卷同 Kin 根），上界 2700 秒而实际约 1 分钟结束。

| 步 | 意图（`intent.reason`） | 结果 | 失败原因 / 归因 | 依据的读数 → 核对的读数 |
| --- | --- | --- | --- | --- |
| 1 | break the block in view for minecraft:oak_log | CONFIRMED | — | tick=1441 → tick=1513 |
| 2 | collect the minecraft:oak_log in view | CONFIRMED | — | 1513 → 1535 |
| 3 | craft minecraft:oak_planks for hold_a_wooden_pickaxe | UNKNOWN | NO_CONFIRMING_OBSERVATION / INSUFFICIENT_INFORMATION | 1535 → 1634 |
| 4 | look for the next thing the milestone needs | STARTED | AIM_IN_PROGRESS / ACTION_NOT_EFFECTIVE | 1634 → 1645 |

同一次运行还读到：`perceived_information_class: PLAYER_EQUIVALENT`，`cognition_refusals: {MANAGEMENT_ONLY_DTO: 4}`（管理侧 DTO 被感知门挡在心的世界模型之外——这是门在起作用），`entities_admitted: 20`，`snapshots_admitted: 1`，`confirmed: 2`，`goal_met: false`，`direction: hold_a_wooden_pickaxe`，`model_enabled: false / model_calls: 0`。

只读投影在同一份台账上的读数（`build_snapshot(/data, kin-local-demo)`）：`skillSteps` 状态 `known`，`stepIndex=4 / stepCount=4`、`goal=hold_a_wooden_pickaxe`、`skill=turn_to`、`result=STARTED`、`reason=AIM_IN_PROGRESS`、`attribution=ACTION_NOT_EFFECTIVE`、`decisionSource=local_reflection`、`modelRefusal=MODEL_NOT_CONFIGURED`，`modelConfig` 与 `modelCost` 两组为 `not_wired` 并写明理由。

这一档只声明"本地 1.20.1 的这条 demo 跑通了"，不声明 Minekin 整体完工。

## 六之二、自主闭环的那一份读数（2026-09-30，run `1d681c16750d4805a7603973f7175f99`）

`--autonomous`，热卷（同卷同 Kin 根，上一次是 `615eb862…`），`auto_bundle` 走默认 registry 路径（`status: ready`、`reused: 3639`、`installed: 0`、`registry_revision: c2aace9aed0b…`）。这一档和上一档的区别是**它跑的是第 11 条的技能**：心问的是 `craft_take_result`，不是 `craft`。

| 步 | 意图（`intent.reason`） | 结果 | 失败原因 / 归因 | 依据的读数 → 核对的读数 |
| --- | --- | --- | --- | --- |
| 1 | break the block in view for minecraft:oak_log | CONFIRMED | — | tick=1885 → tick=1960 |
| 2 | collect the minecraft:oak_log in view | CONFIRMED | — | 1960 → 1982 |
| 3 | craft minecraft:oak_planks for hold_a_wooden_pickaxe | CONFIRMED | — | 1982 → 2015 |
| 4 | craft minecraft:stick for hold_a_wooden_pickaxe | CONFIRMED | — | 2015 → 2037 |
| 5 | look for the next thing the milestone needs | FAILED | AIM_STALLED / ACTION_NOT_EFFECTIVE | 2037 → 2059 |
| 6 | look for the next thing the milestone needs | FAILED | AIM_STALLED / ACTION_NOT_EFFECTIVE | 2059 → 2081 |
| 7 | look for the next thing the milestone needs | FAILED | AIM_STALLED / ACTION_NOT_EFFECTIVE | 2081 → 2103 |

于是"取木→拾取→合成→成品进入背包"这一条链**在自主路径上也是靠读数确认的**（`autonomous.confirmed: 4`），不再只在技能计划那档里成立。

停止是心自己收的线，不是通道丢的：三次 `turn_to` 撞同一堵（`AIM_STALLED`）之后，mind 段是 `excluded_skills: ["turn_to"]`、`retry_budget: 2`、`current_intent: {kind: BLOCKED, reason: NO_FEASIBLE_SKILL, observation_ref: "tick=2103;generation=1"}`，`autonomous.stop_reason: NO_FEASIBLE_SKILL`；会话侧 `session_state: STOPPED`、`input_release_failed: false`，停止指令逐字 `release: {"asked": [385], "released": [385], "unconfirmed": []}`（第 6 条那一格因此闭环）。`outcome: BRIDGE_LOST` 仍是 harness 到点停问的收尾，退出码 14。

其余读数：`direction: hold_a_wooden_pickaxe`、`goal_met: false`、`intent_generation: 7`、`model_enabled: false / model_calls: 0 / model_refusal: MODEL_NOT_CONFIGURED`、四次意图全来自 `local_reflection`、`perceived_information_class: PLAYER_EQUIVALENT`、`cognition_refusals: {MANAGEMENT_ONLY_DTO: 4}`、`entities_admitted: 19`、`snapshots_admitted: 1`、`actions_applied: 6 / actions_refused: 13`。

同一份台账上的只读投影（`build_snapshot(/data, kin-local-demo)` 与 `build_timeline`，2026-09-30 本机对同一卷取的读数）与上面**逐行一致**：本次会话 33 行，`SkillStepRecorded` 七行按 `step_index=1..7` 排开，前四行 `result=CONFIRMED`（第 3、4 行的 `skill` 就是 `craft_take_result`）、后三行 `turn_to / FAILED / AIM_STALLED / ACTION_NOT_EFFECTIVE`，七行都带 `goal=hold_a_wooden_pickaxe, decision_source=local_reflection, model_refusal=MODEL_NOT_CONFIGURED`；快照的 `skillSteps` 取最后一行，因此面板那格是 `stepIndex=7 / stepCount=7`。输入释放也有行：六条 `InputLeaseGranted`（`control.{gui,aim,hotbar,move,mine,screen}.v1`）之后一条 `InputReleased | reason=EXPLICIT, had_lease=True`，再接 `FAILED→STOPPING→STOPPED`。`modelConfig`/`modelCost` 两格仍是 `not_wired` 并写明理由（第 3 条）。

**这一档量到一处 S3 要修的解释缺口**：心的收尾名没有落到台账上。run 文档里 `autonomous.stop_reason: NO_FEASIBLE_SKILL`、`excluded_skills: ["turn_to"]`、`current_intent.kind: BLOCKED` 都在，而台账那 33 行里**没有任何一行写这个名**——面板最新一行的解释是第 7 步的 `AIM_STALLED`，会话侧则是 `SessionInterrupted | outcome=BRIDGE_LOST`。只看面板的人会读成"通道被掐了"，而真实读数说"心自己按名字停的线，通道只是随后被 harness 停掉"。这一格排在 S3-C：把自主收尾的名字落进台账，让面板不靠 run 文档也能说出停在哪。

`goal_met: false` 与第 13 条一致：木镐要 3×3 工作台，而 `SKILL_OFFER` 里没有放置这一步。**这一档不声明木镐已取得**，它声明的是：S2 这条链在自主路径上按读数收口了（取木→拾取→合成→成品进包，四步全靠后来的读数确认），心在撞墙之后按读数把 `turn_to` 排除掉并具名停下，而面板对同一次 run 的七行解释与 run 文档逐行一致——除上面点名的那格收尾解释。

这一档只声明"本地 1.20.1 的这条自主链按读数收口了"，不声明 Minekin 整体完工。

## 六之三、收尾名落进台账的那一份读数（2026-09-30，run `a1d749937d864203ac50de8f98884882`）

`--autonomous`，同一枚热卷（server run 目录 `run-5`），`MINEKIN_DEMO_AUTONOMOUS_STEPS=8`。这一档是六之二末点名那一格（S3-C）的活体依据：**心的收尾名字第一次作为台账行存在**。

| 步 | 意图（`intent.reason`） | 结果 | 依据的读数 → 核对的读数 |
| --- | --- | --- | --- |
| 1 | break the block in view for minecraft:oak_log | CONFIRMED | tick=1602 → 1659 |
| 2 | collect the minecraft:oak_log in view | CONFIRMED | 1659 → 1680 |
| 3 | craft minecraft:oak_planks for hold_a_wooden_pickaxe | CONFIRMED | 1680 → 1713 |
| 4 | craft minecraft:stick for hold_a_wooden_pickaxe | CONFIRMED | 1713 → 1735 |

四条 `SkillStepRecorded` 之后是那一行新字节（台账位置 146，只读投影逐字一致）：

```text
26 decision AutonomousRunHalted | goal=hold_a_wooden_pickaxe, stop_reason=CONTROL_CHANNEL_LOST, steps=4, confirmed=4 | applied
```

它与六之二那一档的区别正是这一行要回答的：那一次是心把 `turn_to` 排除后具名停下（`NO_FEASIBLE_SKILL`），这一次是频道真的没了（`CONTROL_CHANNEL_LOST`）。`excluded_skills` 这次为空 ⇒ 按投影规整格省略，不渲染成 `[]`。本次会话投影 30 行，`action_id` 与 `lease_id` 零出现。

**这次量到的失败读数：`input_release_failed: true`。** 它不是"键被按在世界里没松"，而是"Core 没能道别"，两条要分开。时间线（都是同一卷上的字节）：第 4 步落在 10:12:13.933 → 桥的最后一条日志 10:12:13.972（`bridge refused mine 17e651ef274640338c65980f8b08b048: GUI_CONFLICT`）→ 台账 5.0 秒空档 → Core 的收尾从 10:12:18.960 开始（halt 行、`PLAYABLE→FAILED→STOPPING→STOPPED`、19.041 `SessionInterrupted`）→ 受控服务器 10:12:18 `Kin lost connection: Disconnected`、10:12:19 `Kin left the game`。`crash-reports/` 为空、`stderr.log` 为空、没有 `ClientExited` 行，而 `domain.sh` 的等待环以 `kill -0 ${session_pid}` 为条件、"stopping the session" 打印在 CLI 已退出之后 —— 所以次序是**客户端先没了，Core 的第 5 次发送撞上空频道**（`run_autonomous_loop` 把 `OSError/RuntimeError` 折成 `CONTROL_CHANNEL_LOST`），harness 随后的 `session stop` 对着一具空频道发释放，只能记 `true`。
键没有留在世界上：桥的日志里每次 `pressed` 都配了对应的 `released`，最后一次是 `applied 54aa5727…: holding []`（10:12:11），第 5 步的 mine 是被**拒**的（根本没按下）；停在世界里的只有开着的物品栏界面。§12 那层"桥在自己频道断掉时松手"的看门狗此时没有键可松。

两处具名缺口由此登记：
1. 客户端 JVM 为什么在 10:12:14~18 之间消失，现有工件答不出——而循环把异常对象吞了，只剩一个笼统的 `CONTROL_CHANNEL_LOST`。已按 TDD 补上名字：`AutonomousRun.stop_detail` 记**异常类名**（不含 message，理由见契约 §10），同名写进 run 文档 `autonomous.stop_detail`，并以 `error` 成员落进那一行台账。同一条命令再跑一次的 run `78be6675c11d4661bb9f2bc86f6fb283`（server run 目录 `run-6`，台账位置 176）就是这个名字的第一条真实字节：`stop_reason=CONTROL_CHANNEL_LOST, error=ConnectionResetError, steps=4, confirmed=4`，四条 `SkillStepRecorded` 与上一档同形（`break_seen_block → collect_dropped → craft_take_result×2` 全 CONFIRMED），释放读数仍是失败的那一条（`release: {"asked": [387], "nothing_held": [], "released": [], "unconfirmed": [387]}`、`input_release_failed: true`、退出码 14）。⇒ **`ConnectionResetError` 说明是客户端那一侧把套接字重置的，不是 Core 关掉自己的监听**，而这已是当前工件能答到的边界；至于那个 JVM 为什么走，要的是桥/客户端侧的下一次观测，不是这里再猜。
2. 第 5 步的 `GUI_CONFLICT` 暴露的是改线缺口：连续两次 `craft_take_result` 之后物品栏仍开着，心的下一个 `break_seen_block` 因此被桥按契约拒掉（`actions_refused: 8`），而它没有"先关界面"这一步可试——`SKILL_OFFER` 里没有 `close_screen`。这属 S3 的改线范围，与第 13 条的放置技能各是一格，都不在本档声明之内。

16. **合成现在是"按产物表达意图、按目录解析配方"，不再是写死的动作序列（2026-09-30，活体）。** 技能层早就参数化了（`craft` / `craft_take_result` 收 recipe id 与材料表，本身不认识"木"），写死的其实是**配方知识**：它此前只存在于 `player_mind.py` 的 `CRAFT_CHAIN` 表和技能计划里逐条手抄的 `recipe_id` + `materials` + `product_id`。现在配方知识有一处数据定义——`src/minekin_core/domain/recipe_catalog.py`（它就是 `docs/recipe-knowledge-gui-contract.md` 三分对象里的第一类：公开知识；不是账号配方书，也不是任何确认）——计划条目可以只写 `{"skill": "craft_take_result", "product": "minecraft:oak_planks"}`，`skill_plan.py` 从目录取回那三件再交给同一个技能；旧写法照旧解析（已提交的计划本身就是证据，不为新写法重写历史）。三种不可能各自有一个名字，不靠空结果让调用方猜：`CRAFT_RECIPE_UNAVAILABLE`（目录里没有这个产物）、`CRAFT_GRID_TOO_SMALL`（要开的网格装不下这个形状，检查在背包之前——对着装不下的形状多采木头是错的反应）、`CRAFT_MATERIALS_MISSING`（配方已知也放得下，这只包付不起）。前两个在解析期就具名拒止，模型编不出配方：它自造的 recipe id 到客户端只会是 `REFUSED_GUI_RECIPE_UNKNOWN`，它自造的材料表会花掉错的物品。`CRAFT_CHAIN` 同时降格为**演示夹具**——它的用途只剩"给 demo 一条走得完的顺序"，不再是产品的配方知识，真正的目标选择接替它时不需要新配方代码。**活体复用已量到**（六之四，run `461bbbf77d884b12a6d1cb814e8901db`）：只写产物的木板那一步 CONFIRMED（同步 revision 986→1019，§4 判据），而客户端日志里出现了 `bridge clicked recipe minecraft:crafting_table (craftAll=false)`——工作台这一产物不出现在任何夹具或旧计划里，它的 id 与材料表只可能来自目录这一处。**这一条不声明工作台已合成**：那一笔点击之后的判定停在第 17 条那一格。

17. **GUI 点击之后观测流会整段安静，这是历次 `craft UNKNOWN` 现在最像的真实成因（2026-09-30，两次运行同一形状）。** 六之四那两发都不是配方问题也不是材料问题：run `d7fafc30…` 的木板步在 `recipe_fill` 点击之后拿不到比 tick 1064 更新的一帧；run `461bbbf7…` 更干净——第 4 步 CONFIRMED 收在 1019，第 5 步（工作台）从 `pre` 到放弃都是 1019，`newest_checked_tick == pre_tick` 按第 9 条的读法就是**一帧都没到 Core**，而客户端自己的日志在同一时刻还在往前写（12:04:24 槽位点击、12:04:25 配方点击），`crash-reports/` 空、`stderr.log` 空 ⇒ 渲染线程活着，报帧的那条路没活着。同一格还有第二处证据：这两发的停止读数都是 `input_release_failed: true`（逐字 `unconfirmed: [246]` / `unconfirmed: [242]`，harness 只能把 JVM `terminated`），因为释放要走的就是这条已经安静的频道——键没有留在世界上（桥日志里每次 `pressed` 都配了 `released`），悬着的只有那个还开着的物品栏界面。**答不出的部分照原样登记**：界面开着时观测为什么不再报，要到桥/客户端侧的下一次观测才答得出，而 bridge-1201 是已封字节，本档不猜也不动。**这一条的成因在下一格被换了名字**（第 18 条，run `514bb121…`）：新增的读数计数排除了"帧到了却被按 replay 丢掉"这一支，而那一发的客户端日志**没有**继续往前写——所以本节上一句"渲染线程活着"只对 `461bbbf7…` 成立，不是两发的共同事实。

`goal_met: false`、`model_enabled: false / model_calls: 0`、`perceived_information_class: PLAYER_EQUIVALENT`、`cognition_refusals: {MANAGEMENT_ONLY_DTO: 4}`、`entities_admitted: 13`、`snapshots_admitted: 1`、`actions_applied: 6`。这一档声明的是：收尾名已经能从台账读出来，且一次频道丢失被诚实记成 `CONTROL_CHANNEL_LOST` 加一条失败的释放读数，而不是被折成成功。

18. **观测流为什么安静，现在有了名字：客户端在那一刻离开了世界，而 JVM 还活着（2026-09-30，run `514bb121303d493394101126c07858e3`，读数见六之五）。** 第 17 条留的那一问有两个候选，Core 一侧先各补了一个计数再跑：`WorldObservationStore` 把"到了但不比手上那帧新"从静默 `return False` 变成 `stale_tick_dropped` + `newest_stale_tick`，`SessionRun` 文档长出 `world_observations`（store 自己的台账）与 `world_observations_unheld`（帧到了却没人接）。那一发读回的是 `{"admitted": 16, "refused": 0, "refusal_reasons": {}, "stale_tick_dropped": 0, "newest_stale_tick": null, "newest_admitted_tick": 1108}`——**没有一帧被按 replay 丢掉，也没有一帧被完整性规则拒掉；1108 之后 store 什么都没收到**。"桥持续报同一 tick、store 静默丢帧"这一支由此排除，剩下的是客户端不再报帧。客户端日志给了同一时刻的另一半：最后一行是 `12:36:57.047`（`Loaded 16 advancements`，logger `net.minecraft.class_163`）在它上一条点击 `bridge clicked slot 0 … QUICK_MOVE`（`12:36:57.026`）之后 21 ms，而受控服务器同一秒写 `Kin lost connection: Disconnected` + `Kin left the game`；Core 的第二笔 `recipe_fill` 是 `12:36:57.5+` 才发的，客户端日志里**没有对应的 `bridge clicked recipe` 行** ⇒ 那一笔根本没被应用，第 5 步的 `NO_CONFIRMING_OBSERVATION` 是后果不是成因。进程并没有走：`session stop` 的 `terminated: [251]` 按 `adapters/launcher/orphans.py` 的规矩只列**探针说还活着**的 pid（已经没了的会被跳过、两个列表都不进），`left_alone: [357]` 是那台不归本会话管的受控服务器。于是这三份字节合起来说的是：进程活着、世界已经离开、渲染线程不再产出任何一行日志——报帧的 `END_CLIENT_TICK`、应用 GUI 点击的线程、桥那句"这次断线要分类"的日志（`bridge observed a disconnect…` / `bridge classified the disconnect as…`，一条都没出现）要走的全是同一条线程。**还答不出的**：客户端为什么恰在第一次取结果之后 21 ms 离开世界。`crash-reports/` 空、`/data` 下无 `hs_err*` 也无 `.hprof`、`stderr.log` 零字节、`logs/telemetry/` 空——现有工件里没有那次离开的理由，而要拿到它得在桥的网络线程上多看一眼，那是已封字节。本档到此为止把它记成"客户端侧的一次离开"，不再记成"Core 的观测通道丢了帧"。**这一条里"进程并没有走"那半句在下一格被更正**（第 19、20 条，run `4543d50a…` 的整张进程表）。

19. **关界面这一步在活体上站住了，而"第二次合成才出事"这个假设被时间线否证（2026-09-30，同一冷卷 `minekin-local-demo2` 上七发 run，逐字读数见六之六）。** 三件事各自有了字节。其一，`close_screen` 三次由**更晚的一帧**确认：run `354415bb…` 22724→22735、`8beea122…` 1394→1404、`2b88fc02…` 1080→1091，三发的 details 都是 `pre_sync_id "0"` → `newest_sync_id ""`、`screen_open "false"`（客户端给自己的合成界面报的是**空** `screen_id` 配 `sync_id 0`，所以这一对字段才进 details）；同一批字节也划掉了"关屏把通道弄安静了"这一支——关屏之后 store 仍在收帧（`354415bb…` 里重开界面和那笔配方点击都是在这之后被应用的）。其二，**UNKNOWN 与第几步无关**：`e23da02e…` 停在第 4 步（木板）的第一笔 `recipe_fill`，`4543d50a…` 同样停在第 4 步，`8beea122…` 与 `2b88fc02…` 停在第 6 步的 `SCREEN_NOT_CONFIRMED`（`clicks ""`、`gui_open false`，即重开界面的那一下没人接），`a44fcbd7…` 停在走路里的 `CONTROL_CHANNEL_LOST`，`47f72e29…` 停在 `collect_dropped` 的 `NO_SEEN_DROP`。把七发对在一起的是服务器那三行：每发都是 `joined the game` 之后 **5–14 秒**写 `Kin lost connection: Disconnected` + `left the game`（run-1…run-7 分别 11/10/5/14/11/10/10 秒），而那一刻在跑哪一步七发各不相同 ⇒ 成因的形状是"**客户端在进入世界之后一小段时间就不在了**"，不是"按产物合成这条路本身走不通"，也不是工作台或木棍这两个产物里的任何一个。其三，按"同步检查输入释放"的要求把七发的释放读数都留下：六发 `input_release_failed: true` 且 `release.unconfirmed: [pid]`，唯一一发 `false` 的是 `47f72e29…`（`{"asked": [248], "released": [248], "unconfirmed": []}`，客户端日志 `bridge released 0 input(s) after CORE_REQUEST (EXPLICIT)`）——它是提前停在 `NO_SEEN_DROP` 那一发，也就是唯一一发 Core 还来得及道别的。**这一发要说清安全边界**：`a44fcbd7…` 的桥日志里最后一次 `bridge pressed move.forward` **没有**配对的 `released` 行，也就是说"每次 pressed 都配了 released"只对之前那几发成立；那一发的键是随那个已经不在世界里的客户端一起没的，Core 只能记 `unconfirmed: [249]`。**不声明**：木镐没有取得（`goal_met: false`，七发都是），第 6 步的工作台/木棍没有一发拿到 CONFIRMED，且"客户端为什么离开世界"仍未答出。

20. **"进程并没有走"这半句现在由 Core 自己回答，而它给的是相反的答案（2026-09-30，run `8203e46e8fa947ffb82281678a39e768`，逐字读数见六之七）。** 技能步的等待不再只问世界：`application/world_skills.py` 的 `_wait_until` 把"还有没有子进程"和"有没有更晚的一帧"放在同一次等待里跑（`_outlive_client`，每 `CLIENT_EXIT_POLL_S = 0.25` 秒问一次 launcher 自己的 `supervisor.poll`），客户端一没，这一步立刻按名字停下——`reason: CLIENT_EXITED`、`details.exit_code`，不再烧完那 150 秒；发令之前子进程就已经没了也同样具名停下（那一笔还是发出去，只是不等人）。计划层 `skill_plan.perform_skill` 把这种离开收成 `UNKNOWN` 而不是 `FAILED`：命令已经出门，世界在那台 JVM 倒下之前可能已经变过，这是这一发读不出来的事实。自主循环 `autonomous_play` 据此把整次运行按同一个名字停住（`stop_reason: CLIENT_EXITED`，`stop_detail` 带退出码）。**于是第 18 条那两个候选第一次被分开**：那一发的第 5 步在几秒之内拿到 `{"skill":"close_screen","result":"UNKNOWN","reason":"CLIENT_EXITED","details":{"exit_code":"143"},"action_id":""}`、`skill_stop: close_screen`，而同一发的 `session stop` 说 `terminated: [253]`——同一个 pid，一份读数说它已经退了，另一份说还活着并且由它把它停掉。**这两份不能同时是事实，本档不选边，只登记为什么选不出来**：`adapters/launcher/orphans.py` 的止路在发信号之前只比命令行的摘要（`prove_process_identity` 读 `/proc/<pid>/cmdline`），marker 里记了 `started_at` 却不比对，所以"名字对得上"和"还是那一个进程"是两回事；这也是 `left_alone: [438, 335]` 那两行能出现的同一个机制（前几发的 pid 号在这台新容器里被 reuse，摘要不配 ⇒ 不动手，这是设计在生效）。**这一条同时把 18/19 两条的时间形状更正一次**：这一发不是"进入世界之后一小段时间就没了"——`started_at 15:03:39`（JVM）、服务器 `15:03:58 Kin joined the game`、`15:04:08 Kin lost connection: Disconnected`，而客户端日志的**最后一行**就是 `15:04:08 bridge applied screen … (SCREEN_CONTROL_CLOSE)`，Core 读到的退出码 143 是 JVM 收到 SIGTERM 之后自己 `exit(143)` 的那一个形状（不是 137，`memory.events` 那几发的 `oom_kill` 都是 0）。**新的前沿因此换了名字**：这一发 `outcome: BRIDGE_LOST` 在 `cli/session_runtime.py:506` 只有一个来源——观测 reader 抛了 `IpcProtocolError`——而 CLI 的退出码 14 就是 `bootstrap.py` 给的 `ExitCode.IPC_PROTOCOL`。所以结束的形状是"控制频道上先有一次契约破坏，然后会话收尾，然后那台客户端不在了"，而不是"客户端自己走掉把频道弄安静"。**答不出的那半句也有了具体的形状**：`IpcProtocolError` 在 `adapters/bridge/ipc.py` 有九处抛出点、每一处都带自己那句消息，可这句消息不进 run 文档，于是下一次活体还是只能靠三份日志对齐。**下一格因此不碰已封字节**：把那次契约破坏的理由名记进 run 文档（Core 侧、可单测），跑一发就知道是哪一条规矩被破。另外两处 Core 侧的诚实缺口一并登记：其一，`perform_skill` 的 `CLIENT_EXITED` 行带 `action_id: ""`，而那笔关屏的 id 是 Core 自己造的、已经发出去并被应用了（`81132da822274377b09b9cdb23e32892`）——行里丢了一个本可知道的事实；其二，`BridgeIpcWorker.applyScreen` 的顺序是先 `view.closeScreen()` 再 `publishResult(ACCEPTED)` 最后打那行日志，所以那行日志证明 `client.setScreen(null)` **返回了**，而 Core 仍只能判 `UNKNOWN`（这是规则在生效，不是缺陷）。**输入释放这一发是干净的那一种**：客户端日志里 `mine.attack` 与 `move.forward` 各 pressed 1 / released 1，`unconfirmed: [253]` 只是确认回不来，没有键悬在世界上。**采样账**：`.tmp/census-v13.log` 那份宿主机 `/proc/stat` 采样按构造就读不出被探的那个 pid（它不打印 pid，只数全机进程 churn，且从 pass 7 起容器已经不在了，六行之后全是 `No such container`），所以 v13 不再补，改由 Core 自己的 poll 作答。**不声明**：木镐仍未取得（第 13 条那一格没动），run-9 那一发（会话 `fee8b3c8…`）没有留下 run 文档，本档按"不是成一次运行"记、不当证据。

21. **第 20 条登记的两处具名诚实缺口各自有了一发读数，而合起来它们改写了"频道先坏、客户端后走"那句次序（2026-09-30，run `ec5330b5a7c74258a2bd20476e99ea0d`（server run 目录 `run-11`）与 run `dbc65e316e534364add732307926c020`（`run-12`，逐字读数见六之八）。** 其一，run 文档现在带 `bridge_lost_reason`——那句理由名是 Core 自己写的（`adapters/bridge/ipc.py` 九个抛出点各自一句固定的话，不含对端文本），两发读回的都是**同一句** `"IPC channel closed before a complete frame header"`。这一句把第 20 条末段那个推断更正了：那一支是**在帧边界上读到套接字关闭**时抛的，也就是说这几发里的"契约破坏"就是那台客户端离开的那一刻，不是它的前因——`BRIDGE_LOST` 与 `CLIENT_EXITED` 在这两发里是同一件事的两个名字，而不是链条上的两段。第 20 条那句"新的前沿因此换了名字"到此答完；仍然答不出的那句换了回去：**那个 JVM 为什么会收到 SIGTERM**（143 = 128+15），而它不在 Core 现有字节能答的范围里——要它得看 bridge-1201 的网络线程侧，那是已封字节，是主控的决定（B 分支），不是本卡继续猜的理由。其二，`CLIENT_EXITED` 那一行现在带上在飞的那笔 id：run-12 的第 5 步是 `{"skill":"close_screen","result":"UNKNOWN","reason":"CLIENT_EXITED","action_id":"bcb5aafb3f9241c99d1a1d354f4de909","details":{"exit_code":"143"}}`，而这个 id 在**客户端自己的日志里出现 0 次**（同一份日志的最后一行是 `16:04:34` 的 `Loaded 16 advancements`，它的上一条就是第 4 步那笔 `63aab7c5…` 的配方与槽位点击）⇒ 那一笔关屏**从 Core 发出去了、客户端没有应用它**。在把 id 带出来之前，那一行是空的，这一个问题根本问不出来——这就是这一格的全部用途。发令之前子进程就已经没了的那一支仍写空 id（`skill_plan.perform_skill` 的 pre-send 路径），两种形状各由一条单测钉住（`tests/unit/test_world_skills.py::test_the_exit_names_the_ask_that_was_in_flight_when_the_client_went`、`tests/unit/test_skill_plan.py` 那一对）。**输入释放这一发是"没有键悬着"的那一种**：`move.forward` pressed 2 / released 2、`mine.attack` pressed 1 / released 1，日志里最后一条 applied 是 `holding []`，`unconfirmed: [243]` 只说明确认回不来；悬在世界上的只有那个还开着的物品栏界面。**同一处矛盾第四次复现**：`supervisor.poll` 给 143（步内），同一发的 `session stop` 说 `terminated: [243]`（还活着且由它把它停掉），成因仍是第 20 条那一格——`orphans.py` 的止路在发信号之前只比命令行摘要，marker 里的 `started_at` 从不比对。这一发还顺带量到那机制的另一半：`left_alone: [438, 263, 248, 249, 253]`——前三发留在卷上的 marker 让每一次停止都多探四个 pid，而它们在新容器里命令行摘要不配 ⇒ 不动手（设计在生效，但"marker 会一发的接一发的留在卷上、每次停止都多探几个 pid"这一格本档登记出来，不改写）。**不声明**：木镐仍未取得（第 13 条那一格没动），`close_screen` 仍不在 `player_mind.SKILL_OFFER` 里（第 19 条那格仍归 S3），B 分支仍归主控。

22. **里程碑那一串合成不再是"谁手敲的一张表"，而是配方表算出来的顺序，活体读回的就是那一串（2026-09-30，run `78a12962a7b142aabe68718cf99474ef`，server run 目录 `run-13`，逐字读数见六之九）。** 这一格换掉的是 mind 自己：`CRAFT_CHAIN` 与 `CraftStage` 从产品路径上退下来（那串手写顺序本来就是 Demo 夹具，真正在跑的那份顺序一直住在 `examples/skill-plan-*.json` 里、从没被 mind 读过），`player_mind.GOAL_BUILD_PLAN` 改由 `domain/recipe_catalog.py` 的 `build_plan` 按配方推出来 ⇒ "想要一个产物"从此是一个 product id 加一个数量，不是一张有人抄过的表。**那条算术被当场量到**：木镐要 5 块木板而不是旧夹具写的 3，因为那把镐自己吃的木棍那一批还要再花两块木板（`3 planks + 2 sticks` 与 `2 planks → 4 sticks` 两行乘出来的），而这种错在世界上没有任何东西会发现。**活体上的切换**：第 3 步的参数是 `minecraft:oak_planks`（CONFIRMED，tick 1010→1044）、第 4 步换成了 `minecraft:stick`（`UNKNOWN`/`CLIENT_EXITED`，结果帧 1055）——两笔都不是计划文件写死的，是 mind 从当时那一帧背包算出来再交给 `craft_take_result` 的。第 3→4 那一换本身就是 netting 的读数：一批木板（yield 4）之后需求就清了 ⇒ 这一发进这一格时背包并不空（harness 自己那句 `the Kin root kin-local-demo already has a store on minekin-local-demo2 -- running on that filled store` 说的是同一件事），若在空背包上 5>4 会再要一批木板——那一支目前只有单测钉住（`tests/unit/test_autonomous_play.py::test_the_loop_walks_the_plan_as_far_as_the_grid_it_can_open`），**活体还没读到**。取木→拾取那一段在同一条新路径上又各确认了一次（`break_seen_block` 911→988、`collect_dropped` 988→1010）。**决策来源记清**：`decision_source: local_reflection`、`model_enabled: false`、`model_refusal: MODEL_NOT_CONFIGURED`、`model_calls: 0` ⇒ 这一发没有联系任何付费端点，走的正是无凭据那一条路。**第 21 条那两种形状在这一发上分开**：在飞的那笔 id `0843e155a7624d3ea97cc1250420d7b5` 在客户端日志里出现 **2 次**（`bridge clicked recipe minecraft:stick in …` 与 `bridge clicked slot 0 … QUICK_MOVE` 各一次），而 run-12 那笔关屏出现 0 次 ⇒ "发出去了"与"客户端应用了"从此是可分辨的两个事实，这一发是**发了且应用了、只是那一帧之后那台 JVM 不在了**。**输入释放是配对的那一种**：`move.forward` pressed 1 / released 1、`mine.attack` pressed 1 / released 1，最后一条 applied 写 `holding []`，`unconfirmed: [240]` 只说明确认回不来。**同一处矛盾第五次复现**：`session stop` 说 `terminated: [240]` 而步内读的是 143，本档按第 20 条原样登记、不选边；`left_alone: [438, 341, 243, 249, 253]` 是那四个（这次多了一个 `341`）早期 marker 再各探一遍。**不声明**：5 块木板这一需求未在活体上读到（这一发停在第 4 步），木镐仍未取得（第 13 条那一格没动），3×3 摆格与 B 分支仍归主控，`close_screen` 仍不在 `player_mind.SKILL_OFFER` 里。

23. **改线那一格现在按"更晚的一帧能不能把它说反"分道，而收尾行把那个名字带到面板上（2026-09-30，run `ced217a0d068418385a439084e3a47ca`，server run 目录 `run-14`，逐字读数见六之十）。** 三个具名前提在 `player_mind.record_result` 里不再走同一条路：`CRAFT_MATERIALS_MISSING` 是**能更线的**（背包空不空由世界说，往后一帧完全可能把它讲反），于是不烧任何重试额度（`attempts` 保持空），下一次直接问"有没有掉在地上的东西可捡"，而合成这一步本身留在候选里等下一批材料；`CRAFT_GRID_TOO_SMALL` 与 `CRAFT_RECIPE_UNAVAILABLE` 是**死路**（没有任何一帧能让 2×2 装下 3×3、也没有任何一帧能让目录里不存在的配方存在出来），第一句就把它排除。顺带补上归因的一处洞：`CRAFT_RECIPE_UNAVAILABLE` 原先不在 `_NOT_IMPLEMENTED_REASONS` 里，会被折成 `ACTION_NOT_EFFECTIVE`，读起来像"试过了没成"而不是"这张表里没有这个东西"。那个名字同名穿过四张面：`mind.last_precondition` → mind 段（run 文档）→ 台账 `AutonomousRunHalted` 的第七个具名成员 → gateway 的 allowlist（契约 §11），空串按 §10 既有的规矩整格省略；确认一步把它清空。**活体读到的那一格是省略那一格**：这一发的收尾行 raw payload 七个成员全在，`last_precondition` 为 `""`、`excluded_skills` 为 `[]`，面板字节因此是 `goal=hold_a_wooden_pickaxe, stop_reason=CLIENT_EXITED, error=143, steps=5, confirmed=4`，两格都没有渲染成 `=` 或 `[]`。**这一格因此只判成"更线路径的代码与契约完成"，不判成活体完成**：更线路径上的具名失败（`CRAFT_MATERIALS_MISSING` 从世界上回来）在这一发以及此前任何一发里都没有读到过——历发活体上的失败名字一直是 `CLIENT_EXITED`。另两处按实登记、不改写：其一，`error` 那一格代码路子上是 `halted.stop_detail` 原样投影，所以它在 `CONTROL_CHANNEL_LOST` 上是异常类名（六之三那个 `ConnectionResetError`）、在 `CLIENT_EXITED` 上是那台 JVM 的终止信号（这一发的 `143`），§10 那句"其余收尾为空串"说的是"没有 detail 的收尾"，本条按字节更正；其二，输入释放这一发又回到 `input_release_failed: true` 那一形状（`{"asked": [237], "released": [], "unconfirmed": [237]}`，而 `terminated: [237]` 是第 20 条那处矛盾的第六次复现），第 6 条那句"这一格已经量到闭环"只对 `NO_FEASIBLE_SKILL` 那种自己停下来的收尾成立，客户端先没的那一发确认永远回不来。**不声明**：木镐仍未取得（`goal_met: false`，第 13 条那一格没动），3×3 摆格、B 分支与 `close_screen` 进 `SKILL_OFFER` 仍归主控。

24. **固定木镐那一串目标从产品路径上换了下来，而"模型提出 skill + arguments"那一格在活体上读到了（2026-10-01，run `785936d2ffca4461ae11ea444c5d6643`，server run 目录 `run-17`，逐字读数见六之十一）。** 两面新的面把职责分开了：`domain/skill_parameters.py` 把"每个行为吃哪些参数"写成数据（种类、必带与否、上下界，加上 `MODEL_ARGUMENTS_UNKNOWN / MODEL_ARGUMENTS_MISSING / MODEL_ARGUMENTS_INVALID` 三个拒止名），`domain/goal_spec.py` 把里程碑写成一个 product id 加一个数量加一个来源物加一个朝向，从 `MINEKIN_GOAL_PRODUCT / QUANTITY / SOURCE_ITEM / DIRECTION` 读——**Core 不再持有任一默认产物**：环境不给就是"没有常驻目标的 Kin"（这是支持的形状，不是坏掉的），给了而拼错按 `GOAL_NOT_CONFIGURED` 拒在配置阶段。请求侧带上这次读数的真实摘要（`inventory` 计数、`craft_options`、`dropped_items`、`selected_slot`、瞄准的方块、生命与食物，以及里程碑那一格）和只就可行集声明的 `skill_parameters`；答复侧带 `arguments`。`PlayerMind._call_for` 是询问词汇变成计划词汇的那唯一一处，校验不过就按那个名字退回本地反思并把 `model_refusal` 记进文档，绝不换一个本地产物顶上。**木镐那一串现在只住在两处夹具里**：`demo.sh` 的四个 `MINEKIN_DEMO_GOAL_*` 旋钮（用的是 `${VAR-default}` 而不是带冒号那一种，所以 `MINEKIN_DEMO_GOAL_PRODUCT=` 空是一句真问——"给我一个无常驻目标的 Kin"；这一格不再只是注释：`tests/contract/test_runner_scripts.py` 把 `demo.sh` 那四行逐字抽出来在 bash 里驱动，unset 得到夹具默认、命名得到所报的 `minecraft:stick`/`16`、命名而空得到空串，而冒号形状在最后那一格会打印出木镐，因此这一断言不是空的），以及单测的 fixture。`application/player_mind.py`、`domain/goal_spec.py`、`domain/skill_parameters.py`、`adapters/model/openai_compatible.py` 四个文件里 `oak_planks / oak_log / stick / wooden_pickaxe / crafting_table` 五个名字一次都不出现，`src/` 全树除 `domain/recipe_catalog.py` 那四行配方表外只剩两处注释文字提到 item id（`model_access.py:509`、`perception.py:351`）；`tests/unit/test_goal_spec.py` 与 `tests/unit/test_skill_parameters.py` 各带一枚源码扫描钉住这一句，配方表一格未加。**复用**在两层都量到：同一枚循环对 `minecraft:stick` 里程碑与对"无里程碑"各走一遍（`tests/unit/test_autonomous_play.py` 的新格，其中 `test_the_loop_walks_the_plan_as_far_as_the_grid_it_can_open` 现在按 `CRAFT_GRID_TOO_SMALL` 那一个名字停下而不是耗到步数上限），活的那一发则把 `{"target_item": "minecraft:oak_planks", "quantity": 1}`（CONFIRMED 910→943）与 `{"target_item": "minecraft:stick", "quantity": 1}` 两笔从 socket 那头收进来，四步全部 `decision_source: model`。**本课先量的那一格要记下来**：前一发 run `31c3a430e5ad46ee8ce4689e72c3b2fe`（`run-16`）每一步都是 `model_refusal: PROVIDER_STATUS`、`model_calls: 5`，成因是本机脚本把 base URL 写成 `http://127.0.0.1:8818/v1`，而 provider 自己拼 `/chat/completions`（`openai_compatible.py:360`），harness 端点只对这一个路径答话、其余一律 404 ⇒ 拒止名老实记下了这次错配，也说明"接线通没通"这一问在活体上必须先去掉 `/v1` 再问；这一句已写进 `tools/run_fake_model_endpoint.py` 的模块说明。**不声明**：`goal_met: false`，第 4 步那笔在飞的 `craft minecraft:stick` 停在 `UNKNOWN / CLIENT_EXITED`（`stop_detail: "143"`、`outcome: BRIDGE_LOST`、`bridge_lost_reason: "IPC channel closed before a complete frame header"`），而客户端日志里那笔的 id 出现 **2 次**（`bridge clicked recipe minecraft:stick in ed3ef888…`、`bridge clicked slot 0 in ed3ef888…`）⇒ 那是"发了且应用了、只是那一帧之后没有确认读数回来"，第 20/21 条那面墙的第八次复现，判据与已封字节都不在本卡范围内；`input_release_failed: true` 同旧形状（`{"asked": [238], "unconfirmed": [238]}`）。按主控方向，**不再因"木镐尚未取得"追加专用业务步骤**。另具名登记一处可答而未答：模型的 `arguments` 进了 run 文档的 `steps[i].intent.arguments` 与 mind 段的 `executing_arguments`，但没有进台账 `SkillStepRecorded` / `AutonomousRunHalted` 那一行（那一行的八个成员逐字见六之十一）——面板因此说不出"模型当时要的是哪个产物、要几个"，而加那一名是证据格式决定，归主控。

25. **通用食用在活体上按"food 升 + 物品减 + 确认松键"三臂收口；同一发也是新候选 Bridge 字节的第一次活体（2026-10-05，run `65cd059e47f34214be9d4eccb7fcb65c`，server run 目录 `run-75`，逐字读数见六之二十五）。** 准备屏障（`b580ab7`：只观察会话先做完夹具与新鲜 HUD 再让动作会话另起）之后：`turn_to` CONFIRMED（tick 1323→1334）、`consume_item` CONFIRMED（`food_before "5" → food_after "9"`、`item_before "3" → item_after "2"`、`item_id "minecraft:apple"`、`newest_checked_tick "1378"`）、停止回执 `released: [458]` 且 `unconfirmed: []`、`input_release_failed: false`。入口侧按实登记一句：默认入口（Reviewed registry + `--auto-bundle`）对移动后的候选 recipe 如实拒止（首试 run-74 的那句 `SUPPLY_CHAIN` 拒止是设计在生效），显式 candidate profile（`MINEKIN_DEMO_BUNDLE_PROFILE`）是"字节已移动、封存未续"的既定路径。**不声明**：普通运行记录、非 sealed，registry/封存/晋级一字节未动；死亡→重生→继续的活体读数另记。

26. **死亡→重生→继续摘掉了它第一颗钉子：控制频道的 `EnvelopeGate` 允许名单漏了 `RESPAWN_INPUT_TYPE`；修后重生在活体上由更晚的存活帧 CONFIRMED 两次（2026-10-05，runs `4ed8b9e7…`/`run-77`、`a4c6d314…`/`run-79`、`c6ee8ccab0…`/`run-82`，逐字读数见六之二十五）。** 首发死亡夹具里 Bridge 读到第一条 `RespawnInput` 帧的同一秒 fail-closed（客户端日志关于它的唯一字节是 `bridge is failing closed (BRIDGE_FAULT)`，随后按设计取消客户端连接，Core 落 `BRIDGE_LOST`、`input_release_failed: true`、`exit 14`）——根因是允许名单与分派分支不一致：分派有的类型没进名单，`EnvelopeGate.validate` 先抛，异常又被 `run()` 的 catch 折成类别名且不打出来。修复＝名单提为 `controlEnvelopeTypes()` 并补项 + 新 Java 用例 `everyInputTypeTheControlLoopDispatchesIsAllowedOnTheControlChannel` 钉住"分派有的名单也必须有"（先红后绿）+ 三处无字日志补异常/动作名；Bridge 重建 `d06672e4…`/1,454,062B（两次同字节）、source `3ac2f8b5…`，candidate recipe/manifest 随移，registry 未动。修后 run-79：`INTERRUPTED / PLAYER_DEAD`（tick 810）→ `respawn` **CONFIRMED**（tick 821→832）→ 死后继续走步至 `STEP_BUDGET_SPENT`，`released: [185]` 且 `unconfirmed: []`；run-82 复现并多读两格——死后捡回死亡掉落（`collect_dropped` CONFIRMED）后继续合成，以及新日志行 `bridge applied respawn … (visible button)`。同日的公开归档两发（run-80/81）另把**"放置"第一次以 CONFIRMED 收口**（立桌并开出 `minecraft:crafting` 屏，详见六之二十五）。**不声明**：普通运行记录、非 sealed；宽屏上的最后一笔合成与"重获可采集目标"仍未收口。

## 六之四、按产物合成读到的那两发（2026-09-30，runs `d7fafc30bbec4231ba1b52a30b7be6a8` 与 `461bbbf77d884b12a6d1cb814e8901db`）
同一枚热卷（同卷同 Kin 根 `kin-local-demo`，第二发是 server run 目录 `run-7` 之后的下一次会话），计划换成第 16 条那份只写产物的：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_SKILL_PLAN=/src/examples/skill-plan-craft-by-product.json \
  bash test-orchestrator/runner/demo.sh --skills --again
```

计划五条：`turn_to` → `break_seen_block` → `collect_dropped` → `{"skill":"craft_take_result","product":"minecraft:oak_planks"}` → `{"skill":"craft_take_result","product":"minecraft:crafting_table"}`。两条合成条目**没有** `recipe_id`、也没有 `materials`——它们由目录解析出来，run 文档 `skill_plan` 那一格仍是 `["turn_to","break_seen_block","collect_dropped","craft_take_result","craft_take_result"]`，技能层看不出意图换了写法。

第一发 `d7fafc30…`（11:59:55 起，12:00:29 收）：

| 步 | 技能 | 结果 | `details` | 依据的读数 → 核对的读数 |
| --- | --- | --- | --- | --- |
| 1 | turn_to | CONFIRMED | — | tick=911 → 922 |
| 2 | break_seen_block | CONFIRMED | — | 922 → 987 |
| 3 | collect_dropped | CONFIRMED | `steps=4` | 987 → 1053 |
| 4 | craft_take_result（木板） | UNKNOWN / `NO_CONFIRMING_OBSERVATION` | `clicks=recipe_fill`、`craft_all=false`、`gui_open=true`、revision 1053→1064 | 1053 → **`post_tick: null`** |

`actions_applied: 10`、`actions_refused: 7`、`input_release_failed: true`（逐字 `{"asked": [246], "unconfirmed": [246], "terminated": [246], "left_alone": []}`）、`outcome: BRIDGE_LOST`、退出码 14。

第二发 `461bbbf7…`（12:03:57 起，12:04:30 收）在同一枚卷上把木板那一步走成了 CONFIRMED，并走到了第二配方：

| 步 | 技能 | 结果 | `details` | 依据的读数 → 核对的读数 |
| --- | --- | --- | --- | --- |
| 1 | turn_to | CONFIRMED | — | tick=871 → 888 |
| 2 | break_seen_block | CONFIRMED | — | 888 → 953 |
| 3 | collect_dropped | CONFIRMED | `steps=1` | 953 → 986 |
| 4 | craft_take_result（**按产物**的木板） | CONFIRMED | `clicks=recipe_fill+result_quick_move`、`craft_all=false`、`gui_open=true`、revision 986→1019 | 986 → 1019 |
| 5 | craft_take_result（**按产物**的工作台） | UNKNOWN / `NO_CONFIRMING_OBSERVATION` | `clicks=recipe_fill`、`craft_all=false`、`gui_open=true`、`pre_inventory_revision = newest_inventory_revision = 1019` | 1019 → **`post_tick: null`** |

`actions_applied: 4`、`actions_refused: 6`、`input_release_failed: true`（逐字 `{"asked": [242], "unconfirmed": [242], "terminated": [242], "left_alone": [246]}`）、`outcome: BRIDGE_LOST`、退出码 14。

客户端自己那一侧的日志（只读卷上 `…/logs/latest.log` 末行，第二发）逐字是：

```text
[12:04:23] bridge tapped screen.inventory
[12:04:23] bridge applied screen bfa60c96… (SCREEN_CONTROL_OPEN_INVENTORY)
[12:04:23] bridge clicked recipe minecraft:oak_planks (craftAll=false)
[12:04:24] bridge clicked slot 0 (button 1, SLOT_CLICK_MODE_QUICK_MOVE)
[12:04:24] Loaded 16 advancements
[12:04:25] bridge clicked recipe minecraft:crafting_table (craftAll=false)
```

这两发合起来能声明的与不能声明的：**能声明**的是第 16 条那半——只写产物的意图经目录解析成真实点击，木板那一步由同步 revision 986→1019 事后读数确认（不是桥自报），而 `minecraft:crafting_table` 这个在任何夹具里都没出现过的 recipe id 被客户端接受并点击（配方书侧没有具名拒止它）。**不能声明**的是工作台已经合成：第 5 步从依据帧到放弃一帧未更新（`newest_checked_tick == pre_tick == 1019`），按第 9 条的读法是通道安静而非"帧到了没确认"，所以这一笔的判定停在第 17 条登记的那一格，`goal_met: false`，本档不把它读成成功。第一发的木板同形：它在 `recipe_fill` 之后也再没等到新帧，同一技能在第二发是 CONFIRMED ⇒ 这一格不是恒败，也不是恒过。

## 六之五、那份新计数第一次改变结论的那一发（2026-09-30，run `514bb121303d493394101126c07858e3`）

同一枚热卷、同一份只写产物的计划（server run 目录 `run-9`，会话 `058d3f4d89b84567ab6d755d4c743b91`，12:36:27 起、12:37:02 收）。这一档要回答的是第 17 条留下的那一问：**GUI 点击之后那一整段安静，是"帧到了 Core 却被丢掉"，还是"根本没有帧"**。为此 Core 先各补了一个计数（第 18 条），再用同一条命令跑回来。

| 步 | 技能 | 结果 | `details` | 依据的读数 → 核对的读数 |
| --- | --- | --- | --- | --- |
| 1 | turn_to | CONFIRMED | — | tick=965 → 976 |
| 2 | break_seen_block | CONFIRMED | — | 976 → 1042 |
| 3 | collect_dropped | CONFIRMED | `steps=1` | 1042 → 1075 |
| 4 | craft_take_result（**按产物**的木板） | CONFIRMED | `clicks=recipe_fill+result_quick_move`、`craft_all=false`、`gui_open=true`、revision 1075→1108 | 1075 → 1108 |
| 5 | craft_take_result（**按产物**的工作台） | UNKNOWN / `NO_CONFIRMING_OBSERVATION` | `clicks=recipe_fill`、`gui_open=true`、`pre_inventory_revision = newest_inventory_revision = 1108` | 1108 → **`post_tick: null`** |

run 文档里那一格新字节，逐字：

```text
"world_observations": {"admitted": 16, "newest_admitted_tick": 1108, "newest_stale_tick": null,
                       "refusal_reasons": {}, "refused": 0, "stale_tick_dropped": 0},
"world_observations_unheld": 0
```

`stale_tick_dropped: 0` 与 `refused: 0` 一起把"桥持续报同一 tick、store 按 replay 静默丢掉"那一支划掉了：1108 之后 store 什么都没收到。`world_observations_unheld: 0` 说明接线是通的（`events_ignored: 0` 同向）。其余计数：`actions_applied: 4`、`actions_refused: 5`、`snapshots_admitted: 1`、`entities_admitted: 1`、`entities_rejected: 1`、`cognition_refusals: {MANAGEMENT_ONLY_DTO: 2}`、`perceived_information_class: PLAYER_EQUIVALENT`、`input_release_failed: true`、`outcome: BRIDGE_LOST`、退出码 14。

三份字节把时刻对到了一起（都是同一卷上的字节）：

```text
客户端 logs/latest.log 末两行
[12:36:57] bridge clicked slot 0 (button 1, SLOT_CLICK_MODE_QUICK_MOVE)
[12:36:57] Loaded 16 advancements            ← logger=net.minecraft.class_163, 1790771817047

受控服务器 /data/server-runs/run-9/logs/latest.log
[12:36:57] Kin lost connection: Disconnected
[12:36:57] Kin left the game
[12:36:58…12:37:03] No entity was found       ← 服务器还在跑，世界里已经没有人

台账（本会话）
12:36:57.523877 SkillStepRecorded  第4步 CONFIRMED
12:37:02.552048 SkillStepRecorded  第5步 UNKNOWN / NO_CONFIRMING_OBSERVATION
12:37:02.566549 SessionStateTransitioned PLAYABLE→FAILED
12:37:02.607889 SessionInterrupted {"outcome":"BRIDGE_LOST"}
```

客户端最后一行的毫秒是 `12:36:57.047`，在它前一条点击（`1790771817026`）之后 21 ms；Core 的第 5 步是在 `12:36:57.52` 记下 CONFIRMED 之后才发出那笔 `recipe_fill` 的。客户端日志里**没有** `bridge clicked recipe minecraft:crafting_table` 这一行——那一笔点击没有被应用。合起来：第 5 步的 UNKNOWN 不是"点击生效了但没有读数"，而是**发出点击的那一侧已经没有人接了**。

进程仍然活着：`session stop` 逐字 `{"terminated": [251], "left_alone": [357], "release": {"asked": [251], "nothing_held": [], "released": [], "unconfirmed": [251]}}`，而 `adapters/launcher/orphans.py` 的规格里 `terminated` 只列探针说还活着的 pid（已经没了的那个不进任何列表），`left_alone: [357]` 是那台不归本会话管的受控服务器。⇒ 那一刻是**进程活着、世界已离开、渲染线程不再产出任何一行日志**。报帧的 `END_CLIENT_TICK`、应用 GUI 点击的循环、桥自己那句"这次断线要分类"的日志（`bridge observed a disconnect…` / `bridge classified the disconnect as…`，整卷一条都没出现）要走的都是这条线程，这与第 17 条观察到的"整段安静"完全一致。

释放那一格按"同步检查输入释放"的要求再核一次：桥日志里每次 `pressed` 都配了 `released`，最后一次是 `bridge applied 5b6575ee…: holding []`（12:36:56），第 4、5 步都不按键；`unconfirmed: [251]` 说的是"Core 没能道别"，不是"键被留在世界上"。世界悬着的只有那个开着的物品栏界面——第 13 条那格缺口（`SKILL_OFFER` 里没有关界面这一步）的又一发依据。

这一发能声明的：木板仍由只写产物的意图合成并 CONFIRMED（同步 revision 1075→1108，§4 判据），新增的两个计数在真实 run 上第一次把 UNKNOWN 的成因从"Core 的观测通道丢帧"改写成"客户端在那一刻离开世界"，且 `stale_tick_dropped` 不是靠单测而是靠活体字节站住的。不能声明的：工作台已经合成（`goal_met: false`），以及**客户端为什么离开世界**——`crash-reports/` 空、`/data` 下无 `hs_err*` 也无 `.hprof`、`stderr.log` 零字节、`logs/telemetry/` 空，现有工件里没有那次离开的理由；再往前一步要在已封的 bridge-1201 网络线程上多看一眼，那是主控的决定，不是本档的推断。

## 六之六、关界面那一段的八发（2026-09-30，冷卷 `minekin-local-demo2`，计划 `examples/skill-plan-craft-by-product-with-close.json`，逐字取自每发的 run 文档）

八发都在同一个 Kin 根 `kin-local-demo` 上，计划是第 19 条那份：`turn_to → break_seen_block → collect_dropped → craft_take_result(木板，只写产物) → close_screen → craft_take_result(第二件，只写产物)`。前四步的字节每次都一样地往前走，出事的位置每次都不同：

| 服务器 run | run_id（会话） | 客户端 pid | 走到哪一步 | 停下的判定 |
| --- | --- | --- | --- | --- |
| run-1 | `354415bb…`（`1a030934…`） | 8461 | 第 5 步关屏 CONFIRMED（22724→22735） | 第 6 步 `UNKNOWN / NO_CONFIRMING_OBSERVATION`，`clicks=recipe_fill`，`newest_checked_tick 22746` |
| run-2 | `a44fcbd7…`（`7be1c01e…`） | 249 | 走路中频道就没了 | `skill_stop: CONTROL_CHANNEL_LOST`，run 文档里没有 `skills` 行，`newest_admitted_tick 1043` |
| run-3 | `47f72e29…`（`6bceb9a5…`） | 248 | 第 3 步拾取 | `FAILED / NO_SEEN_DROP`（945 之后没有更新的帧），**唯一一发释放成功** |
| run-4 | `8beea122…`（`738c4e06…`） | 378 | 第 5 步关屏 CONFIRMED（1394→1404） | 第 6 步 `UNKNOWN / SCREEN_NOT_CONFIRMED`，`clicks ""`、`gui_open false` |
| run-5 | `e23da02e…`（`65e47607…`） | 358 | 第 4 步木板 | `UNKNOWN / NO_CONFIRMING_OBSERVATION`，`clicks=recipe_fill`，1477→1488 |
| run-6 | `2b88fc02…`（`c3915263…`） | 335 | 第 5 步关屏 CONFIRMED（1080→1091） | 第 6 步 `UNKNOWN / SCREEN_NOT_CONFIRMED`，`clicks ""` |
| run-7 | `4543d50a…`（`4921578f…`） | 341 | 第 4 步木板 | `UNKNOWN / NO_CONFIRMING_OBSERVATION`，`clicks=recipe_fill`，1107→1129 |
| run-8 | `9e4f674f…`（`00085e9d…`） | 438 | 第 4 步木板 CONFIRMED（1143→1187），第 5 步关屏 | `UNKNOWN / NO_CONFIRMING_OBSERVATION`，`screen_open "true"`、`pre_sync_id = newest_sync_id = "0"`、`newest_checked_tick = pre_tick = 1187` |

**关屏这一格收下了**：三发的 details 逐字同形——

```text
{"newest_checked_tick":"22735","newest_screen_id":"","newest_sync_id":"","pre_screen_id":"","pre_sync_id":"0","screen_open":"false"}   (run-1)
{"newest_checked_tick":"1404","newest_screen_id":"","newest_sync_id":"","pre_screen_id":"","pre_sync_id":"0","screen_open":"false"}     (run-4)
{"newest_checked_tick":"1091","newest_screen_id":"","newest_sync_id":"","pre_screen_id":"","pre_sync_id":"0","screen_open":"false"}     (run-6)
```

每一次都是**更晚的一帧**说界面不在了（`post_tick` 比 `pre_tick` 新，而 store 的计数在那之后还在涨），所以 CONFIRMED 不是桥的自报。run-8 那一发反过来把同一套判据的空档也记下来了：`SCREEN_CONTROL_CLOSE` 在客户端日志里**有**应用的那一行（`14:43:18 bridge applied screen 230ab6512ae94598a8fdc7eae6d7a249 (SCREEN_CONTROL_CLOSE)`），但那之后一帧都没有（`newest_checked_tick` 停在 `pre_tick` 的 1187）⇒ 判 `UNKNOWN`，不判成功，也不判失败。这正是"不凭桥自报成功"要的形状。

**七发到八发的时间轴对在一起**（受控服务器每发的 `joined the game` / `lost connection` 都在同一卷上）：`run-1…run-7` 分别是进入世界后 11、10、5、14、11、10、10 秒写 `Kin lost connection: Disconnected`，run-8 是同一形状（`14:43:07` 进入、`14:43:18` 离开，11 秒）。客户端日志的最后一行每次都停在这同一秒附近，且**没有**任何关闭序列：没有 `Stopping!`、没有 `Saving worlds`、没有 `bridge observed a disconnect…` / `bridge classified the disconnect as…`、`crash-reports/` 空、`stderr.log` 零字节。于是第 19 条那句"与第几步无关"有了更强的形状：**会话寿命本身只有十秒上下，哪一步都可能撞上去**。

第 18 条里"进程并没有走"这半句，在 run-8 上被一份直接读数更正了。探针在那台容器里盯着受控服务器的日志，`lost connection` 从 7 变 8 的那一瞬间打印整张进程表（逐字）：

```text
    PID    PPID STAT   RSS     ELAPSED COMMAND
      1       0 Ss    4692       01:11 bash /src/test-orchestrator/runner/domain.sh session start …
     11       1 S    24864       01:11 python /src/tools/run_controlled_server.py --directory /data/server-runs/run-8 …
     17      11 Sl  1110580       01:11 /opt/java/openjdk/bin/java -Xms512M -Xmx1024M -jar /server/server.jar nogui
    187       1 S    65092       01:00 Xvfb :77 -screen 0 1280x720x24
    190       1 S     1808       01:00 sh -c "$@"; … minekin-session-supervisor python -m minekin_core session start …
    193     190 Sl   71756       01:00 python -m minekin_core session start …
--- cgroup memory:  max / current 2469941248
--- memory.events:  low 0  high 0  max 0  oom 0  oom_kill 0  oom_group_kill 0     pids.max: max
```

这张表说的是三件事：**容器里没有客户端 JVM 的进程，也没有僵尸**（`ps` 会把已退未收的列成 `STAT Z`，这里一行都没有）；**不是 OOM 杀的**（`oom_kill 0`，容器根本没有内存上限 `memory.max = max`）；**显示器和 Core 都还在**（Xvfb `:77` 活着，pid 193 活着，服务器 JVM 活着并继续跑）。`dmesg` 在这台容器里读不到任何行。⇒ 第 18 条据以说"JVM 还活着"的那条 `terminated: [pid]` **不能当作进程还在的证据**：它是 `adapters/launcher/orphans.py` 的探针答案（`os.kill(pid, 0)` + 命令行摘要相符），而同一发在更近的时刻由整张进程表直接答"没有这个进程"。这两份答案现在彼此矛盾，矛盾本身按原样登记：run-8 自己的停止行仍然是 `{"terminated": [438], "left_alone": [], "release": {"asked": [438], "nothing_held": [], "released": [], "unconfirmed": [438]}}`，而 438 在 14:43:19 的进程表里不存在。要在容器里按 15 秒一次反复采样同一枚 `process.json` 与 `/proc/<pid>` 的答复，才能说清是探针读错、还是进程在停止那一刻又回来了；这份采样是第 20 条的内容，本档不在这格猜。

**这一档能声明的**：关屏这一步三次由更晚的一帧确认、一次由"没有更晚的帧"诚实判成 `UNKNOWN`；只写产物的木板在这八发里拿到四次 CONFIRMED（run-1 22691→22724、run-4 1360→1394、run-6 1047→1080、run-8 1143→1187，都是同步 revision 上的 §4 判据）；`stale_tick_dropped` 八发全为 0、`refused` 全为 0，所以历次安静都不是 store 丢帧。**不能声明的**：木镐未取得，第二件产物（工作台/木棍）一次 CONFIRMED 都没有，`goal_met` 八发全为 `false`；客户端进程为什么在进入世界约十秒后消失，以及 Core 为什么在自己的运行文档里对这次消失一无所知（run 文档里没有一行记录客户端进程的退出，技能步只能把整个超时等完）——后者是本档登记的下一个 Core 侧具名缺口，不需要动已封字节。

## 六之七、Core 自己回答"那台客户端还在不在"的那一发（2026-09-30，run `8203e46e8fa947ffb82281678a39e768`，服务器 run 目录 `run-10`，会话 `c17e0694c03b453197c25f18292d5d50`，客户端 pid 253）

六之六那八发之后又跑了三发。`run-9`（会话 `fee8b3c8082a4dd691cea0932a4c5e64`）没有留下 run 文档——`domain: the run document said` 后面是空的，收尾是 `the session did not stop; killing it, so this run proves nothing` + `session exited 143`——本档把它记成"不是成一次运行"，不作证据。`run-10` 是这一格要的那一发，计划与六之六同一份（`examples/skill-plan-craft-by-product-with-close.json`，`--skills` 那条路，`autonomous: null`）。

**五步的 run 文档行，逐字**（`action_id` 保留，因为第 5 行那个空 `action_id` 正是第 20 条登记的那一格）：

```text
{"skill":"turn_to","result":"CONFIRMED","reason":"","action_id":"eb83e82702ed4483a720249a9939bc4a","pre_tick":940,"post_tick":951,"details":{}}
{"skill":"break_seen_block","result":"CONFIRMED","reason":"","action_id":"2449020afa0d4275ac0e0a2b57099bd5","pre_tick":951,"post_tick":1017,"details":{}}
{"skill":"collect_dropped","result":"CONFIRMED","reason":"","action_id":"867c57aa1b304068aa6077471f00848e","pre_tick":1017,"post_tick":1050,"details":{"newest_checked_tick":"1050","steps":"1"}}
{"skill":"craft_take_result","result":"CONFIRMED","reason":"","action_id":"8c247ea3d9ee4190a23ca0daae1ea5b5","pre_tick":1050,"post_tick":1083,"details":{"clicks":"recipe_fill+result_quick_move","craft_all":"false","gui_open":"true","newest_checked_tick":"1083","newest_inventory_revision":"1083","pre_inventory_revision":"1050"}}
{"skill":"close_screen","result":"UNKNOWN","reason":"CLIENT_EXITED","action_id":"","pre_tick":null,"post_tick":null,"details":{"exit_code":"143"}}
```

`skill_stop: "close_screen"`。前四步全是 CONFIRMED 且判据都在**更晚的一帧**上（940→951→1017→1050→1083，`world_observations.newest_admitted_tick` 收在 1083，`refused: 0`、`stale_tick_dropped: 0`），也就是"取木→拾取→把成品从结果槽取进背包"这一段在真实读数上又一次成立；这一次新长的是第 5 行：**那一步是被 Core 对自己子进程的了解打断的，不是被 150 秒的等待耗尽的**。

**三份互不相干的字节把那一刻钉在同一秒**（都是本机这一卷里存着的东西，不是推断）：

```text
/data/kin/…/generation-1/logs/latest.log   [15:04:08] bridge applied screen 81132da822274377b09b9cdb23e32892 (SCREEN_CONTROL_CLOSE)   ← 整份日志的最后一行
/data/server-runs/run-10/logs/latest.log   [15:03:58] Kin joined the game   /   [15:04:08] Kin lost connection: Disconnected   /   [15:04:09] Stopping the server
marker process.json                        {"pid":253,"started_at":"2026-09-30T15:03:39.661462Z","argv_digest":"1add67ae…"}   +   Core 的 supervisor.poll → 143
```

客户端的 `stderr.log` 是 0 字节，`crash-reports/` 空，`logs/telemetry/` 空；那一发输入侧的账是配对的：`mine.attack` pressed 1 / released 1、`move.forward` pressed 1 / released 1。也就是说第 18、19 条那句"渲染线程还在写、报帧的路没活"对这一发不成立——这一发**渲染线程连关屏那一笔都应用完并答了**（`applyScreen` 先 `closeScreen()`、后 `publishResult(ACCEPTED)`、最后才打那行日志），然后同一秒里整个 JVM 就不在了。

**同一次收尾里两份 Core 读数互相矛盾**，逐字：

```text
domain: session stop said {"command": "session stop", "kin_id": "kin-local-demo", "left_alone": [438, 335], "release": {"asked": [253], "nothing_held": [], "released": [], "unconfirmed": [253]}, "schema_version": 1, "status": "stopped", "terminated": [253], "unresolved": []}
domain: session exited 14
```

`terminated: [253]` 按 `orphans.py` 的规矩只列探针说还活着、且命令行摘要与 marker 对得上的那个 pid；`14` 是 `ExitCode.IPC_PROTOCOL`（`bootstrap.py` 把 `SessionOutcome.BRIDGE_LOST` 映射到它）。`left_alone: [438, 335]` 是 `run-8`、`run-6` 留下的 marker 在这台新容器里被 reuse 的结果——摘要不配，所以没动手。这一档能声明的到为止：这一步**几秒内按名字停下**了、名字是 `CLIENT_EXITED`、退出码 `143`、整条会话按 `BRIDGE_LOST` 收；不能声明的是那台客户端为什么不在——`outcome` 说观测 reader 抛了 `IpcProtocolError`，而那一句消息没有进 run 文档，所以第 20 条把"把破坏契约的那条规矩名记进 run 文档"列为下一格（Core 侧，不碰 bridge-1201 的已封字节）。

## 六之八、那两个名字各自落进字节的那两发（2026-09-30，run `ec5330b5a7c74258a2bd20476e99ea0d`（server run 目录 `run-11`，会话 `4eecf4202da64cb1ae762e3a80c6b33c`，客户端 pid 263）与 run `dbc65e316e534364add732307926c020`（`run-12`，会话 `71010219aa67421fbaaf0de6e44ed7a4`，客户端 pid 243））

同一冷卷、同一份计划，两发只差中间那次提交（`246bd2d`）。命令逐字：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_VOLUME=minekin-local-demo2 \
MINEKIN_DEMO_SKILL_PLAN=/src/examples/skill-plan-craft-by-product-with-close.json \
  bash test-orchestrator/runner/demo.sh --skills --again
```

**两发的收尾那两格，逐字**（`run` 段里的字段，宿主日志原样）：

```text
run-11  started_at 15:32:17.878568Z   outcome BRIDGE_LOST   bridge_lost_reason "IPC channel closed before a complete frame header"   skill_stop craft_take_result   input_release_failed true
run-12  started_at 16:04:05.925487Z   outcome BRIDGE_LOST   bridge_lost_reason "IPC channel closed before a complete frame header"   skill_stop close_screen        input_release_failed true
```

那一句话是 `adapters/bridge/ipc.py` 里"在帧边界上读到套接字已经关闭"那一个抛出点自己的句子，而两发都是它 ⇒ 第 20 条那句"控制频道上先有一次契约破坏，然后那台客户端不在了"的**次序在这一发上不成立**：被点名的这次契约破坏就是那台客户端离开的那一刻本身。

**run-11 的五行**（旧字节：`CLIENT_EXITED` 那一条带的是空 id）：

```text
{"skill":"turn_to","result":"CONFIRMED","reason":"","action_id":"4afb25ac2122482dad9d9a597293ef2a","pre_tick":1042,"post_tick":1053,"details":{}}
{"skill":"break_seen_block","result":"CONFIRMED","reason":"","action_id":"3ae27d03ac814a0c9eae436677a34398","pre_tick":1053,"post_tick":1119,"details":{}}
{"skill":"collect_dropped","result":"CONFIRMED","reason":"","action_id":"70ac664063ec474993e2b6c5e49de906","pre_tick":1119,"post_tick":1152,"details":{"steps":"1","newest_checked_tick":"1152"}}
{"skill":"craft_take_result","result":"UNKNOWN","reason":"CLIENT_EXITED","action_id":"","pre_tick":null,"post_tick":null,"details":{"exit_code":"143"}}
```

**run-12 的五行**（同一发多走了一步，而 `CLIENT_EXITED` 那一条带着那笔在飞的 id）：

```text
{"skill":"turn_to","result":"CONFIRMED","reason":"","action_id":"515285afa23449088ab7bf511a88bed8","pre_tick":929,"post_tick":940,"details":{}}
{"skill":"break_seen_block","result":"CONFIRMED","reason":"","action_id":"b8eb093121264b8ca61323a7bd4836de","pre_tick":940,"post_tick":1006,"details":{}}
{"skill":"collect_dropped","result":"CONFIRMED","reason":"","action_id":"fec775e1d0f14fd5a80a36ea61ec0e90","pre_tick":1006,"post_tick":1050,"details":{"steps":"2","newest_checked_tick":"1050"}}
{"skill":"craft_take_result","result":"CONFIRMED","reason":"","action_id":"63aab7c54b5b46a19f018122a7ff3567","pre_tick":1050,"post_tick":1083,"details":{"clicks":"recipe_fill+result_quick_move","craft_all":"false","gui_open":"true","pre_inventory_revision":"1050","newest_inventory_revision":"1083","newest_checked_tick":"1083"}}
{"skill":"close_screen","result":"UNKNOWN","reason":"CLIENT_EXITED","action_id":"bcb5aafb3f9241c99d1a1d354f4de909","pre_tick":null,"post_tick":null,"details":{"exit_code":"143"}}
```

第 4 步按 §4 的判据在**更晚的一帧**上确认（背包 revision 1050→1083，`world_observations` 是 `admitted 17 / refused 0 / stale_tick_dropped 0 / newest_admitted_tick 1083`），也就是"取木→拾取→按产物合成→成品进背包"这一段在这一发又量到了一次；`collect_dropped` 这次追了两步（`steps: "2"`）。

**那个 id 换来的新事实**：把 `bcb5aafb3f9241c99d1a1d354f4de909` 拿去问客户端自己的日志（卷上只读挂载 `grep -c`），答案是 **0 次**，而那份日志的最后五行是——

```text
[16:04:34] bridge applied screen 63aab7c54b5b46a19f018122a7ff3567 (SCREEN_CONTROL_OPEN_INVENTORY)
[16:04:34] bridge clicked recipe minecraft:oak_planks (craftAll=false)
[16:04:34] bridge clicked recipe minecraft:oak_planks in 63aab7c54b5b46a19f018122a7ff3567
[16:04:34] bridge clicked slot 0 (button 1, SLOT_CLICK_MODE_QUICK_MOVE)
[16:04:34] bridge clicked slot 0 in 63aab7c54b5b46a19f018122a7ff3567
[16:04:34] Loaded 16 advancements        ← 整份日志的最后一行
```

所以那一笔关屏**从 Core 发出去了、客户端没有应用它**，而这与 Core 在同一时刻从 `supervisor.poll` 读到的 143 是同一件事的两半。id 还没带出来的时候（run-11 那一行）这一个问题问不出来——这就是这一格的全部用途。输入侧的账是配对的：`move.forward` pressed 2 / released 2、`mine.attack` pressed 1 / released 1，最后一条 applied 写的是 `holding []`。

**同一次收尾里那两份互相矛盾的 Core 读数，第四次复现**，逐字：

```text
domain: session stop said {"command": "session stop", "kin_id": "kin-local-demo", "left_alone": [438, 263, 248, 249, 253], "release": {"asked": [243], "nothing_held": [], "released": [], "unconfirmed": [243]}, "schema_version": 1, "status": "stopped", "terminated": [243], "unresolved": []}
domain: session exited 14
```

`terminated: [243]` 与步内的 143 不能同时是事实，本档按第 20 条同一格原样登记（止路只比命令行摘要、marker 的 `started_at` 从不比对）。`left_alone` 这次带着前几发留在同一卷上的 marker（`438/263/248/249/253`，其中 `263` 是上一发 `run-11` 自己的客户端 pid）：它们在这台新容器里命令行摘要不配 ⇒ 一个都没动手，这是设计在生效，同时说明**marker 会一发一发地留在卷上**，每次停止都把它们再探一遍。**不声明**：木镐仍未取得；`close_screen` 还不在 `SKILL_OFFER` 里；那个 JVM 为什么收到 SIGTERM 仍未答出，而答它需要 bridge-1201 网络线程侧的一次观测——那是已封字节，归主控。

## 六之九、那一串顺序是配方表算出来的：第 22 条那一发（2026-09-30，run `78a12962a7b142aabe68718cf99474ef`，server run 目录 `run-13`，会话 `0590451866b44888abca64ac69a03fb8`，客户端 pid 240）

自主那一档现在不再由任何人写步骤——走的是 mind 从读数里选出来的那一条，所以它是这一格的活体入口。命令逐字（宿主上的 `.tmp/run-live-v15.sh`，与这里等价）：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_VOLUME=minekin-local-demo2 \
MINEKIN_DEMO_AUTONOMOUS_STEPS=16 \
  bash test-orchestrator/runner/demo.sh --autonomous --again
```

harness 第一行就说明了这一发落在哪种世界上，逐字：`demo: the Kin root kin-local-demo already has a store on minekin-local-demo2 -- running on that filled store` ⇒ 第 22 条那句"背包进这一格时并不空"由这一行说话，不是推断。

**那四步，逐字**（run 文档 `autonomous.steps`，字段顺序照 Core 的写法）：

```text
step1 break_seen_block  CONFIRMED  ""            87ea586f4d2a43228af09aae6fc28c78  tick 911 -> 988
step2 collect_dropped   CONFIRMED  ""            d44512d820a7490ca50317581035790a  tick 988 -> 1010
step3 craft planks      CONFIRMED  ""            13f00a1e05cb4557a1d7c40086be41a9  tick 1010 -> 1044
step4 craft stick       UNKNOWN    CLIENT_EXITED 0843e155a7624d3ea97cc1250420d7b5  结果帧 tick 1055
```

两笔合成的 `reason` 字段逐字是 `"craft minecraft:oak_planks for hold_a_wooden_pickaxe"` 与 `"craft minecraft:stick for hold_a_wooden_pickaxe"`——product id 是 `build_plan` 从配方表推出来的那一个，不是谁在这一次的计划文件里写下的字符串（`--autonomous` 这一档根本没有计划文件，`skill_plan: []`、`skills: []`、`skill_stop: ""` 三格都是空的，第 22 条那句"参数由读数算出"就是在这一格上成立）。第 3 步之后需求从木板换到木棍 ⇒ netting 在真背包上过了一次；**5 块木板这个数量本身在这一发没被量到**（空背包要两批木板那一条只有单测）。

**收尾那两格，逐字**：

```text
started_at 2026-09-30T16:33:16.675048Z   outcome BRIDGE_LOST   bridge_lost_reason "IPC channel closed before a complete frame header"
stop_reason CLIENT_EXITED   stop_detail "143"   failure_attribution INSUFFICIENT_INFORMATION   goal_met false
world_observations {"admitted": 16, "refused": 0, "refusal_reasons": {}, "stale_tick_dropped": 0, "newest_admitted_tick": 1055}
cognition_refusals {"MANAGEMENT_ONLY_DTO": 2}   entities_admitted 7   actions_applied 4   actions_refused 6
```

`decision_source: local_reflection`、`model_enabled: false`、`model_refusal: MODEL_NOT_CONFIGURED`、`model_calls: 0`、`model_spent_micro: 0` ⇒ 这一发没联系任何端点，走的正是无凭据那一条路。改线额度这一格要说准：`UNKNOWN` 无论带哪个 reason 都归 `INSUFFICIENT_INFORMATION`（`player_mind.attribute_failure` 的第一条规矩），所以第 4 步那一次离开**确实**在 `(craft_take_result, INSUFFICIENT_INFORMATION)` 上记了一次尝试；`retry_budget: 2` 是"同一签名超过两次才排除"，`excluded_skills: []` 说的是一次还没到那个数，而循环在下一步之前就按 `CLIENT_EXITED` 停住了（`autonomous_play` 的那一段注释写得很清楚：向一台已经不在了的 JVM 再要三次读数，在文档上会长成一个"还在试"的心）。

**那个 id 这次问得出相反的答案**：拿 `0843e155a7624d3ea97cc1250420d7b5` 去问客户端自己的日志（同一冷卷、只读挂载 `grep -c`），命中 **2 次**，而整份日志的最后四行是——

```text
[16:33:45] bridge clicked recipe minecraft:stick in 0843e155a7624d3ea97cc1250420d7b5
[16:33:45] bridge clicked slot 0 (button 1, SLOT_CLICK_MODE_QUICK_MOVE)
[16:33:45] bridge clicked slot 0 in 0843e155a7624d3ea97cc1250420d7b5
[16:33:45] Loaded 23 advancements        ← 整份日志的最后一行
```

与 run-12 那 0 次并排放，第 21 条那句"id 还没带出来时这一个问题问不出来"现在有了两种答案的形状：**这一发是发了且被应用了**（配方点击 + 取结果槽的 quick_move 都在），只是那台 JVM 在同一秒之后不在了；run-12 那一发是**发了而客户端没应用**。`UNKNOWN` 对这两种形状仍然都写 `UNKNOWN`，这是规则在生效而不是缺陷：等待的那一件事实是"取结果之后背包变了"，而答案由离开那一边先给出。顺带登记一格可答而未答的问题——那一步的 `result_observation_ref` 写的是 `tick=1055`（`autonomous_play` 在落这一步时读 `observations.latest`，store 也确认收到了 1055 那一帧），也就是说 Core 手上其实有一帧比发令那帧更晚的读数，可 `CLIENT_EXITED` 那一行的 details 只带 `exit_code`，**没有把那一帧上的背包内容读进这一格**。要么把它读进来（对 `UNKNOWN` 仍然不改判，只是多一句"最后一帧上有没有那件产物"），要么按原样留着——那是下一格的决定，不是这一发要补的字。输入侧的账配对：`move.forward` pressed 1 / released 1、`mine.attack` pressed 1 / released 1，最后一条 applied 是 `holding []`（在 `d44512d8…` 那一步之内）。**同一处矛盾第五次复现**，逐字：

```text
domain: session stop said {"command": "session stop", "kin_id": "kin-local-demo", "left_alone": [438, 341, 243, 249, 253], "release": {"asked": [240], "nothing_held": [], "released": [], "unconfirmed": [240]}, "schema_version": 1, "status": "stopped", "terminated": [240], "unresolved": []}
domain: session exited 14
```

`terminated: [240]` 与步内的 143 不能同时是事实，本档按第 20 条那一格原样登记（止路只比命令行摘要、marker 的 `started_at` 从不比对）；`left_alone` 里的 `341` 是上一发 `run-12` 之外另一发的 marker，marker 依旧一发一发地累积、每次停止都再探一遍。**不声明**：木镐仍未取得（`goal_met: false`），"5 块木板"这一需求未在活体上读到，第 13 条那一格（3×3 摆格）没动，`close_screen` 仍不在 `player_mind.SKILL_OFFER` 里，B 分支（为什么那个 JVM 收到 SIGTERM）仍归主控。

## 六之十、第七个名字落进收尾行的那一发（2026-09-30，run `ced217a0d068418385a439084e3a47ca`，server run 目录 `run-14`，会话 `7f3d76b80df745ce8a8df760c0ebb4af`，客户端 pid 237）

这一发读的是第 23 条那一格：改线的规矩（更线 / 死路两种）加进了 `player_mind`，收尾行跟着多了第七个具名成员 `last_precondition`，判据只有两格——**空即省略**，以及"取木→拾取→合成→成品进背包"在新字节上不退化。命令逐字（`.tmp/run-live-v16.sh`）：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_VOLUME=minekin-local-demo2 \
MINEKIN_DEMO_AUTONOMOUS_STEPS=16 \
  bash test-orchestrator/runner/demo.sh --autonomous --again
```

harness 第一行逐字仍是那一句 filled store：`demo: the Kin root kin-local-demo already has a store on minekin-local-demo2 -- running on that filled store`。

**投影是怎么读到的（方法要记，因为它决定了这些字节可复现）**：`-v …:/data:ro` 那份只读挂载下 SQLite 打不开这个库（`sqlite3.OperationalError: unable to open database file`——WAL 库要建 `-shm`），所以这一次是在一个 `--rm` 容器里把 `kin/` 整棵树 `cp` 到容器可写临时目录，再让 `build_snapshot` / `build_timeline` 指向那份副本。卷上一个字节都没写。脚本 `.tmp/read_projection_v16.py`，窗口 `LEDGER_WINDOW = 400`，`schemaVersion` 读回 `kin-dashboard-readmodel/1.0.0`。

**那五步，逐字**（run 文档 `autonomous.steps`）：

```text
step1 break_seen_block  CONFIRMED  ""            1879f1a70004429f906651253bdb6728  tick 791 -> 864
step2 collect_dropped   CONFIRMED  ""            f92746e4a5a94bac969b4a9ffe82c729  tick 864 -> 886
step3 craft oak_planks  CONFIRMED  ""            bfe581346e564dad900e20f52f2f7a74  tick 886 -> 919
step4 craft stick       CONFIRMED  ""            cdce69708b97494ebf6bb2d561d2709e  tick 919 -> 941
step5 turn_to           UNKNOWN    CLIENT_EXITED dd69e95b1c874c1e90fd6aa59f3dd6f3  结果帧 tick 941
```

**第 4 步不再是他杀**：六之九那一发（run-13）停在同一笔 `craft minecraft:stick` 上、读成 `UNKNOWN / CLIENT_EXITED`，这一发它在 919→941 上 `CONFIRMED`。所以"合成这一步在活字节上恒败"这个假设到这里被排除了——那一步能不能过，取决于那台 JVM 有没有活到下一帧，而不取决于 `craft_take_result` 自己。链本身（取木→拾取→木板→木棍）四格连着 CONFIRMED，`confirmed: 4 / steps: 5`。

**收尾那一行，两侧同源，逐字**：

```text
# run 文档
stop_reason CLIENT_EXITED   stop_detail "143"   outcome BRIDGE_LOST
bridge_lost_reason "IPC channel closed before a complete frame header"
failure_attribution INSUFFICIENT_INFORMATION   goal_met false   excluded_skills []   retry_budget 2
last_precondition ""   decision_source local_reflection   model_enabled false   model_calls 0   model_spent_micro 0
input_release_failed true   entities_admitted 8   actions_applied 6   actions_refused 8
world_observations {"admitted": 16, "refused": 0, "stale_tick_dropped": 0, "newest_admitted_tick": 941}

# 台账 raw payload（位置 396；上一条位置 365 是 run-13 那一发，没有第七名）
{"confirmed": 4, "error": "143", "excluded_skills": [], "goal": "hold_a_wooden_pickaxe",
 "last_precondition": "", "steps": 5, "stop_reason": "CLIENT_EXITED"}

# 面板字节（时间线 sequence 27，kind=decision / outcome=applied）
goal=hold_a_wooden_pickaxe, stop_reason=CLIENT_EXITED, error=143, steps=5, confirmed=4
```

**这一发读到的就是那一格判据**：七个成员在字节里全在，两个按构造为空（`excluded_skills: []`、`last_precondition: ""`），面板上两格都**没有**渲染成 `excluded_skills=[]` 或 `last_precondition=`——投影里的整份快照加时间线，`action_id`、`lease_id` 各出现 **0 次**。§11 由此从"待补"转为已读。

**两处按实登记、不改写**：

其一，`error` 那一格走的是代码里 `halted.stop_detail` 的原样投影，所以它跟着收尾词换形状：`CONTROL_CHANNEL_LOST` 上是异常类名（六之三读到的 `ConnectionResetError`），这一发 `CLIENT_EXITED` 上是那台 JVM 的终止信号 `143`。§10 那句"其余收尾为空串"因此要说准：空的是**没有 detail 的收尾**，`CLIENT_EXITED` 一直带着退出码。契约 §11 已按这句更正，代码不动（改它等于为了文档好看去改冻结口径）。

其二，第 5 步那笔 `turn_to` 客户端**答了话**，而 Core 记的是"它不在了"。拿 `dd69e95b1c874c1e90fd6aa59f3dd6f3` 去问客户端自己的日志（同一卷、只读挂载 `grep -c`）：命中 **1 次**，而它是整份日志的**最后一行**——

```text
[17:19:41] bridge applied screen bfe581346e564dad900e20f52f2f7a74 (SCREEN_CONTROL_OPEN_INVENTORY)
[17:19:43] bridge clicked slot 0 in cdce69708b97494ebf6bb2d561d2709e   ← 第 4 步取木棍，命中 2 次
[17:19:43] Loaded 23 advancements
[17:19:44] bridge refused aim dd69e95b1c874c1e90fd6aa59f3dd6f3: GUI_CONFLICT   ← 整份日志最后一行
```

于是第 21 条那两种形状之外多了**第三种**：发了、客户端收到了、并且**按名字拒了**（`GUI_CONFLICT`，因为第 3 步开的那个 `screen.inventory` 到最后一行都没关）；而 Core 那一步的 `reason` 是 `CLIENT_EXITED`。同一秒内两侧各留一句、粒度到秒，本档不排先后——这是第 20 条那处矛盾的第七次复现，也是它第一次由客户端留下一句具名回答。顺带把"木镐为什么停在第 4 步之后"往前挪了一格：链不是断在合成上，是断在**合成之后那个界面还开着、下一笔非 GUI 的动作被具名拒止**，而关界面那一步至今不在 `player_mind.SKILL_OFFER` 里（技能本身在第 7 条那发已活体站住）。这是给主控的那格范围决定的新读数，不是本卡自己扩范围的理由。

**输入侧的账**：`move.forward` pressed 2 / released 2、`mine.attack` pressed 1 / released 1，最后一条 applied 写 `holding []` ⇒ 没有键悬在世界上；`session stop` 那半逐字：

```text
domain: session stop said {"command": "session stop", "kin_id": "kin-local-demo", "left_alone": [438, 240, 248, 243, 249, 253], "release": {"asked": [237], "nothing_held": [], "released": [], "unconfirmed": [237]}, "schema_version": 1, "status": "stopped", "terminated": [237], "unresolved": []}
domain: session exited 14
```

`input_release_failed: true` 是"确认回不来"那一形状（客户端先没了，Core 的 `session stop` 对着一具空频道发释放），不是"键没松"——这一格与第 6 条那句"闭环"的边界要一起读：闭环只在心自己按名字停下的那种收尾（`NO_FEASIBLE_SKILL`）上被量到；`left_alone` 那六个是历发留在同一卷上的 marker，逐个在新容器里比命令行摘要、不配 ⇒ 不动手。**不声明**：更线那条路径（`CRAFT_MATERIALS_MISSING` 从世界上回来、心因此改问 `collect_dropped`）至今没有在活体上读到过，它由三条单测钉住；木镐仍未取得；3×3 摆格、B 分支、`close_screen` 进 `SKILL_OFFER` 与 marker 累积都仍归主控。
## 六之十一、第一个从 socket 那头报来的产物（2026-10-01，run `31c3a430e5ad46ee8ce4689e72c3b2fe`（server run 目录 `run-16`，会话 `020c19b4ff1240bbbefb13a514383302`，客户端 pid 255）与 run `785936d2ffca4461ae11ea444c5d6643`（`run-17`，会话 `a0d1b7908a16428ba0f275b5fcb076d7`，客户端 pid 238））

这一发读的是第 24 条那一格：模型能不能提出 `skill + arguments`，而本地那句校验、那条知识来源、那个前提判断和那次按读数的确认，是不是仍然只由 Core 说了算。命令逐字（`.tmp/run-live-v17.sh`，两端点都是 harness 在本次会话自己的容器里起的假端点，不联系任何真实供应商，`MINEKIN_FAKE_MODEL_KEY=local-not-a-secret` 是一枚占位串，不读 `env.txt`）：

```bash
GOAL_COUNT=16 LOGFILE=.tmp/demo-live-v18.log bash .tmp/run-live-v17.sh   ← run-16，写错地址的那一发
GOAL_COUNT=16 LOGFILE=.tmp/demo-live-v19.log bash .tmp/run-live-v17.sh   ← run-17，读数对了的那一发
```

harness 逐字三行（两发一样，只有 server run 目录与 run id 换）：

```text
demo: the Kin root kin-local-demo already has a store on minekin-local-demo2 -- running on that filled store
demo: this demo hands the mind a standing goal: 16 of minecraft:stick, from minecraft:oak_log
domain: the fake model endpoint is serving on 127.0.0.1:8818 for this container
```

**先记错的那一发（run-16）里，里程碑那一格已经是对的，决策那一格不是**：`milestone {"product_id": "minecraft:stick", "quantity": 16, "source_item_id": "minecraft:oak_log"}`、`direction: hold_stick`，五步全 `source: local_reflection`、全带 `model_refusal: PROVIDER_STATUS`、`model_calls: 5`、`model_spent_micro: 0`——成因是本机脚本把 base URL 写成 `http://127.0.0.1:8818/v1`，provider 自己再拼 `/chat/completions`，而 harness 端点只对那一条路径答话（模块说明已按这一句写死）。这一发因此是"拒止名老实记下了配置错配"的现成对照，不是接线成功的证据。它的五步仍值得逐字留着，因为那是本地反思在非木镐里程碑上的形状：

```text
step1 break_seen_block  {expected_drop_item: minecraft:oak_log}  CONFIRMED  tick 848 -> 914   reason "break the block in view for minecraft:oak_log"
step2 break_seen_block  同上                                      CONFIRMED  tick 914 -> 924
step3 collect_dropped   {item_id: minecraft:oak_log}             CONFIRMED  tick 924 -> 946   reason "collect the minecraft:oak_log in view"
step4 craft_take_result {target_item: minecraft:stick, quantity: 16} CONFIRMED  tick 946 -> 991  reason "craft minecraft:oak_planks toward minecraft:stick"
step5 craft_take_result 同上                                      UNKNOWN / CLIENT_EXITED  结果帧 tick 991
```

第 4 步那句 reason 是"问的是 stick、跑的是木板"——`target_item` 是询问词汇，真跑哪张配方由 `domain/recipe_catalog.py` 在那一刻的背包上算出来，两件事在字节里就分开着。

**读数对了的那一发（run-17）**：四步全 `decision_source: model`、`model_refusal: ""`，`model_calls: 4`、`model_spent_micro: 12`、`model_cap_refusals: 0`、`model_enabled: true`。`steps[i].intent` 逐字：

```text
step1 break_seen_block   {expected_drop_item: minecraft:oak_log}           CONFIRMED  tick 812 -> 888   ac5a81441f6143f388217693b1d42a2e
step2 collect_dropped    {item_id: minecraft:oak_log}                      CONFIRMED  tick 888 -> 910   de402700b9514f64a6e6538ae705499f
step3 craft_take_result  {target_item: minecraft:oak_planks, quantity: 1}  CONFIRMED  tick 910 -> 943   b2325279ca3a4ddd8b7c5b46b7149e6b
step4 craft_take_result  {target_item: minecraft:stick,  quantity: 1}      UNKNOWN / CLIENT_EXITED  结果帧 tick 954  ed3ef8888d1d469685f49646cdd75850
```

每步的 `reason` 都是同一句 `the fake endpoint names the first offer it can fill in`，每步的 `model_refusal` 都是空串。**这两笔产物是答复方自己说的**：那个脚本对 `target_item` 只填 `observation.craft_options[0]`、对 `quantity` 只填常量 `1`，所以第 3、4 步读出两个不同的产物名 ⇒ 摘要真到了 socket 那头，而答案跟着读数换；`confirmed: 3 / steps: 4`。

**一处新形状按实登记**：端点说 `quantity: 1`，本地反思那一发说的是 `16`。这不是谁更对——`quantity` 是"这一笔要合成几个"的询问词汇，里程碑的计数住在 `Milestone.quantity`，`goal_met` 由 `held(reading)` 对着世界读数判，不会因为答复写了 1 就被蒙过去。这一发因此读到的正是接口要的分工：答复给参数，本地给校验与判定。

**收尾那一组，逐字**：

```text
stop_reason CLIENT_EXITED   stop_detail "143"   outcome BRIDGE_LOST
bridge_lost_reason "IPC channel closed before a complete frame header"
failure_attribution INSUFFICIENT_INFORMATION   goal_met false   excluded_skills []   last_precondition ""   retry_budget 2
decision_source model   model_enabled true   model_calls 4   model_spent_micro 12   model_refusal ""
input_release_failed true   entities_admitted 5   actions_applied 6   actions_refused 7
world_observations {"admitted": 16, "refused": 0, "stale_tick_dropped": 0, "newest_admitted_tick": 954}
```

**第 4 步那一笔在客户端自己的日志里出现 2 次**（同一卷、只读挂载 `grep -n`，一个字节都没写），而它是整份日志的结尾：

```text
[19:18:02] bridge clicked recipe minecraft:oak_planks in b2325279ca3a4ddd8b7c5b46b7149e6b   ← 第 3 步，该 id 共命中 3 次
[19:18:02] bridge clicked slot 0 in b2325279ca3a4ddd8b7c5b46b7149e6b
[19:18:03] bridge clicked recipe minecraft:stick (craftAll=false)
[19:18:03] bridge clicked recipe minecraft:stick in ed3ef8888d1d469685f49646cdd75850
[19:18:03] bridge clicked slot 0 (button 1, SLOT_CLICK_MODE_QUICK_MOVE)
[19:18:03] bridge clicked slot 0 in ed3ef8888d1d469685f49646cdd75850
[19:18:03] Loaded 23 advancements                                              ← 整份日志最后一行
```

于是第 20/21 条那面墙第八次复现，形状和六之十那发一样：发了、客户端按名字应用了（连点法都写了 `craftAll=false`）、Core 却在下一帧之前失去了频道，于是那一步只能记 `UNKNOWN / CLIENT_EXITED`、归因 `INSUFFICIENT_INFORMATION`。**这一格不判成合成失败**，也不判成成功——它判的是"确认那一帧没回来"，与 `decision_source` 无关：把两发并排看，`local_reflection` 那一发和 `model` 那一发停在同一面墙上、同一格 `stop_detail: "143"`。

**面板那一侧，同一发的字节（方法照六之十：把 `kin/` 整棵树 `cp` 进一次性容器的可写临时目录，卷只读挂载，一个字节都没写；脚本 `.tmp/read_projection_v17.py`）**——台账里两发的收尾行并排：

```text
位置 458 {"confirmed": 4, "error": "143", "excluded_skills": [], "goal": "hold_stick", "last_precondition": "", "steps": 5, "stop_reason": "CLIENT_EXITED"}   ← run-16，本地反思那一发
位置 488 {"confirmed": 3, "error": "143", "excluded_skills": [], "goal": "hold_stick", "last_precondition": "", "steps": 4, "stop_reason": "CLIENT_EXITED"}   ← run-17，模型作答那一发
```

时间线逐字（run-17 的 22–26，`kind` 分别记 intent / decision）：

```text
22 intent SkillStepRecorded | step_index=1, skill=break_seen_block,  result=CONFIRMED, decision_source=model, goal=hold_stick | applied
23 intent SkillStepRecorded | step_index=2, skill=collect_dropped,   result=CONFIRMED, decision_source=model, goal=hold_stick | applied
24 intent SkillStepRecorded | step_index=3, skill=craft_take_result, result=CONFIRMED, decision_source=model, goal=hold_stick | applied
25 intent SkillStepRecorded | step_index=4, skill=craft_take_result, result=UNKNOWN, reason=CLIENT_EXITED, attribution=INSUFFICIENT_INFORMATION, decision_source=model, goal=hold_stick | unknown
26 decision AutonomousRunHalted | goal=hold_stick, stop_reason=CLIENT_EXITED, error=143, steps=4, confirmed=3 | applied
```

**这是面板第一次说"模型选的"，也是它第一次说出一个非木镐的里程碑名**：`goal=hold_stick` 在两发上都渲染出来（`goal` 成员从 `MINEKIN_GOAL_*` 那条链上投影，不是 Core 里写死的句子），而 `model_refusal` 在这一发整格省略、在 run-16 那一发的每步都渲染成 `model_refusal=PROVIDER_STATUS`——§10 的省略规矩在新字段上按字节复现。投影里 `action_id`、`lease_id`、`sk-`、`Authorization`、`MINEKIN_MODEL_API_KEY` 各出现 **0 次**。

**第 24 条末那句缺口到这里有字节了**：`SkillStepRecorded` 那一行的成员就是 `step_index / skill / result / reason / attribution / decision_source / model_refusal / goal` 这八个，**没有 `arguments`，也没有 `quantity`**——面板因此说不出"模型当时要的是哪个产物、要几个"，只能说出它选了哪个技能。补那一名是证据格式决定，归主控，本卡不加。

**输入侧**：`session stop said {"asked": [238], "released": [], "unconfirmed": [238], "terminated": [238]}`、`left_alone` 八个历发 marker（本容器里逐个比命令行摘要、不配 ⇒ 不动手）、`session exited 14` ⇒ `input_release_failed: true` 仍是"确认回不来"那一形状，边界照第 6 条与第 23 条那句话读。**不声明**：`goal_met: false`（16 枚木棍这一发没数够，第 4 步那笔在飞）；更线那条路径（`CRAFT_MATERIALS_MISSING` 从世界上回来）至今没在活体上读到过，这一发的 `last_precondition` 也是空串；**不再因"木镐尚未取得"追加专用业务步骤**（主控方向，第 24 条）。3×3 摆格、B 分支（重封 bridge-1201）、`close_screen` 进 `SKILL_OFFER`、`started_at` 进 pid 证明、卷上 marker 累积、台账行要不要多带 `arguments` 这一名，仍全部归主控。

## 六之十二、第一次联系真实供应商的游戏内自主运行（2026-10-01，run `151e7dc1a64e4d94a66061904f7ce937`，server run 目录 `run-19`，会话 `2260acaf5d8a4275ac9825b54a4592d8`，客户端 pid 257）

这一发与六之十一只隔一层，而那一层正是第 3 条要的"分别报告"：**六之十一的端点是 harness 在本会话容器里起的假端点（`127.0.0.1:8818`，`不联系任何真实供应商`）；这一发联系的是 §四 那条真实 OpenAI-compatible 端点**。日志里 `fake`、`8818`、`local-not-a-secret` 各出现 **0 次**——这不是把假端点换个说法，是同一份 `demo.sh --autonomous` 把 `MINEKIN_MODEL_*` 指向了真实地址后重跑。

先照第 3 条的顺序取"一次真实结构化决策"那一格：跑真跑之前，`tools/probe_real_model_decision.py` 在同一台机器上发了一笔、只发一笔（有限，不会循环烧额度），逐字回声（只有安全的半份配置，密钥值与指它的变量名都不进终端）：

```text
probe-real: endpoint_host=api.commandcode.ai model=deepseek/deepseek-v4.1-flash key_var=MINEKIN_COMMANDCODE_API_KEY provider=openai_compatible
```

命令逐字（`.tmp/run-real-model-autonomous.sh`：先 `source` 一个 gitignore 的本地文件取回 §四 那六个名字，断言必需名非空而**不打印任何值**，再把密钥变量按名交给 runner）。这里只列导出的名字与演示旋钮，密钥值不落纸：

```bash
export MINEKIN_MODEL_PROVIDER=openai_compatible
export MINEKIN_MODEL_BASE_URL=…            # §四 的 OpenAI-compatible 根地址
export MINEKIN_MODEL=deepseek/deepseek-v4.1-flash
export MINEKIN_MODEL_API_KEY_ENV=MINEKIN_COMMANDCODE_API_KEY   # 存的是变量名，不是密钥
export MINEKIN_MODEL_TIMEOUT_MS=8000
export MINEKIN_MODEL_RUN_COST_CAP=200000
export MINEKIN_RUNNER_FORWARD_ENV=MINEKIN_COMMANDCODE_API_KEY  # 按名把密钥递进容器
export MINEKIN_DEMO_VOLUME=minekin-local-demo2
export MINEKIN_DEMO_AUTONOMOUS_STEPS=6
export MINEKIN_DEMO_GOAL_PRODUCT=minecraft:stick        # 非木镐的目标，第 5 条要的通用性
export MINEKIN_DEMO_GOAL_QUANTITY=1
export MINEKIN_DEMO_GOAL_SOURCE_ITEM=minecraft:oak_log
bash test-orchestrator/runner/demo.sh --autonomous
```

harness 逐字两行（真实端点这一发不带"fake model endpoint is serving"那句——那是六之十一假端点才打印的行）：

```text
demo: this demo hands the mind a standing goal: 1 of minecraft:stick, from minecraft:oak_log
demo: probing controlled-offline-server-1.20.1.json, preparing the bundle the registry names for it, joining, then letting the PlayerMind choose up to 6 skills from what the Kin sees (the world stacks an oak trunk in the Kin's look to break)
```

**run 文档逐字（`run.autonomous` 段）**：`decision_source: model`、`model_enabled: true`、`model_calls: 2`、`model_spent_micro: 8`、`model_cap_refusals: 0`、`model_refusal: ""`——两步都由真实答复方给出，没有一步退回本地反思。`direction: hold_stick`，`milestone {"product_id": "minecraft:stick", "quantity": 1, "source_item_id": "minecraft:oak_log"}`（里程碑仍由上面那三个 `MINEKIN_DEMO_GOAL_*` 递进去，见第 4 条其二：模型选技能，不选里程碑）。`intent_generation: 2`、`excluded_skills: []`、`retry_budget: 2`、`goal_met: false`。

`steps[i].intent` 逐字：

```text
step1 break_seen_block {expected_drop_item: minecraft:oak_log}  CONFIRMED           tick 1058 -> 1226   debdbd… src model   reason "Chop the aimed oak log to start gathering wood for crafting sticks."
step2 collect_dropped  {item_id: minecraft:oak_log}             UNKNOWN / CLIENT_EXITED  tick 1226           src model   reason "A dropped oak log is present and collecting it advances the wood-to-stick goal."
```

这一步是本轮第 3、5 条要的"游戏内 观察→真实模型选参数化行为→本地校验执行→按读数确认"那一环第一次在真实端点上取到字节：第 1 步 `break_seen_block` 被下一帧读数（`result_observation_ref: tick=1226`）核对成 CONFIRMED，且 `reason` 是答复方自己按"为做木棍而采木"这句里程碑写的、不是本地反思模板里那句 `break the block in view for …`（对比六之十一 run-16 那五步的 `local_reflection` 措辞）。

**收尾那一组，逐字**：

```text
stop_reason CLIENT_EXITED   stop_detail "143"   outcome BRIDGE_LOST
bridge_lost_reason "IPC channel closed before a complete frame header"
failure_attribution INSUFFICIENT_INFORMATION   goal_met false   excluded_skills []   last_result UNKNOWN   last_result_reason CLIENT_EXITED   retry_budget 2
decision_source model   model_enabled true   model_calls 2   model_spent_micro 8   model_refusal ""
input_release_failed true   connection_state PLAYABLE   session_state STOPPED
session stop said {"asked": [257], "released": [], "unconfirmed": [257], "terminated": [257]}
```

**这一发把第 20/21 条那面墙第一次量到了真实端点这一侧**：`local_reflection`（六之一…之十）与假端点 `model`（六之十一）之后，真端点 `model` 停在同一格 `stop_detail: "143"`、同一句 `bridge_lost_reason`、同一个 `input_release_failed: true`。也就是说墙与"答的是哪个供应商"无关。**这一句原先把根因写进"已封的 bridge-1201 网络线程（B 分支，重封归主控）"，那个归因按后续读数作废**：143 是 Core/harness 自己发出的 SIGTERM，不是游戏崩溃，也不是已封字节。两处具名机制，都在本轮范围内修掉——(一) `application/autonomous_play.py` 里那笔阻塞的模型 round-trip 同步跑在事件循环上，一次 `urllib` 最长 `timeout_ms`（8s）会把循环冻住，IPC 读帧与 stop 请求派发都进不来，协同松键因此饿死成强制 `SIGTERM`（提交 `90e2c30`，把该调用挪到 `asyncio.to_thread`）；(二) harness 在 playable 后几秒就 `session stop`，一个还在逐步选动作的心智会在某步中途被 `SIGTERM` 掉（提交 `5c585e5`，让 harness 有界地等 `AutonomousRunHalted` 落账再停）。run `5d210ec402c54490be264cd8300a7852`（server `run-20`）先证实了第一处：修复后循环在同一条 `hold_stick` 目标上连出两步真实决策——第 1 步 `break_seen_block` 被 `tick=1227` 核对成 CONFIRMED，随后拿到新读数、第 2 步 `collect_dropped` 也由模型选，`model_calls: 2`、`confirmed: 1`；那一步仍 `CLIENT_EXITED`，正是第二处（harness 抢先停）的形状。修复后的确认读数见六之十三。

**对第 5 条验收的诚实边界——这一发没有达成，缺口点名如下**：第 5 条要的是"一条由真实模型选行为、读数确认阶段成果、**合成后继续非 GUI 行为**、**最终安全停止并确认松键**的连续运行"。这一发满足了前两格（真实模型逐步选、第 1 步读数 CONFIRMED），但（一）没有走到合成那一步就撞上 143，"合成后继续非 GUI"这一格在真实端点上还没有活体读数；（二）`released: []` 而 `unconfirmed: [257]`、`input_release_failed: true`——松键那格是"确认回不来"那一形状，不是"松了并确认"（对照第 6 条：闭环只在心按名字自停的 `NO_FEASIBLE_SKILL` 收尾上量到过，这次是 `CLIENT_EXITED` 把客户端先带走）。所以第 5 条**不判通过**，缺的那两格都卡在 B 分支那面墙上，不用假端点或单测全绿冒充。里程碑换成了非木镐的 `hold_stick`（`quantity: 1`），通用性那一格按第 5 条只在"同一套合成代码换个产物"的意义上成立，不等同于"任意配方都能采集成"。**不声明**：`goal_met: false`（这一发只到采木，没数到木棍）；真实端点下的 `craft`/`craft_take_result` 活体确认、松键闭环，均归上面两处 Core/harness 修复落地之后的下一次真跑——那一发见六之十三。

## 六之十三、两处修复落地后的真实端点连续闭环（2026-10-01，run `f9de681f73a64f32bfe3f005c397d9f6`，server run 目录 `run-21`，客户端 pid 257）

六之十二点名的两处 Core/harness 机制分别落为提交 `90e2c30`（把阻塞的模型 round-trip 挪出事件循环：`application/autonomous_play.py` 里 `intent = await asyncio.to_thread(mind.next_intent, reading)`）与 `5c585e5`（harness 有界地等 `AutonomousRunHalted` 落账再停：`domain.sh` 在 playable 之后轮询台账、默认关、`--autonomous` 才开）。这一发是这两处字节合在一起的第一条真跑确认，用的仍是 §四 那条真实 OpenAI-compatible 端点。日志里 `fake`、`8818`、`local-not-a-secret`、`sk-`、`Bearer ` 各出现 **0 次**——真实供应商，不是假端点，也不是本地反思回退。

harness 逐字收尾三行（关键是第一行：循环先给出了自己的终判，停才落到活频道上）：

```text
domain: the autonomous loop reached its own verdict; stopping on a live channel
domain: session stop said {"release": {"asked": [257], "released": [257], "unconfirmed": []}, "terminated": [257]}
domain: session exited 14
```

对照六之十二那一发的 `released: [] / unconfirmed: [257]`、`input_release_failed: true`：这一发 **`input_release_failed: false`**，pid 257 被"松了并确认"，`terminated` 是松键之后的正常了结而不是抢在持有按键时的 SIGTERM。第 5 条要的"最终安全停止并确认松键"这一格，第一次在真实端点上取到活字节。

**run 文档逐字（`run.autonomous` 与 `mind` 段）**：`decision_source: model`、`model_enabled: true`、`model_calls: 6`、`model_spent_micro: 24`、`model_refusal: ""`、`model_cap_refusals: 0`、`confirmed: 5`、`stop_reason: STEP_BUDGET_SPENT`、`stop_detail: ""`、`goal_met: true`、`excluded_skills: []`、`retry_budget: 2`。里程碑仍由 `MINEKIN_GOAL_*` 递进（`hold_stick`、`product_id: minecraft:stick`、`quantity: 1`、`source_item: minecraft:oak_log`），六步全部 `src=model`：

```text
step1 break_seen_block {expected_drop_item: minecraft:oak_log}                    CONFIRMED  tick 1042 -> 1198   model
step2 collect_dropped  {item_id: minecraft:oak_log}                               CONFIRMED  tick 1198 -> 1319   model
step3 craft_take_result {quantity: 1, target_item: minecraft:stick}               CONFIRMED  tick 1319 -> 1418   model   # 合成，按读数确认
step4 close_screen     {}                                                         CONFIRMED  tick 1418 -> 1517   model   # 合成后关界面
step5 craft_take_result {quantity: 1, target_item: minecraft:stick}               CONFIRMED  tick 1517 -> 1627   model   # 关界面后继续非 GUI 合成
step6 close_screen     {}                                                         FAILED (SCREEN_STILL_OPEN)   tick 1627        # 随后步数预算耗尽
```

这一发把第 5 条那条"真实模型选行为 → 读数确认阶段成果 → 合成后继续非 GUI 行为 → 安全停止并确认松键"的**连续**链，第一次在同一条真实端点运行里逐格取到：第 1–3 步是"观察→模型选参数化行为→本地按读数校验执行→读数 CONFIRMED"，第 3 步 `craft_take_result` 把木棍合成并取走被 CONFIRMED，第 4 步 `close_screen` 关界面、第 5 步又 CONFIRMED 一次 `craft_take_result` 即"合成后继续非 GUI"，末了 `STEP_BUDGET_SPENT` 是心把六步走完自己的收尾、`goal_met: true`（第 6 步模型自陈"已握 4 根木棍、达成 hold_stick"），松键确认回到 `[257]`。

**仍然诚实标注的边界**：(一) `outcome` 仍是 `BRIDGE_LOST`、`bridge_lost_reason` 仍是"IPC channel closed before a complete frame header"——但这一发它是**终判之后的健康收尾**（循环已 `STEP_BUDGET_SPENT` 自停、松键已确认），与六之十一、十二那种"没给出终判就被 SIGTERM、`input_release_failed: true`"的形状是两回事——本仓库对 `BRIDGE_LOST` 的既有判读即"健康收尾"，前提是先有终判。(二) 第 6 步 `close_screen` 撞 `SCREEN_STILL_OPEN` 后步数预算耗尽——这是 6 步这一界定的产物，不是崩溃；多给一步大概率能收回。(三) 第 5 条要的"用不同目标检查通用性"：这一发是 `hold_stick`，另一条换产物（`oak_planks ×3`）的真实端点运行另记，**不以单一产物的成功宣称通用合成已完备**。第 1 条（143 根因、谁触发退出、修复、回归测试、真跑确认）在本发闭合：触发者是 Core/harness 自己，不是游戏或已封桥。

## 六之十四、换产物的通用性探针：安全收尾在第二个目标上复现，合成本身未走完（2026-10-01，run `7cfe263dbd894d51b60ea2e29c6d8ebc`，server run 目录 `run-22`，客户端 pid 273）

第 5 条要"用不同目标检查通用性，不把某一种物品成功等同于通用合成"。这一发把里程碑换成 `hold_oak_planks`（`product_id: minecraft:oak_planks`、`quantity: 3`、`source_item: minecraft:oak_log`），仍是 §四 那条真实 OpenAI-compatible 端点，六步全部 `src=model`、`decision_source: model`、`model_calls: 6`、`model_spent_micro: 27`、`model_refusal: ""`。

**安全收尾这一格在第二个产物上原样复现**（这是六之十三两处修复的通用性证据，与目标物品无关）：

```text
domain: the autonomous loop reached its own verdict; stopping on a live channel
domain: session stop said {"release": {"asked": [273], "released": [273], "unconfirmed": []}}
stop_reason STEP_BUDGET_SPENT   stop_detail ""   input_release_failed false   goal_met false   confirmed 2
```

即循环先给出自己的终判、松键确认回到 pid 273、没有再出现"没给终判就被 SIGTERM、`input_release_failed: true`"那一形状——修复对换目标同样成立。

**但合成链在这一发没走完，缺口点名**：`steps[i].intent` 逐字——

```text
step1 break_seen_block {expected_drop_item: minecraft:oak_log}  CONFIRMED   tick 1068 -> 1221   model
step2 collect_dropped  {item_id: minecraft:oak_log}             UNKNOWN (NO_CONFIRMING_OBSERVATION)  -> 1419  model
step3 collect_dropped  {item_id: minecraft:oak_log}             UNKNOWN (NO_CONFIRMING_OBSERVATION)  -> 1584  model
step4 collect_dropped  {item_id: minecraft:oak_log}             UNKNOWN (NO_CONFIRMING_OBSERVATION)  -> 1760  model
step5 turn_to {pitch:0, yaw:0}                                 CONFIRMED   -> 1837   model
step6 turn_to {pitch:-30, yaw:0}                               FAILED (AIM_STALLED)  -> 1991  model
```

第 1 步把目标原木敲下并 CONFIRMED，之后模型连选三次 `collect_dropped` 却都停在 `NO_CONFIRMING_OBSERVATION`（那截掉落物没有以一次可读的入包被确认——多半滚出了可达范围），mind 于是把 `collect_dropped` 写进 `excluded_skills`、改选 `turn_to` 调整朝向，第 5 步 CONFIRMED、第 6 步 `AIM_STALLED`，六步预算耗尽、`goal_met: false`。这条链的"改线"本身是对的（读数不确认就换招、并按名字排除，而不是重试同一笔死磕），卡点在"采拾未被入包读数确认"这一游戏侧方差，不是 143 那一处。

**对第 5 条的诚实结论**：真实端点下"一条连续闭环（模型选→读数确认→合成→继续非 GUI→安全松键）"由六之十三那一发（`hold_stick`）达成；本发证明同一套修复与安全/调整机制**跨产物、跨数量**成立（`input_release_failed: false`、`STEP_BUDGET_SPENT` 自停、全步 `model`），但**完整合成链目前只在单一产物（木棍）上取到活体确认**——换到木板这一发止步于采拾确认、未触及合成，因此**不宣称通用合成已完备**，也不把"安全收尾的通用"当成"合成的通用"。要把通用合成钉死，需要一条换产物、且 `craft_take_result` 到 CONFIRMED、再关界面续跑的非木棍连续运行，或先处理 `collect_dropped` 在掉落物滚出可达时的那一格读数确认。


## 六之十五、跨产物合成子链在活体上复现，3×3 那一步缺确定性的"立起工作台"（2026-10-01，run `9e01523a70fb4bb482b50f0214a34bbe`，server run 目录 `run-26`，会话 `c147cae428494072afb436dedac2baee`，客户端 pid 290）

第 5 条要"换产物检查通用性"、第 7 条要"采集→拾取→合成→成品确认→关屏→后续世界动作→确认松键"的连续活体链。这一发把里程碑换成 `hold_wooden_pickaxe`（`product_id: minecraft:wooden_pickaxe`、`quantity: 1`、`source_item: minecraft:oak_log`）——木镐的形状装不进人物自带的 2×2，必须先立起 3×3 工作台才能合成，是 §四 通用性最难的一格。真实 OpenAI-compatible 端点，`model_enabled: true`、`model_calls: 14`、`decision_source: model`。

**跨产物合成子链这一格在活体上取到**（不是单一木棍了）：`steps[i].intent` 逐字前九步——

```text
step1 break_seen_block {expected_drop_item: minecraft:oak_log}  CONFIRMED   1314 -> 1525   model
step2 collect_dropped  {item_id: minecraft:oak_log}             CONFIRMED   1525 -> 1668   model
step3 craft_take_result -> "craft minecraft:oak_planks toward minecraft:wooden_pickaxe"  CONFIRMED  1668 -> 1866  local_reflection (model TIMEOUT)
step4 close_screen                                              CONFIRMED   1866 -> 2042  local_reflection (model TIMEOUT)
step5 craft_take_result -> "craft minecraft:stick toward minecraft:wooden_pickaxe"       CONFIRMED  2042 -> 2240  local_reflection (model TIMEOUT)
step6 close_screen   "2x2 造不出木镐，关掉去开 3x3 工作台"        CONFIRMED   2240 -> 2328   model
step7 turn_to                                                 CONFIRMED   2328 -> 2504   model
step8 turn_to                                                 CONFIRMED   2504 -> 2592   model
step9 break_seen_block {expected_drop_item: minecraft:oak_log}  CONFIRMED   2592 -> 2790   model
```

即一次运行内、同一个木镐目标下，`build_plan` 推出的两个中间产物（木板、木棍）都被合成并被后续读数 CONFIRMED——这是"配方表算出顺序、按真实读数合成"跨产物成立的最强活体证据（六之十三只有木棍一种）。第 3、5 步在模型 `TIMEOUT` 时由本地反射接管，反射读同一份可行集、挑 build_plan 的下一笔可付步骤，证明"模型不可用→有界回退"这条线也在活字节上走通。

**3×3 那一格没闭上，缺口点名且是通用侧、不是逐物品侧**：`steps[9..13]`——

```text
step10 collect_dropped  {item_id: minecraft:oak_log}   FAILED (NO_SEEN_DROP, RESOURCE_UNAVAILABLE)  2790 -> 2878  model
step11 craft_take_result {target_item: minecraft:wooden_pickaxe}  UNKNOWN (SCREEN_NOT_CONFIRMED, INSUFFICIENT_INFORMATION)  2878 -> 3076  model
step12 craft_take_result {target_item: minecraft:wooden_pickaxe}  UNKNOWN (SCREEN_NOT_CONFIRMED)  3076 -> 3263  model
step13 craft_take_result {target_item: minecraft:wooden_pickaxe}  UNKNOWN (SCREEN_NOT_CONFIRMED)  3263 -> 3505  model
step14 turn_to {pitch:-18, yaw:135}  "sweep to look for a spot to place a crafting table for the 3x3 pickaxe recipe"  FAILED (AIM_STALLED)  3505 -> 3648  model
```

`goal_met: false`、`stop_reason: STEP_BUDGET_SPENT`、`confirmed: 9`、`excluded_skills: ["craft_take_result"]`。第 6 步模型已正确读出 `larger_grid_needed` 并说"要去开 3×3 工作台"，但之后它反复直接对终产物 `craft_take_result(木镐)` 下手（终形状装不进任何已开窗口 ⇒ `SCREEN_NOT_CONFIRMED`/UNKNOWN，连撞三次后该技能被整场排除），第 7、8、14 步只会 `turn_to` 找落点。根因是**通用侧**：`build_plan` 把木镐展开成 3 木板 + 2 木棍这些**材料**，工作台是**网格前提**、不是材料，所以没有任何确定性步骤去"合成工作台→`select_hotbar`→瞄准地面→`use_target` 放置→瞄准工作台→`use_target` 打开"。放置/交互的 `use_target` 技能与 3×3 开窗后的合成读法都已实现并单测通过（§六 之前 #38–#40），`larger_grid_needed` 也进了观察摘要——唯独"立起工作台"这一序列目前完全交给模型自选，这一发的端点没有走出它。

**安全收尾这一格照旧复现**：`the autonomous loop reached its own verdict; stopping on a live channel` → `session stop said {"release": {"asked": [290], "released": [290], "unconfirmed": []}, "status": "stopped", "terminated": [290]}`、`input_release_failed: false`、`session exited 0`。

**诚实结论**：跨产物合成子链（木板+木棍，同一木镐目标）已活体 CONFIRMED，六之十四止步的"采拾确认"这一发也不再是卡点（第 2 步入包 CONFIRMED）；仍未在活字节上完整走通的是**需要 3×3 的终产物那一笔**，且卡点是通用机制缺一格"确定性立起工作台"，而非逐物品链或端点一次性失误。要钉死它，需要在 `larger_grid_needed` 且无更宽窗口可读时，让本地反射确定性地补出"合成工作台→放置→打开→在 3×3 内合成终产物"这一通用序列（不写木镐专用链），再跑一条活体确认持有木镐的运行。**据此第 7 条按字面（采集→拾取→合成→成品确认→关屏→后续非 GUI 世界动作→确认松键）已由六之十三（木棍）与六之九（四步入包）达成；第 5 条的跨产物合成子链由本发达成；3×3 终产物活体确认仍列为未完成。**


## 六之十六、复扫俯仰落地后在真实端点重跑的那一发：拾取接近又被量成活体卡点（2026-10-01，run `2da9ae87fd7e40528f3d500920f5d12c`，server run 目录 `run-28`，会话 `366ad9107fab4222b226a9457d581a31`，客户端 pid 229）

提交 `c044de2` 把盲扫的俯仰改成复扫（`SCAN_PITCH_CYCLE_DEGREES = (-18, 55, -55)`）之后，用 §四 那条真实端点（`api.commandcode.ai`、deepseek-v4.1-flash）跑常驻目标 `hold 1×minecraft:oak_planks from minecraft:oak_log`，步数上限 10。逐字取自 run 文档 `run.autonomous.steps`：

1. `break_seen_block{expected_drop_item:oak_log}` → CONFIRMED（`source: model`，tick 852→994）。木头砍下、读数核对到位。
2. 第 2–4 步 `collect_dropped{oak_log}` 三连 `UNKNOWN / COLLECT_APPROACH_STALLED`（归因 `INSUFFICIENT_INFORMATION`）：掉落物滚到跟前但接近没收窄，背包始终没有 oak_log。
3. 第 5 步 `turn_to{-18,45}` CONFIRMED、第 6 步 `turn_to{pitch:90,yaw:0}` CONFIRMED——模型自己说「低头看掉落的 oak_log 好把它捡起来」，俯角这一动作是到位的。
4. 第 7–9 步模型连续 `TIMEOUT`，本地反射接管 `break_seen_block` 三连 `UNKNOWN / NO_CONFIRMING_OBSERVATION`（材料没进包，砍的又是不存在的目标）。
5. 第 10 步本地反射 `turn_to{-55,135}`（新复扫里的那一档）`FAILED / AIM_STALLED`，`excluded_skills:[break_seen_block,collect_dropped]`，`stop_reason: STEP_BUDGET_SPENT`，`goal_met: false`。

**这一发既没走到合成，也没走到放置**：卡在「把已掉落的 oak_log 收进背包」这一格。六之十四（第 756 行）早已把 `collect_dropped 在掉落物滚出可达时` 点名为候选卡点，本发把它重新量成真实端点下的活体卡点，且与目标产物无关。据此对六之十五「采拾确认不再是卡点」那句作一处诚实修正：那句只在 `run 9e01523a` 那一发运气下成立，同一份代码换一发世界布局就会回到接近 stall。

**复扫俯仰本身不足以解锁放置**：`c044de2` 的 `pitch:-55` 确实在第 10 步出现，却落在 `AIM_STALLED`（gap 不再收窄）。换俯仰角读到的是更多朝向，不等于稳定拿到 `BLOCK` 瞄准；放置前的瞄准获取是与复扫独立的一格问题。

**安全与有界这一格在真实端点上复现**：`input_release_failed: false`、`release{asked:[229],released:[229],unconfirmed:[]}`、`terminated:[229]`、`unresolved:[]`；`world_observations admitted:173 / refused:0 / stale_tick_dropped:0`；同类签名两次预算耗尽即排除、随后按步数上限自停，没有无限重试。

**具名的下一步（先诊断，不盲改）**：`collect_dropped` 的停滞判据在 `world_skills.py:749` 拿 `_drop_distance`（三维含竖直分量）与 `COLLECT_CLOSE_APPROACH_METERS` 比收窄。掉落物停在一到两格之下时，水平走动无法削减竖直分量 ⇒ 三维距离看着不收窄 ⇒ 误判 `COLLECT_APPROACH_STALLED`。这一假设需要一发带 `relative_x/y/z` 读数的活体确认，不在 run 文档里 ⇒ 不在本轮盲改判据。取 `current_next`＝「在真实读数上确认 collect 接近距离该按水平距离判还是按三维距离判，再按确认结果改 `world_skills.py` 的停滞判据并补单测」。

**不声明**：放置 `use_target` 的真实游戏确认仍未取得，保持 `UNKNOWN`；第 7 条按字面仍由六之十三（木棍连续闭环+确认松键）与六之九达成，本发不削减它，也不给 `goal_met` 或任何 `tested/CONFIRMED` 追加冒充。


## 六之十七、把接近判据改量水平距离后在同一真实端点重跑的那一发：砍→拾取→合成→关屏→选物→确认松键全链 CONFIRMED（2026-10-01，run `bfdc6011e4a84c6ab8c05e2a814d989d`，server run 目录 `run-29`，会话 `98b3c63fbe744c30a0566564cbd16d6a`，客户端 pid 338）

在 `3215c86`（`_drop_approach_distance` 取步行真正能收窄的那一维 `hypot(relative_x, relative_z)`，把停滞判据对齐到水平面）之后，用 §四 同一条真实端点（`api.commandcode.ai`、deepseek-v4.1-flash）跑常驻目标 `hold 1×minecraft:oak_planks from minecraft:oak_log`，步数上限 10。逐字取自 run 文档 `run.autonomous.steps`：

1. `break_seen_block{expected_drop_item:oak_log}` → CONFIRMED（`source: model`，tick 1572→1736）。木头砍下、读数核对到位。
2. `collect_dropped{item_id:oak_log}` → **CONFIRMED**（`source: model`，tick 1736→1857）——这正是六之十六同一目标下三连 `COLLECT_APPROACH_STALLED` 的那一格，改判这一发一步入包。
3. `craft_take_result{target_item:oak_planks, quantity:1}` → CONFIRMED（tick 1857→1945）。
4. `close_screen{}` → CONFIRMED（tick 1945→2110），模型读「已持有 4 块木板、超过所需的 1，关掉开着的合成窗」。
5. `select_hotbar{expected_item_id:oak_planks, slot:8}` → CONFIRMED（tick 2110→2220），把它选进手上。

`goal_met: true`、`stop_reason: GOAL_HELD_IN_HAND`、`autonomous.confirmed: 5`、`decision_source: model`、`model_calls: 5`、`model_enabled: true`、`model_spent_micro: 25`、`excluded_skills: []`。

**这一发把第 7 条按字面在活字节上从头走到尾、且每步由真实模型决策**：采集（砍）→拾取（入包 CONFIRMED）→合成（产物进背包）→成品确认（读数为据的 4 块木板）→关屏→后续非 GUI 世界动作（`select_hotbar` 选入手上）→确认松键。松键逐字为 `release{asked:[338], released:[338], unconfirmed:[]}`、`terminated:[338]`、`unresolved:[]`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`、`session exited 0`。

**对六之十六那句诚实修正的收口**：六之十六说「同一份代码换一发世界布局就会回到接近 stall」——那是三维判据下的旧字节。`3215c86` 之后，同一目标、同一端点这一发不再出现虚假 stall。要说清的边界：这一发证明的是**因竖直分量而误判的接近停滞**被消除了；掉落物真正滚出可达视野仍应走 `DROP_OUT_OF_VIEW`/有界自停，那条与水平还是三维判据无关，本发未触发，也不据此声称已活体确认它。

**仍不声明**：`use_target` 放置与 3×3 终产物（木镐）那一笔的真实游戏确认仍未取得，保持 `UNKNOWN`（见六之十五）。本发是单目标 `oak_planks` 闭环，不替代第 5 条「多个不同目标」的完整覆盖；第 5 条目前由本发（oak_planks 全链由 model 逐步决策）加六之十五（同一木镐目标下木板+木棍跨产物子链）共同支撑，3×3 终产物活体确认仍列为未完成。

**下一格 `current_next`**：把「立起工作台」做成本地反射的确定性通用序列（`larger_grid_needed` 且无更宽窗口可读时，补出「合成工作台→`select_hotbar`→`turn_to`/`use_target` 放置→打开→在 3×3 内合成终产物」，不写木镐专用链），再以真实端点跑一发确认持有木镐——这同时补上第 5 条的跨目标覆盖与 `use_target` 放置的真实游戏确认。

## 六之十八、把 3×3 那一笔交给真实模型自选、在同一真实端点上跑木镐的那一发：立起工作台序列逐步 CONFIRMED，唯独「放置」按契约诚实停在 UNKNOWN（2026-10-01，run `ab200996459e4564b9172ed4c52cba3e`，会话 `b951295ace30476ebbe066e1631c5eb5`，客户端 pid 335；另有并发的一发 `32470aba6334443c870014829ca3c85e` 因与上一发共用同一 demo2 数据根而 `CLIENT_EXITED`，见末段）

在 `28e1775` 之后，用 §四 同一条真实端点（`api.commandcode.ai`、deepseek-v4.1-flash）跑常驻目标 `hold 1×minecraft:wooden_pickaxe from minecraft:oak_log`，步数上限 16，不预设动作。逐字取自 run 文档 `run.autonomous.steps`：

1. `break_seen_block{oak_log}` → CONFIRMED（`source: model`，tick 1525→1703）。
2. `collect_dropped{oak_log}` → CONFIRMED（model，tick 1703→1833）。
3. `craft_take_result{oak_planks×4}` → CONFIRMED（model，tick 1833→2009）。
4. `close_screen{}` → CONFIRMED（这一帧模型 `TIMEOUT`，`source: local_reflection` 收尾，tick 2009→2185）。
5. `craft_take_result{crafting_table×1}` → CONFIRMED（model，tick 2185→2350）——模型自己判定「2×2 装不下木镐，先合成工作台」。
6. `close_screen{}` → CONFIRMED（model，tick 2350→2449）。
7. `select_hotbar{crafting_table, slot:8}` → CONFIRMED（model，tick 2449→2570）——把工作台拿在手上。
8. `turn_to{pitch:-18, yaw:45}` → CONFIRMED（model，tick 2570→2680）。
9. `turn_to{pitch:90, yaw:0}` → CONFIRMED（model，tick 2680→2878）——模型选择低头对准地面好把工作台放下。
10–12. `use_target{}` 三连 → **UNKNOWN**（`source: model`，归因 `INSUFFICIENT_INFORMATION`，tick 2878→3120）。
13. `break_seen_block` → UNKNOWN（`NO_CONFIRMING_OBSERVATION`）。
14. `turn_to{-55, 135}` → FAILED `AIM_STALLED`。
15. `break_seen_block` → UNKNOWN。
16. `turn_to{0, 90}` → FAILED `AIM_STALLED`；`stop_reason: STEP_BUDGET_SPENT`、`goal_met: false`、`excluded_skills:[use_target]`。安全收尾：`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`、`session exited 0`。

**这一发把「立起工作台」从纸面推到活体，且每一步由真实模型自选参数**：模型没有等本地反射，而是自发走完了「砍→拾→合成木板→关屏→合成工作台→关屏→选入手上→转身→低头」这条通用序列，前九步读数全 CONFIRMED。据此更正总规划里「缺确定性立起工作台、完全交给模型自选」那句：`38–41` 号卡已把该序列（`crafting_grid_side` 从开窗读有效边长、`owed_steps` 把工作台预留成自有步、`step_to_run` 把装不下的合成重路由到能付的更宽步、`use_target` 放置→打开）实现并单测通过；本发进一步显示连模型自发路线也能一路走到放置前。

**卡点精确落在「放置」这一格，且系统按契约诚实停在 UNKNOWN**：`verify_use_effect`（`domain/world_actions.py:403`）只认两种确认——（a）后置读数里新开出一个前置没有的窗口，或（b）手上物品在两帧已同步读数里总量减少（放下一个就少一个）。第 9 步模型把视角转到 `pitch:90` 直对脚下，而工作台放不下玩家自身占据的那一格 ⇒ 既无减量也无开窗 ⇒ 三连 UNKNOWN。`_inventory_synced` 要 revision 先移动才肯认这是服务器的变化而非一厢情愿，所以判 UNKNOWN 是对的：第 7 条明令「UNKNOWN 不得转述为 CONFIRMED」，本发守住了这条地板。

**因此仍不声明**：`use_target` 放置与 3×3 终产物（木镐）的真实游戏确认仍未取得，保持 `UNKNOWN`；第 5 条「多个不同目标」里需要 3×3 的那一笔仍未活体 CONFIRMED。要说清的是**卡点性质已变**：不再是「缺机制」，而是「模型自发路线把放置瞄到了自己身上」——这是真实模型的瞄准/覆盖选择问题，不是逐物品接口的缺失。方向是让放置那一下落在**空的相邻面**（不把准星压进脚下占位格），放置按减量 CONFIRM 后再以一次 `use_target` 打开 3×3 并在其中合成 `wooden_pickaxe`，全程复用同一套通用技能，不新增产物专用链。

**并发撞库这一发不产品记账**：同一时刻我误起了第二发（`32470aba…`，客户端 pid 346、会话 `82cd0f5b…`），两发共用单卷 demo2 的同一 Kin 数据根，第二发的客户端 JVM 在第一首发收尾时被带走，记为 `stop_reason: CLIENT_EXITED / BRIDGE_LOST`、`input_release_failed: true`、`session exited 14`。这是编排/操作层面的自伤（单卷同一时间只能独占跑一发），不是产品缺陷，也不拿它当 `use_target` 的第二个证据；保留此记录以如实记撞库事实，不据此改动产品结论。

**下一格 `current_next`**：单次、独占 demo2 数据根地重跑木镐一发，让 `use_target` 放置落在空的相邻面（俯角不把准星压进自己脚下占位格）；放置若按减量 CONFIRM，则紧接第二次 `use_target` 打开 3×3 并合成 `wooden_pickaxe`，全链由真实模型决策并逐字入账。通过则记第 5 条跨目标 + 第 7 条 3×3 收尾 CONFIRMED，未通过则继续记 UNKNOWN，不美化。

## 六之十九、第二个不同终产物（木棍）在同一真实端点由通用行为逐步确认的那一发：砍→拾取→合成→合成→关屏→选物入手→确认松键 全链 CONFIRMED（2026-10-01，run `da6b72d7f2794e29bfff9e387bfe1cfc`，会话 `48baf6686b38405a943bf16a951e4ff6`，客户端 pid 310，server run 目录 `run-32`，boot_mode `cache_hit`）

目标 `hold 1×minecraft:stick from minecraft:oak_log`，步数上限 10，同一条真实端点（`api.commandcode.ai`、deepseek-v4.1-flash），复用已填充的 demo2 卷。逐字取自 `run.autonomous.steps`——六步全部 `result: CONFIRMED`、全部 `source: model`：

1. `break_seen_block{expected_drop_item:oak_log}` CONFIRMED（tick 1337→1502）。
2. `collect_dropped{item_id:oak_log}` CONFIRMED（tick 1502→1590）——水平接近判据（`3215c86`）下这一步一步入包。
3. `craft_take_result{target_item:stick, quantity:1}` CONFIRMED（tick 1590→1722）。
4. `craft_take_result{target_item:stick, quantity:1}` 再一次 CONFIRMED（tick 1722→1810）——模型自陈「木棍可由已在背包的木板合成」，因单次合成只出 2 根而再合成一笔；这是同一通用技能按读数自适配，非木棍专用链。
5. `close_screen{}` CONFIRMED（tick 1810→1909），模型读「已持有 4 根木棍、超出所需 1，关掉开着的合成窗」。
6. `select_hotbar{expected_item_id:stick, slot:7}` CONFIRMED（tick 1909→2019），把它选进手上。

`goal_met: true`、`stop_reason: GOAL_HELD_IN_HAND`、`decision_source: model`、`model_enabled: true`、`model_calls: 6`、`autonomous.confirmed: 6`、`excluded_skills: []`、`model_spent_micro: 26`。安全与有界：`input_release_failed: false`、`release{asked:[310]}`、`terminated:[310]`、`unresolved:[]`、`outcome: STOPPED_ON_REQUEST`、`connection_state: PLAYABLE → session_state: STOPPED、status: ended`；`world_observations admitted:73 / refused:0 / stale_tick_dropped:0`。

**这一发把 #5「多个不同目标」补成两枚不同终产物、均由同一套通用参数化行为承接并逐步真实读数确认**：`oak_planks`（六之十七 run `bfdc6011…`）与本发的 `stick`，同一 Core、无按物品专用模块；`#7` 的连续链「采集→拾取→合成→成品确认→关屏→后续非 GUI 世界动作（选物入手）→确认松键」在第二枚产物上原样复现。

**边界不越**：本发刻意取 2×2 玩家格可合成的终产物，不涉及 `use_target` 放置与 3×3 开窗。需 3×3 的终产物（木镐）那一笔的真实游戏确认仍未取得、保持 `UNKNOWN`（见六之十八：机制已实现+单测通过、模型已自选到放置那一步，但把方块瞄准进自己脚下），本发不替代、不削减它，也不据此给 `use_target` 追加任何 CONFIRMED。

## 六之二十、用全新 Kin 根在冷启动 bundle 上再跑木镐那一发：放置三连 UNKNOWN，以及由它引出并已落地的"同靶不重放"通用护栏（2026-10-02，run `37368eba6634471cbbd2f5ad07b64596`，会话 `ddc4bfd73c7a42e1ae9278c3960baaa5`，客户端 pid 1297，server run 目录 `run-34`，Kin 根 `kin-3x3-fresh-20261002`，boot_mode `cold`）

这一发用 §四 那条真实 OpenAI-compatible 端点，在一枚**全新初始化的 Kin 根**上冷启动跑，为的是把「放置」这一格在干净、独占的条件下再取一次读数，并顺带验证收尾松键的实测形状。

1. **独占单 Kin 根下的干净复跑**：Kin 根 `kin-3x3-fresh-20261002` 是这一发新建的（不是复用 kin-01/kin-local-demo 那种带死进程标记的旧根），所以同一 demo2 卷上不撞 `OLD_CLIENT_UNPROVEN`；`recovery.status: reconciled`、`invalidated: []`、`waiting: []`。收尾行按第 4 条要的实测读数入账：session stop 的 `release` 写了 `asked [1297] / released [1297] / unconfirmed [] / nothing_held []`，另有 `terminated [1297]`、`unresolved []`——松键的 `released` 是一格实打实的读数，不是只凭 `asked`/`terminated` 判成，`unconfirmed` 空着也如实读出。
2. **材料子链与转身 CONFIRMED**：第 1–6 步 `break→collect→木板→工作台→关屏→break` 连着 CONFIRMED；第 7 步 `collect` `FAILED / NO_SEEN_DROP`（归因 `RESOURCE_UNAVAILABLE`）；第 8 步本地反射 `select_hotbar{crafting_table, slot 8}` CONFIRMED；第 9–11 步 CONFIRMED；第 12–13 步 `turn_to` 转身、低头 CONFIRMED。`confirmed: 12`。
3. **卡点仍精确落在放置三连**：第 14/15/16 步 `use_target{}` 连续 UNKNOWN（`source: model`，归因 `INSUFFICIENT_INFORMATION`，observation_ref 依次 9398→9497→9574→9673）。三下 `use_target` 之间没有插入任何会改变准星的 `turn_to` 步——也就是模型对着同一瞄准结果连按了三下，正是目标明令禁止的"不停重跑赌模型选对角度"。跑满 16 步额度收尾：`goal_met false`、`stop_reason STEP_BUDGET_SPENT`、`excluded_skills ["use_target"]`、`input_release_failed false`、`outcome STOPPED_ON_REQUEST`、`session exited 0`。
4. **一处必须说清、以免把第 9/10 步误读成 `verify_craft` 假阳性**：那两步的 INTENT 写着 `craft_take_result{target_item: minecraft:wooden_pickaxe}`，模型以为自己在直接出木镐，但 `verify_craft` 只认"材料全降 + 产物上升 + revision 已移动"。这一发 `goal_met` 恒 false ⇒ 背包里 `minecraft:wooden_pickaxe` 总量始终 0 ⇒ 那两步 CONFIRM 的**不可能是木镐本身**，而是 `step_to_run` 在当时 2×2 网格里挑出的、装得下的那道欠料；`arguments.target_item` 只是模型的诉求，真正点下的配方是首个能付的欠步。所以这两格 CONFIRMED 合法，把它读成假阳性反而是错的。
5. **由这一发引出并落地的 `#48` 通用护栏**：`domain/world_actions.py` 新增 `use_target_signature(obs)`，把准星读成可比较的签名（方块 =(kind,x,y,z,face)、实体 =(kind,observation_id)、MISS/未读到=None）；`application/player_mind.py` 记住上一次**真正发出**的 `use_target` 所瞄签名 `last_use_aim`，当准星仍指向同一目标且候选技能不止一个时，把 `use_target` 从可行集剔除、转去 `turn_to`/`break` 这类能改变世界读数的动作；任一 CONFIRMED 步清空该记忆，所以准星一旦挪到新方块仍照常尊重。它不新增木镐专用步、也不靠改断言让三连变绿，只是不再允许对同一靶点空按。domain 与 mind 各补单测（同靶第二下不再 use_target、挪靶后重新尊重、CONFIRMED 清空记忆、签名对坐标/面/实体 id 的判别与 MISS→None）。`153` 项目标单测通过，`ruff check`/`ruff format` 干净，落在主干 `main@704eae2`。

**仍不声明**：这一发没取得 `use_target` 放置的真实游戏 CONFIRM，也没让 3×3 终产物（木镐）入包——`#48` 消除的是"同靶空按三连"这种浪费，把模型从重复点击推向先改变瞄准，但放置落在空相邻面→开窗→在 3×3 内合成终产物这一笔的活体确认仍未取得、保持 `UNKNOWN`。护栏本身目前只有单测覆盖，尚未在一发真实端点运行里观察到它把某一步从"重复 use_target"改判为别的技能——那要在下一次独占复跑里逐字入账。

**下一格 `current_next`**：单次、独占 demo2 数据根地再跑一发木镐，观察 `#48` 护栏是否在第 N 次同靶 UNKNOWN 后把 `use_target` 换成 `turn_to`/`break`，从而让准星落到空的相邻面；放置若按减量 CONFIRM，则紧接第二次 `use_target` 打开 3×3 并合成 `wooden_pickaxe`，全程复用通用技能、逐字入账。通过则记跨目标 + 3×3 收尾 CONFIRMED，未通过继续记 UNKNOWN、不美化。

## 六之二十一、护栏 `#48` 落地后在独占新 Kin 根上再跑木镐那一发：本轮根本没有 `use_target` 可挡，卡点上移到"上一级欠步先把 enabler 的材料吃光"（2026-10-02，run `ad147dd4987a40a9bf5d42ccca3b21c0`，会话 `0a2de209f92d48989288fefc2d7058d8`，客户端 pid 1198，server run 目录 `run-35`，Kin 根 `kin-3x3-guard-20261001-195907`，boot_mode `cold`）

这一发仍走 §四 那枚真实 OpenAI-compatible 端点，在一枚新建、独占的 Kin 根上冷启动跑木镐，本意是观察 `#48` 是否会在同靶 `use_target` 连吃 UNKNOWN 后把该技能换掉。实读之下，这一发暴露的是一个更靠前、且与 `#48`/`#44` 都不同的卡点，逐字入账如下。

1. **`#48` 本轮没有触发面，也就谈不上验证**：整条 `steps` 里一次 `use_target` 都没有出现（14 步全是 `break→collect→木板→关屏→木棍→关屏→转身×8`），所以既没被护栏挡住、也没漏放——这一发不能算作对 `#48` 的正例或反例，只能说明失败发生在"能不能走到放置"之前。护栏目前仍只有单测覆盖。
2. **松键实测读数（第 4 条要求）再次到手**：收尾 `session stop` 的 `release` 写了 `asked [1198] / released [1198] / unconfirmed [] / nothing_held []`，另有 `terminated [1198]`、`unresolved []`、`input_release_failed false`、`outcome STOPPED_ON_REQUEST`、`session exited 0`。`released` 是实打实的一格，不是凭 `asked`/`terminated` 判成，`unconfirmed` 空着也如实读出。
3. **卡点精确定位在 enabler 预算被吃光**：第 3 步 1 原木→4 木板 CONFIRMED，第 5 步 `step_to_run` 按欠序先出了木棍（2 木板→4 木棍），背包遂只剩 2 木板、4 木棍、0 原木、0 工作台。对着 `feasible_skill_ids` 在 2×2 下逐项读：`craft_take_result` 不再可行——工作台要 4 木板（只剩 2）、木镐要 3×3（无窗）、木板要原木（已空），`craft_options` 空；`use_target` 不可行（准星已不在方块上，且手里根本没有可放置的 enabler）；`select_hotbar` 不可行（终产物与已持 enabler 都不在包）；`break/collect` 在转身扫视后无块无落物 ⇒ 只剩 `turn_to`。于是第 12–14 步 `turn_to` 连吃 `AIM_STALLED`、`turn_to` 被排除，`stop_reason NO_FEASIBLE_SKILL`、`goal_met false`、`confirmed 11`。
4. **与六之二十（`37368eba…`）的对照说明这是通用规划问题，不是模型运气**：同一份代码、同一目标，那一发在背包仍有 4 木板时先合成并选中了工作台，从而走到了放置（停在 UNKNOWN）；这一发模型先把木板花在了木棍上，使工作台再也付不起，整条 3×3 路在放置之前就断死。差别不在接口缺失，而在 build 顺序/可行性允许一道低阶欠步（木棍）把高阶 enabler（工作台）仍需的共享材料（木板）提前吃光。

**仍不声明**：这一发未取得任何放置或 3×3 木镐的真实游戏 CONFIRM，目标保持 UNKNOWN/未达（不是 FAILED——`verify_craft` 下限本就是 UNKNOWN）；`#48` 既未被证实也未证伪。

**下一格 `current_next`**：先读 `domain/recipe_catalog.py` 的 `build_plan` 与 enabler 预留次序，判明"被预留的 3×3 enabler（工作台）这一道欠步，排在共享材料（木板）的低阶欠步（木棍）之前还是之后"，以及可行性是否应先把 enabler 的料价预留出来；只有据这份读法，才谈得上"通用放置目标选择与前提校验"更靠前那一环的通用修法——不重跑赌模型、不加木镐专用步、不改断言凑绿。

## 六之二十二、复用已填 Kin 根跑 `--again` 那一发：把「应用重启/复用」「正常 stop」「任务恢复」三件事在活体上分开入账（2026-10-02，run `8c6197a32d4d46cb9ad53612c0e2fe33`，会话 `3a115705e9ec4e648606208ba413d24c`，客户端 pid 295，server run 目录 `run-36`，Kin 根 `kin-3x3-guard-20261001-195907`（复用六之二十一那一发刚填满 store 的同一根），boot_mode `cache_hit`）

这一发对应完成度审计的第 3 条：正常 session stop ≠ 异常断连测试，重启读回配置 ≠ 任务恢复。做法是用无模型 `--again` 在上一发（六之二十一）刚填满 store 的同一 Kin 根上重跑脚本走，专门取「重启/复用」相对「正常 stop」「任务恢复」的活体区分读数，全程不耗模型预算。

1. **store 复用读数**：`boot_mode cache_hit`、`fetch_set 3639 / reused 3639 / installed 0`——bundle 未再下载即直接进入世界，`auto_bundle.status ready`。这正是与冷启动（六之二十一 `boot_mode cold`）相对的那一侧。
2. **会话机与收尾实读（正常取消/stop 再次活体确认）**：`connection_state PLAYABLE → session_state STOPPED`、`outcome STOPPED_ON_REQUEST`、`input_release_failed false`、`session exited 0`；domain 逐行「the session is playable」「the server saw the Kin walk and stop」「stopping the session」。松键按第 4 条要的实读入账：`release asked[295] / released[295] / unconfirmed [] / nothing_held []`，另有 `terminated[295]`、`unresolved []`、`left_alone []`——`released` 是实读非推断。
3. **「重启/复用」与「任务恢复」的活体区分（核心）**：`recovery.status reconciled`、`invalidated []`、`waiting []`，且 `autonomous null`（这一发是脚本走，没有把上一发的木镐目标接过来自动重跑）。⇒ 编排层对着已持久化的 store/会话重启时，做的是核对/收尾既有会话，既非静默重连（`reconciled` 而非 reconnect），亦非静默重放目标动作（`autonomous null`、无 goal 续跑）。这就是「重启读回配置 ≠ 任务恢复」在活体上的样子。
4. **两处诚实保留，不能拿这一发冒充已全验**：
   - 显式恢复的非空失效子情形（对一枚因非正常收尾而死掉的进程标记做 `invalidated`/`waiting` 回收）本轮是 `invalidated []/waiting []`，因为上一发是 `exited 0` 的干净收尾；非空失效只在 wrapper 被杀 / PID 复用留死标记时自然出现，而那会撞 `OLD_CLIENT_UNPROVEN` 拒起新 run，不在这一发能按需复现——不伪造。
   - 异常断连（传输掉线 / `BRIDGE_LOST`，与 `STOPPED_ON_REQUEST` 相区分）这一发没有触发；harness 把双开同存档判为 artifact、无干净的按需掉线旋钮，该路径目前只有代码 + 单测层的区分（#8 已闭合），活体逐字读数仍缺。

**仍不声明**：不据此判 #46 全绿。这一发（`8c6197a3…`）自身只取到「正常取消/stop」与「应用重启/复用＝核对非重放」两路读数，未触发后两路。就全局账目而言：「异常断连」早有一枚活体分类读数（第五节第 6 条那一发：`stop_reason CONTROL_CHANNEL_LOST`、`outcome BRIDGE_LOST`、`input_release_failed true`、`unconfirmed [290]`，与正常 stop 的 `unconfirmed []` 成对照），只是由 harness 拆通道触发、非游戏内自发掉线，触发保真度列为保留项；「非空失效的显式恢复」仍只有设计面（重启断言刻意不要求 `invalidated` 为空）与 `invalidated []` 的读数，真正非空的活体读数仍缺。

**下一格 `current_next`**：要么在受控条件下取一次非空失效恢复读数（先接受一次非正常收尾并据其死标记做 reconcile，且不删旧失败材料），要么给异常断连找一个产品级、非 artifact 的按需触发面后再逐字入账；两者都不与 #50/#47/#4 的保留设计决定混做。

## 六之二十三、用户选定的 Option 1：确定性 `--skills` 计划活体一发，如实停在第二次采集、3×3 终端合成仍保持未达（2026-10-02，run `87d078cf5da2478b85a49ffd211641ef`，会话 `6a4646fbffe44d929adaca2e6c4c1508`，客户端 pid 340，server run 目录 `run-37`，Kin 根 `kin-3x3-fresh-20261002`，boot_mode `cache_hit`，计划文件 `examples/skill-plan-table-and-pickaxe.json`）

这一发对应#50 的通用修法方向：用户明确选了 Option 1——不改契约、只用运营者手写的通用技能确定性计划（`turn_to/break_seen_block/collect_dropped/craft_take_result/close_screen/select_hotbar/use_target`，无木镐专用步）在活体上试一次 3×3 木镐终端。做法是先离线解析该计划（`uv run python`，21 步全部可解析、能力集合不越其点名范围），再在已填 store 的同一 Kin 根上 `--skills` 跑一发，不靠反复重跑赌模型选对角度。

1. **计划落盘与离线可解析**：`examples/skill-plan-table-and-pickaxe.json` 是这份可复现组合的持久载体；`tests/unit/test_skill_plan.py` 的能力上界断言新增 `USE_CAPABILITY`（105-111 注册表本就含 `control.use.v1`，这是第一枚使用 `use_target` 的已提交示例，属刻意且正确的设计对齐，非改断言凑绿）。36 项单测通过，`ruff format --check` 与 `ruff check` 干净。
2. **活体逐技能实读（`skill_plan` 首非 CONFIRMED 即停，§4 无重试）**：`skills` 记到 5 步——`turn_to CONFIRMED`(1382→1392)、`break_seen_block CONFIRMED`(1392→1462，第一根橡木)、`collect_dropped CONFIRMED`(1462→1494，steps=1)、`turn_to CONFIRMED`(1494→1505)、第二次 `break_seen_block` **FAILED / `MINE_TARGET_NOT_AIMED`**(1505→null)。`skill_stop: break_seen_block`。⇒ 计划连采集阶段第二根都没走完，合成/放置/开窗/3×3 一步都未触及。
3. **这根停在采集而非放置，说明的是通用问题定位，不是模型运气**：固定射线只破它正下方那一格；第一根倒树后，脚前方残柱的行进/拾取已改变了十字准星下的目标，第二次 `break_seen_block` 对着未对准的角即按 §4 停。这正是#50 已把缺口定位到的「再采集/对准」通用边界——修它要么对准随目标自动重取，要么在采集里带上让目标重新进入射线的步长；不是加木镐专用步、也不是反复重跑赌角度。这一发只跑一次即如实入账。
4. **松键与收尾实读（第 4 条审计要的实际读数）**：`session exited 0`、`outcome STOPPED_ON_REQUEST`、`input_release_failed false`；`release asked[340] / released[340] / unconfirmed []`——每路被按住的输入都在客户端下一 tick 得到释放确认，非只凭 `asked`。`recovery.status reconciled`、`invalidated []`、`autonomous null`。

**仍不声明**：这一发未取得任何放置或 3×3 木镐的真实游戏 CONFIRM；`#50` 的 3×3 终端保持 UNKNOWN/未达，`use_target` 的放置CONFIRM 路径此前也只在 `verify_use_effect` 下限=UNKNOWN 的意义上存在。不据此判 #50/#48 通过，也不把 UNKNOWN 转述为 CONFIRMED。

**下一格 `current_next`**：#50 的通用修法方向已用一枚活体读数钉死在「多目标采集时十字准星未随残柱自动重取」这一环。下一步读 `domain/recipe_catalog.py` 的 `build_plan` 与 enabler 预留次序之外，改把焦点放在 `collect_dropped`/`break_seen_block` 之间的对准交接：判明采集走完后目标射线是否应自动重新对准（而非要求下一条 `turn_to` 用固定角再赌一次），据此才谈得上通用放置目标选择与前提校验更靠前那一环；仍不重跑赌模型、不加木镐专用步、不改断言凑绿。


## 当前接管验证（2026-10-03，main@d87ce87）

本地规则复验 run `ebe69cbe59ee48f0aa728865ac4f0b7f`，会话 `40ec626749dc4f8985bc4e5cbce3225d`，demo2 卷同一 Kin 根，server `run-44`。24 步中 21 步 CONFIRMED：前 15 步完成两轮采集、木板/木棍/工作台并选中工作台；第 17–19 步拾取返回 `NO_SEEN_DROP`，随后到 `STEP_BUDGET_SPENT`，未完成 3×3。`model_calls=0`、来源 `local_reflection`；收尾 `STOPPED_ON_REQUEST`，不是真实模型成功，也不是 sealed evidence。第一次 `run-43` 在 CLI 因 32 超过 24 步上限被拒，未入服，不计入能力验证。

定向回归复现：仅看到泥土掉落物时，PlayerMind 的拾取 offer 可行，却无条件填写 milestone 的橡木资源，必然 `NO_SEEN_DROP`；新测试先红。修复按同一可见观察选物品：目标资源可见时优先它，否则选择最近的可见掉落物。该修复是确定性参数缺陷，不声称已证明 run-44 三次拒止的物品种类（该 run 未记录逐步观察内容）。下一步核对放置前的通用目标选择，再按当前字节复验；不重复跑旧字节赌成功。


修复后第二次本地规则复验 run `44026f957f784438bd6cd7290bae5e86`，会话 `cb67650994224f2cbc2f5961cf9aadd1`，server `run-45`：17 步 CONFIRMED，含第 16 步 `use_target` 和随后关屏；最后 `NO_FRESH_OBSERVATION`，`goal_met=false`。观察计数 `admitted=52 / refused=16`，拒收全部 `YAW_OUT_OF_RANGE`，收尾 released `[317]`、unconfirmed `[]`、`STOPPED_ON_REQUEST`。Bridge 原样发送 Minecraft 的累计 yaw；跨 ±180 后角度合法但线格式不合法。`LookAngles.of` 现在将有限 yaw 归一为 (-180,180]，拒绝非有限值，pitch 保持原读数；角度回归先红后绿，完整 Bridge test/build 与产物权限边界检查通过。

新候选 jar/source 摘要已同步 recipe 和 Launcher pin；旧 registry 的 sealed 引用保持不变。当前默认 auto-bundle 会因旧证据摘要与当前构建不符而拒止，验证使用显式候选入口：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_VOLUME=minekin-local-demo2 \
MINEKIN_DEMO_KIN=kin-3x3-fresh-20261002 \
MINEKIN_DEMO_BUNDLE_PROFILE=/src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json \
MINEKIN_DEMO_AUTONOMOUS_STEPS=24 \
MINEKIN_DEMO_AUTONOMOUS_WAIT_SECONDS=420 \
  bash test-orchestrator/runner/demo.sh --autonomous
```

首次候选 `run-46` 因 Launcher pin 尚未同步，在入服前供应链拒止（exit 11）；现已同步并通过 36 项 recipe/Bridge 契约回归。该拒止不是游戏能力失败，不计入成功验证。交互技能还补了“新帧先到、效果稍后到”的有界等待：一次点击后继续观察至确认或原截止，不追加点击；203 项 Core 回归通过。


当前候选新 Bridge 的两次复验：`28677cd3a3784060b87f34218d9b6158`（server `run-47`，24 步）接纳 84 帧、拒收 0，21 步 CONFIRMED，含放置/交互；拾取三次 `COLLECT_APPROACH_STALLED`，最后预算耗尽。`b41b87c69c994c4c95f5879ff0629d84`（server `run-48`，显式 48 步）接纳 164 帧、拒收 0，35 步 CONFIRMED，重新锁定资源未成，随后 `AIM_STALLED` 与关屏失败，按 `NO_FEASIBLE_SKILL` 正常停止。两发 `goal_met=false`、模型调用 0；不能声称 3×3 成功。yaw 拒收在当前候选字节下消失，更多预算仍不替代目标恢复。

后续修复将有界资源回看补到 ±85°，覆盖靠近树干的头顶方向；只有新的客户端准星命中才恢复挖掘，不推断隐藏邻格。陡角回归在旧扫视上失败、新扫视上通过，相关心智/自主循环 108 项通过。显式自主步数现在 1–64，默认 24；循环预算4/48均准确截止。下一条可执行任务仍是当前候选通用 3×3 复验与真实观察下的拾取/放置恢复；真实模型与异常恢复随后继续。


陡角修复后 run `ab02dd30a7a54d72bd9347ed96cd80b1`（会话 `3c0419a66be5410092e4eb8166a552d9`，server `run-49`）接纳203帧、拒收0，45步CONFIRMED。第三次采集在第25–26步CONFIRMED，随后三次木板合成UNKNOWN，最后48步预算截止；正常停止，未完成3×3，模型调用0。客户端日志明确三次都发送 `recipe minecraft:oak_planks` 与 slot0 quick-move。按真实调用缝隙复现并修了两项：拾取先等待已观测的行走朝向再前进；结果槽先等待同一handler内同步材料移入网格，忽略先到的无变化帧，换窗/关窗则停止。不重发配方点击。自主步骤文档现保留执行器原有details，以便后续直接读取库存revision、点击阶段和最新tick。227项相关回归通过；下次真跑使用本次字节，不能以旧run替代。


最新时序修复后 run `acbdd60afe574bebaa21cdbcf9f08ee3`（会话 `c7e8a1c936734b6bb6c3db456b4ce3ff`，server `run-50`）：204帧接纳、0拒收，47步CONFIRMED；四次2×2合成均CONFIRMED，details显示 `recipe_fill+result_quick_move` 与库存revision前进。拾取一次 `COLLECT_AIM_NOT_CONFIRMED` 后库存自然拾入，计划继续；工作台交互sync1已确认，但第三根资源未重新获得，48步截止，goal仍false、model_calls=0。据此修正上一轮过早设置网格的排序：仅当剩余材料已支付、catalog blocker为 `CRAFT_GRID_TOO_SMALL` 时优先use；材料仍欠缺则继续通用采集/回看。新回归在过早设置的代码上红、修复后绿。`tools/summarize_demo_run.py <log>` 可直接输出每步来源/结果/details；不输出配置或模型理由，缺完成文档时退出2。


材料先行复验 run `d5a611ddeec04e13b8d10d37474abef5`（会话 `57a84455299a42488ca19e6ca69e185b`，server `run-51`）：三次采集后的五次2×2合成CONFIRMED，第20步use开窗sync1 CONFIRMED；第21步本地规则立即关窗，随后试做重复工作台而非终产物，三次停在 `clicks=recipe_fill`，48步截止。205帧接纳、0拒收，goalfalse、model_calls0、正常松键停止。根因在 `_reflect` 的关窗优先级：有宽网格可支付当前目标时仍先关窗。真实交接回归“持enabler→use→更晚3×3读数→终产物合成→关窗”在旧代码红；修复优先复用该宽网格的当前目标步骤，完成后仍关窗。另外自然拾入背包的后续同步读数现在可确认拾取，即使转向未完成；换成另一handler时不点击它的slot0。230项相关回归通过，终产物的当前字节真跑仍待执行。


通用3×3首条实际成功（当前代码 `f5b7d52`）：run `55a59985a6f642f79ec9771ba25ee75b`，会话 `48e49512f9a8439181a9834cd9c8f6bd`，server `run-52`。21步全部CONFIRMED，三次采集、五次2×2中间合成、工作台use开窗sync1，以及第21步3×3终产物合成（库存revision1387→1409）均由后续读数确认；`goal_met=true / GOAL_HELD_IN_HAND`，66帧接纳、0拒收、`STOPPED_ON_REQUEST`，释放实读无unconfirmed，退出0。来源为local_reflection、model_calls0，不是LLM成功或sealed evidence。此发成品进入已选槽位使循环在GUI尚开时提前成功，因此补关窗收尾：目标在手且GUI打开时只允许close_screen，循环要在关窗确认后才成功；对应真实循环回归先红后绿。231项相关回归与静态检查通过；下一步为同字节真实模型与GUI收尾复验。


真实模型当前字节复验（main@b13eaba）：run `94b6cc2d7d9a4040b856e023bc7a1bd5`、会话 `3d9e4c6f929a4670a2c04f723ecaeda5`、server run-53。40次真实调用、35步CONFIRMED、489帧接纳/0观察拒收，但goal_met=false、NO_FEASIBLE_SKILL；含local_reflection回退，不是纯模型成功。工作台交互后模型选择挖掘被GUI_CONFLICT拒绝，三次关窗客户端报DEADLINE_EXCEEDED：授权原按48×5秒计算，漏了模型调用等待。新增回归复现240秒不足，修为每步“动作等待+已配置模型超时”；off路径不扩展授权。62项定向测试、ruff/pyright通过；修后真跑尚待。正常STOPPED_ON_REQUEST、input_release_failed=false，无sealed登记。

真实模型复验入口已跟踪，读取.env字面赋值而不执行shell，只把模型配置及所引用密钥传给子进程；本次启用仅对子进程生效。示例：

```powershell
uv run python tools/run_real_model_demo.py --log .tmp/model-demo.log --bash D:/env/Git/bin/bash.exe --steps 48 --cost-cap-micro 10000
```

账本单位与估算费率来自model_access契约，不能将上限直接宣称为供应商实际账单金额。此入口不改配置文件、不打印密钥，普通日志与sealed证据分开。

模型等待期间的观察变化也有独立回归：请求turn_to后GUI在模型返回前打开，旧循环仍执行世界动作；新循环按最新可行集将该步记为INTERRUPTED/DECISION_PRECONDITION_CHANGED并重新规划，不发送已不适用动作、不消耗技能失败重试。仅tick前进不拒绝，物品/位置参数仍由技能实际前提核对。181项心智、闭环、CLI与技能回归通过；授权修复与观察重验待合并后的本地模型复验。

全量回归首次在Windows误用System32/WSL bash，产生116失败，已用Git Bash路径重跑。期间发现候选recipe变更遗漏manifest摘要，现同步且W00与8项fixture边界通过。旧reviewed registry与当前Bridge摘要不一致仍是已知的默认自动入口/历史provenance拒止，未篡改历史记录。摘要工具新增actions_applied/refused、松键结果、模型账本和来源计数，避免把“观察拒收0”误当作“动作拒绝0”；--compact仅显示末5步，省略模型理由与配置。

授权与重验修复后run `dbe851f882104d1f98deae08a6ee6d0f`（会话e35bb68fb262422fa05de0269283741e、server run-54）48次真实调用、47步CONFIRMED、397帧接纳/0拒收，正常松键停止；47步来源model、1步local_reflection，goal_met=false/STEP_BUDGET_SPENT。后半程反复打开、关闭工作台（末次sync17），3×3关窗已CONFIRMED，未完成终产物。针对停滞补模型观察：当前绝对yaw/pitch、GUI状态、显式curated_catalog材料计划和最近6个实际结果；空材料容器的同靶重开在库存内容不变时撤出可行集，材料或靶变化可恢复。两条回归先红后绿，183项相关测试通过；不是新物品脚本，当前目录边界不扩大。新模型路径待真跑。

本机代理造成模型假端点两项失败（原应是断连/超时却报502）：模型适配器现对真实回环地址直连，远端端点保持原代理路径。回环判断改为解析IP，127.example.com等外部域名不再获明文HTTP例外；两条安全回归先红后绿，全部102项模型配置/端点测试通过。静态检查通过，密钥仍不记录、不随重定向转发。

Windows后台脚本测试的两项失败来自Git Bash包装器把自带curl插到PATH最前，导致测试触及真实网络而非curl替身。测试入口现在在shell初始化后重置替身优先级，并优先真实bash解释器以覆盖子脚本；产品脚本不改。4项启动/错误/清理/浏览入口测试通过，ruff/format通过。历史registry与当前候选的构建差异仍单列，未用测试变通隐藏。

模型run-55 `3090f05f8d3545c796dfd691a26738d7`（会话f8c49a33973f402999c0f515f72a2609）48调用、42步CONFIRMED、675帧接纳、正常松键，goal未成；空容器反复开关已停止，但第三原料后的三次oak_planks填充UNKNOWN。检查本地Yarn Minecraft字节码：HandledScreen.removed仅onClosed，正常close另调用ClientPlayerEntity.closeHandledScreen并重置处理器/通知服务端；Bridge原setScreen(null)跳过后者。现按currentScreen.close正常路径关闭1.20.1窗口。Java21 test/build及源/工件边界通过；新jar 0c8adfb7…、source fc0e4850…，candidate与Launcher pin及fixture manifest同步，51项契约/配方测试通过。1.21.4未改，旧sealed/registry不改；新字节游戏复验待做。

后台技能步现在把INTERRUPTED显示为“已中断”，把观察变化、拾取朝向未确认、等待截止、GUI占用等原因加上简洁说明并保留原token；字段称“结果原因”，避免把重新规划当动作失败。5项组件回归及生产构建通过；此前完整232项前端测试、160项恢复/松键/模型回归通过。启动/暂停/恢复仍未交付，本项不代替后台完整交付。

新关闭路径模型复验run `81ccd77af0df4b8ba330f33cb67fdcd8`（会话f0e60c2a22d844cbba9bd8ffe871bdd6、server run-56）20模型调用、17步CONFIRMED，正常停止，goal未成；不是容器修复失败的直接证据：服务端18:03:35明确“Kin was slain by Slime”，随后死亡画面sync0不可关闭，心智错误重试close三次。现死亡观察立即PLAYER_DEAD停止、无模型调用或GUI动作，等待期间死亡也撤出全部可行行为；148项相关回归、静态检查通过。自动复活/避敌仍属于未交付生存范围。

基础合成夹具新增显式难度参数：run_controlled_server --difficulty（默认normal）、runner MINEKIN_DOMAIN_DIFFICULTY、模型复验工具 --difficulty。peaceful仅用于隔离GUI/材料机制，不宣称生存通过；原survival模式、离线loopback、默认normal与权限不变。41项工具/配置与12项runner路由测试、ruff/pyright与bash -n通过；随后用--difficulty peaceful复验当前Bridge。

和平难度本机Docker run-57（非用户远程服，server.properties已核difficulty=peaceful），run `0e18b5d79437461e93fcd56847b5d647`、会话79b6c2debf054092bd21cb57c34f46c8：48真实调用、41步model/7步local_reflection、47步CONFIRMED、673帧/0观察拒收，动作13应用/175拒绝，松键正常，goal=false/STEP_BUDGET_SPENT。模型长时间仅pitch0扫描；第34步本地抬头55°才找到下一块木头，不能把转向确认视为目标进展。现模型summary补可见过的crosshair cell方向与通用俯仰候选（明确当前位置目标未确认，无隐藏读取），仍由模型选择；recent_actions保留目标参数并另报实际执行产物与后续库存。实际产物回归先红后绿，搜索方向和缺坐标回归通过；新模型字节仍待游戏验证。

后台任务预览同步现有工作台能力：原goal_read仍把所有3×3目标拒为CRAFT_GRID_TOO_SMALL，现从同一catalog计入可达网格前提与成本，并把工作台排在更大网格产物之前。木镐预算含9木板及1工作台，未知配方/无可达网格仍具名拒止；不新增配方、不宣称实时完成。回归先红后绿，9项API目标测试、27项任务/配置/身份/停止组件测试及生产构建、ruff/pyright通过。常用页面说明改为用户操作说明，去除授权轮次/内部接线散文。启动/暂停/恢复仍未交付。

目标预览改动后的完整前端回归：232项通过。首轮另有1条适配器断言仍期待旧3×3拒止，现按完整计划/工作台顺序/9木板预算更新后复跑全绿。

方向记忆模型复验run-58 `cdca3cf0185d48629ca2a9157a35b7f9`（会话1d6a9ddb9d8f47c89266a1156c02717d、本机Docker和平，基线4a4fc6f）48真实调用、32步model/16步local_reflection、45CONFIRMED、726帧/0观察拒收，23动作应用/177拒绝，松键正常，goal=false/STEP_BUDGET_SPENT。3次挖掘；第2/3步拾取COLLECT_APPROACH_STALLED、第7步COLLECT_AIM_NOT_CONFIRMED后collect整会话排除，后来新挖落物也无法尝试。现新可见实体ID可恢复拾取预算；同实体移动/重新出现不刷新，generation计入身份，仍有步骤上限。回归先红后绿，另补追踪目标物品最近掉落的水平/垂直距离读数，避免UNKNOWN缺少定位信息；新字节游戏复验待做。

run-59 `93ebaa4b01554a43882da2c0e0fc2a04`（会话3fa51cab34ea4970a4e458e5b1d00a62、本机Docker和平、行为基线751613e/Bridge0c8adfb7）真实模型目标成功：17次调用、14步model/3步local_reflection、17步CONFIRMED、221帧/0观察拒收，GOAL_HELD_IN_HAND，goal=true，正常松键。末段15 use_target打开sync1、16木镐3×3库存2897→2919、17关窗2974 screen=false，后续目标持有检查通过。这是受控场景普通运行记录，不是sealed、不代表全生存或多目标通过。旧run动作字段13/21沿旧口径保留；检查实际IPC发现非ACCEPTED全算refused（包含STARTED/SUCCEEDED），现按全部状态独立计数、refused只算FAILED，摘要工具标注历史口径。IPC真实消息回归先红后绿，27项运行契约、ruff/pyright通过。

受跟踪的真实模型复验工具支持--goal-product/--goal-quantity/--goal-source，沿用原demo参数化目标与同一技能，不增物品动作链；验证命名空间ID及1..64数量，13项工具回归及静态检查通过。用于随后8木板等不同目标验证；当前夹具仅提供oak_log，不宣称可验证任意资源环境。

当前Bridge入服与持键停止新封证、登记、默认自动入口恢复见[current-build-acceptance-2026-10-03.md](current-build-acceptance-2026-10-03.md)。116项相关回归通过，历史封存及1.21.4未变；模型复验工具默认auto-bundle，可显式--bundle-profile覆盖新候选，15项工具测试与静态检查通过。

## 六之二十四、后台受管启动的浏览器活体两发：容器白名单一度为空被拒，按既有工具修复后两发连续入服并 `STOPPED_ON_REQUEST`（2026-10-03，job `ce7c970bf30d461eaa96862488bca0e9`（会话 `31e0de496ec442a98b34fead584383bd`）与 job `87d2fac07c4047478f327502f9106732`（会话 `bad2954f5b784a29815faad57295ae90`），容器 `minekin-server-config-20261003`，卷 `minekin-local-demo2`，server run 目录 `run-71`）

这一发对应执行计划 `C-SERVER-CONFIG-AND-SAFE-START-008` 的后半：后台受管启动（`gateway/session_jobs.py` 持有的一次受监督启动）在浏览器→Vite 代理→Docker Gateway→容器内受控 1.20.1 的链路上收口。环境：受控服务器按既有工具重启——`MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar MINEKIN_RUNNER_DATA=minekin-local-demo2 MINEKIN_RUNNER_PUBLISH=8789 MINEKIN_RUNNER_DETACH=1 MINEKIN_RUNNER_NAME=minekin-server-config-20261003 bash test-orchestrator/runner/run.sh server --version 1.20.1 --accept-eula --keep-running --enable-status --difficulty peaceful --allow-player Kin`；Gateway 起在同一容器内 8789（`xvfb-run -a python -m gateway.server --data-root /data --kin kin-3x3-fresh-20261002 --host 0.0.0.0 --port 8789`），宿主只发布 `127.0.0.1:8789`；e2e 入口在 dashboard 目录先 `pnpm build`，再 `MINEKIN_GATEWAY_TARGET=http://127.0.0.1:8789 E2E_SESSION_START_LIVE=1 pnpm exec playwright test e2e/session-start-live.spec.ts`。

1. **两发都是真实入服读数**：e2e 先在直连读数上等到 `runtimeState=running`、`world.joined=true`、`serverLink=connected`，并等页面自己显示「已入服/会话进入可玩」后才截图（`dashboard/test-results/session-start-local.png`），再从会话面板显式确认停止。服务端 `server.log`（run-71）逐字：`[08:27:13] Kin joined the game` / `[08:27:15] Kin lost connection: Disconnected` 与 `[08:34:27] Kin joined the game` / `[08:34:35] Kin lost connection: Disconnected`。
2. **收尾读数**：两份作业记录（`/data/kin/kin-3x3-fresh-20261002/run/dashboard-jobs/<jobId>.json` 与只读端点 `GET /api/v1/dashboard/session/job`）均为 `phase=ended · reason="" · outcome=STOPPED_ON_REQUEST · inputReleaseFailed=false · bridgeLostReason="" · installed=0 · total=3639`（store 全复用、无下载）；两发的 stop receipt 都是 `release=NOTHING_HELD`（`stop-requests/<session>-generation-1-pid-299/844.receipt.json`）——观察模式从未持键，这是一条真读数而不是「已确认松键」的替代：持键场景的 `released/unconfirmed` 仍以第六节各发为准。
3. **首提失败如实保留，修复不是放宽判据**：第一发（同一个 e2e）在 run-70 上被服务器拒止——`run-70/server.log:54-55` 逐字 `Disconnecting …name=Kin… You are not white-listed on this server!`，因为该容器起服务器时没带 `--allow-player Kin`（`run-70/whitelist.json` 为 `[]`）。修法是用既有工具重启服务器并显式 `--allow-player Kin`（`run-71/whitelist.json` 含 `Kin`/`8f40376b-c23f-3ef1-b553-5564eea75639`），e2e 字节随后两发连续通过；判据、1.20.1 登记、封存字节一字节未动。
4. **边界**：两发都是观察模式（`autonomousSteps=0`，不调用模型、不持输入）、单 Kin、loopback、普通运行记录（不是 sealed evidence）。受管路径的取消（preparing/supervising）、时限到期、客户端崩溃/被杀的收尾映射目前只有单测覆盖（`tests/unit/test_gateway_session_jobs.py`、`tests/unit/test_session_supervision.py`），活体读数仍缺，列为下一卡 `C-MANAGED-START-CANCEL-TIMEOUT-RECOVERY-009`；暂停/恢复仍为具名边界。门：全量 `3675 passed, 2 skipped`、ruff check/format 0、全仓 pyright 0、四仓库检查与 `git diff --check` 0、前端 240 项与生产构建通过。

## 受管会话生命周期复验

跟踪工具仅接受显式本地夹具，需已有空闲 Gateway、已保存 127.0.0.1:25566、匹配客户端缓存及允许 Kin 的受控服务器。运行：

```powershell
uv run python tools/verify_managed_session_lifecycle.py --container minekin-server-config-20261003 --kin kin-3x3-fresh-20261002 --restart-gateway --output .tmp/managed-lifecycle.json
```

工具顺序验证准备取消、真实入服后的时限收尾、该会话客户端被杀，以及可选的精确 Gateway 进程丢失。`--restart-gateway --only-restart` 可单独复验恢复；它只读观察中断作业，不自动重放，必要时显式停止后有界等待空闲。结果写普通 JSON；观察模式不持租约，不证明持键释放。崩溃注入使用 Linux pidfd 与该会话身份复核，不适用于用户远程服务器或任意进程。

同一工具加 `--only-held-stop`（不与重启选项组合）可单独验证 CLI 通用移动控制在取得非空租约后由后台停止。它核对单一新 run、停止前无释放、回执 released/无 unconfirmed、账本 had_lease=true 与 STOPPED_ON_REQUEST、进程退出和后台 idle。此形态不调用模型，不代替后台自主受管启动或断连恢复验收。

后台自主恢复的受控复验（只接受本地空闲且没有持久 operator-config 的该夹具，不替换用户设置）：

```powershell
uv run python -m tools.verify_managed_autonomous_recovery --container minekin-server-config-20261003 --kin kin-3x3-fresh-20261002 --output .tmp/managed-autonomous-recovery.json
```

它使用无密钥的回环测试端点调用 turn_to，分别验证后台取消非空租约、该会话客户端丢失、空闲收尾，然后恢复原 Gateway 环境配置。写入阶段报告，读取不重放；端点仅测试控制路径，不是真实模型能力证据。SIGKILL 后释放发送未报错不等于 Bridge 确认，仍存活客户端 watchdog 另验。

2026-10-04 HUD 观察实现：当前Core对已接纳的玩家视角观察每100游戏tick记录 PlayerStateObserved（health/max_health/food、tick、generation）；后台输出当前运行 health/food 与事件时间，10秒过期，不回显额外payload。旧运行、已收尾或无法确认存活的客户端不当成当前身体；无输入的观察模式亦能记录，proto/Bridge未改。129项定向回归与类型/静态检查通过；当前实现的真实游戏显示待复验。食用 run-72 中 apple减少而food下降不能过确认；先同步夹具饥饿效果结束与动作开始，再复验，完整生存未交付。

2026-10-04 饥饿夹具准备：受控服务器改为先给 Hunger 并查询 foodLevel，读到 food≤6 后显式清除；只在收到该玩家 Hunger 清除回执后给三个苹果，收到给物回执才原子写入该 server run 的 meal-ready.json。整个准备共享60秒期限；和平难度具名拒绝，避免自然恢复混入食用确认。标记是测试准备状态，不进入模型观察、不代表 consume 成功。动作启动与该标记及新鲜玩家观察的同步仍待接入；run-72 的 UNKNOWN 保留，当前未新增真实进食成功证据。

2026-10-04 准备屏障接线：HUNGRY_KIN 入口先运行 tools/prepare_hungry_kin.py，无输入观察会话沿原来的入服与 Bridge 观察路径取得准备完成之后的新鲜 health>0/food≤6 读数，再停止该自有客户端；正式动作会话另起，日志基线刷新。仅接受新的编号 server run、匹配的回环离线设置，拒绝未知启动参数、旧标记和并发客户端；清理验证 Linux 子进程归属，收尾核对无 InputLeaseGranted、STOPPED_ON_REQUEST 和空闲。准备标记不交给模型，库存/瞄准前提仍由正式 consume 行为检查。

本地 run-73 实际准备成功：观察 run f08ba76a953d4e5290a4a35ab3f1ced6，玩家读数 health=20、food=20/tick840→food=5/tick942；该玩家 Hunger 清除和三个苹果给物回执后写入标记，新读数晚于标记。停止 nothing_held=[168]、unconfirmed=[]、Core退出0、账本 STOPPED_ON_REQUEST，无输入租约事件。随后正式动作 run e664c909951f4bfe9fa3c1087e246125 仅记录启动，因宿主可用内存降至约660MB停止容器，未取得进食结果，harness退出143；不算当前进食或死亡恢复通过，不算模型验证或封存证据。读回材料为 .tmp/hunger-ready-evidence-20261004.json；原始准备记录仍在持久卷 server-runs/run-73。

资源停止后的环境：旧测试容器带 --rm，停止后自动移除，minekin-local-demo2 持久卷保留。已重建同名 minekin-server-config-20261003 为 created 状态，保持原镜像/卷/和平模式及仅127.0.0.1:8789端口，未重新启动JVM或后台。内存恢复后可 docker start minekin-server-config-20261003，确认服务器 ready 后再启动一次后台：docker exec -d minekin-server-config-20261003 xvfb-run -a python -m gateway.server --data-root /data --kin kin-3x3-fresh-20261002 --host 0.0.0.0 --port 8789。当前入口暂不可访问，正式进食复验仍待资源允许。

2026-10-04 生存中断收口：自主循环在模型返回后复核当前身体安全需求、连接代际与观察可用性；安全需求升档时丢弃旧决定并以最新读数重规划，普通推进或改善不无端作废。死亡优先于目标完成/步数预算，记录步骤期间新增的死亡也会中断运行；已死亡时库存不算目标持有，死亡不占技能失败重试额度。通用技能死亡中断/取消会尝试对应持键停止，发送失败保留死亡原因和 release_send_failed，不能视为 Bridge 确认。PlayerStateObserved 对死亡及恢复存活立即采样，常态保持100tick节流。单测使用可控模型 provider 和经观察门的消息，尚无当前字节的真实模型/死亡恢复游戏证明；自动复活和死亡后继续生存仍未接入。观察门另保留已准入 live→dead 转变计数及最近死亡 tick（不保存帧队列，不计拒绝/重复帧）；自主决定及 perform_skill 执行范围比较起始计数，死亡后更新的存活帧不能掩盖中断，ContextVar 执行范围退出后恢复。既往死亡不阻止从当前存活状态开始的新动作，恢复存活帧不是自动重生已实现的证据。相关观察完整性/心智/自主循环/HUD/配方运行时/会话监督/后台读模型/通用技能回归424项通过，owned代码ruff和pyright通过；光标存入测试改用随点击的读数回执，避免独立定时器跳过中间观察，保留三次点击断言。


2026-10-04 重生观察前提：1.20.1 的 InitialObservation/WorldObservation 新增可选 SelfState.respawn_available。只读取当前 DeathScreen 中启用、可见且翻译键为 deathScreen.respawn 的按钮；disabled、隐藏、旁观、退出、字面标签及存活身体均不会给出可用。旧 Bridge 未读该字段时 Core 保留 None，不当 False 或 True；存活且可用的矛盾帧经完整性门拒绝。未接入重生输入、模型选择重生或死亡后继续，按钮可用读数不是重生成功。

共享 schema 已重新构建两根 Bridge，candidate recipe/Launcher jar pin/fixture manifest 更新；1.21.4 不读取新字段，保持未知。历史 reviewed-tested-bundles.json 和封存材料未改，新候选不能由旧 run 晋级：自动 tested 入口会拒绝构建身份不匹配，当前新构建须走显式 candidate profile；恢复 automatic tested 路径需要新构建实际运行/封存及独立复判后登记。467项相关 Python 回归、两根 Gradle build/test 与工件边界通过；重生按钮两项 Java 用例使用实际 DeathScreen/ButtonWidget，但不是真实客户端运行。Linux交叉构建与新游戏验收仍待完成。下一步接入独立协商的重生动作，复核当前按钮前提，只以后续同代际存活观察确认结果，未知不重发。


自主循环的终止回答也重验身体：HOLD/BLOCKED 等非动作回答在模型等待后重新 observe，期间死亡（含已恢复存活）优先落 PLAYER_DEAD，观察丢失落 NO_LATEST_OBSERVATION，世界代际变化落 DECISION_PRECONDITION_CHANGED/WORLD_GENERATION_CHANGED；没有发送动作或虚构步骤。当前观察缺失时 goal_met 不沿用旧库存结论。四项回归先红后绿，相关心智/自主循环/公开配方运行时175项通过；这是单测验证，重生动作与新构建活体验收仍待完成。


2026-10-04 重生动作与候选引脚续期：`respawn` 成为独立协商的通用技能——proto 新增 `RespawnInput`（action_id/lease_id/generation/deadline 四边界），能力名 `control.respawn.v1`；Bridge 侧发第一条命令前复核当前 DeathScreen 上启用、可见且翻译键为 `deathScreen.respawn` 的原版按钮并只调用其回调一次（disabled/隐藏/旁观/字面标签/存活身体都具名拒止）。心侧：死亡且按钮可用时可行集收窄为 `("respawn",)` 且选择器优先；技能只认「同代际且存活」的更晚帧为 CONFIRMED，UNKNOWN 不重发；自主循环在按钮被原版短暂禁用时按观察等待（≤2s）等新帧，重生未确认即具名停跑（`RESPAWN_NOT_CONFIRMED`），确认后以新生命继续；死亡中断/取消出口沿用同一具名松键。两根 Bridge 为输入消息二次重建（Windows JDK 21.0.12.1+1-LTS-4，每根连续两次同字节 `--rerun-tasks`）：1.21.4 `cf89f3ad…`/1,413,072B、1.20.1 `ea5d07b8…`/1,453,863B（按 buf canonical 的 proto 拼写重拼一次，拼写同批修正）；candidate recipe、Launcher jar pin、fixture manifest、CORE-001 输入钉与 Hello proof 常量随之前移。历史 reviewed-tested-bundles.json 与封存材料一字未动，新候选仍须实际运行、封存、独立复判后才能登记。
同批修复主干上的 CI 红（`4418e84`）：根因是上一轮候选引脚前移后 CORE-001 输入钉滞留，以及约 18 项组合测试仍把「candidate fixture == reviewed registry」当同一物；修复为输入钉随 fixture 前移、证明常量随计划前移，组合测试改经 `tests/launcher_support.py` 从当前 fixture 派生「凭证当下字节」的合成注册表（明示非证据、不回写历史），历史注册表拒收移动后候选的读数保留在 provenance 测试（`test_historical_tested_entry_cannot_promote_a_new_candidate_build`）。
门：本机全量 `3982 passed, 2 skipped`、不带参数的 `uv run pyright` 全仓 0 errors、ruff 0/0、boundaries/case-assertions(151)/fixture-digests/workflow-pins 全绿、两个 Gradle 根 `check --rerun-tasks` 与工件边界绿、`git diff --check` 干净。**未证按实**：死亡→重生→继续的活体读数未取（本机内存守卫与放行窗口未到）；Linux 交叉构建与本构建的游戏验收未跑；重生按钮/输入两格是单测与合成帧，不是真实客户端运行。

## 六之二十五、通用食用在活体上的三臂收口；同发是新候选 Bridge 字节的第一发活体（2026-10-05，run `65cd059e47f34214be9d4eccb7fcb65c`，server run 目录 `run-75`，卷 `minekin-local-demo2`，kin `kin-3x3-fresh-20261002`）

命令（逐字）：

```
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar MINEKIN_DOMAIN_HUNGRY_KIN=1 \
MINEKIN_DEMO_SKILL_PLAN=/src/examples/skill-plan-eat.json \
MINEKIN_DEMO_BUNDLE_PROFILE=/src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json \
MINEKIN_DEMO_VOLUME=minekin-local-demo2 MINEKIN_DEMO_KIN=kin-3x3-fresh-20261002 \
  bash test-orchestrator/runner/demo.sh --skills
```

**形状与三臂读数。** 准备屏障先跑（只观察会话、`MINEKIN_MODEL_PROVIDER=off`；逐字 `Hungry fixture and fresh player HUD ready; observation-only session stopped`），动作会话另起并到 `playable`。计划两步：`turn_to` CONFIRMED（`pre_tick 1323` → `post_tick 1334`）；`consume_item` CONFIRMED，`details` 逐字 `item_id "minecraft:apple"`、`item_before "3" → item_after "2"`、`food_before "5" → food_after "9"`、`health_before "20.0" → health_after "20.0"`、`newest_checked_tick "1378"`。停止回执逐字 `{"asked": [458], "released": [458], "nothing_held": [], "unconfirmed": [], "terminated": [458], "left_alone": [], "unresolved": []}`；run 文档 `outcome: STOPPED_ON_REQUEST`、`session_state: STOPPED`、`input_release_failed: false`、`input_refusal: ""`、`world_observations: {"admitted": 10, "refused": 0, "stale_tick_dropped": 0, "newest_admitted_tick": 1378}`。`client_exit_code: 143` 是 SIGTERM 收尾的形状（前档已登记），不是失败。三臂齐：`food` 升（5→9，恰为苹果的 4 点营养）、物品减（3→2）、按键确认收回（`released [458]` 且 `unconfirmed []`）。

**新候选字节的入口侧，按实登记。** 本发之前的一次同形状尝试（server run 目录 `run-74`）停在"准备观察者退出"：其 `meal-observer.stderr` 逐字 `{"category": "SUPPLY_CHAIN", "component": "launcher.provision", "operation": "fetch", "message": "recipe tests/fixtures/runtime-input/bundle-candidate-1.20.1.json digests to 7a4ee250…, not the reviewed b82d5e35…", "retryability": "OPERATOR_ACTION"}` —— 默认入口（Reviewed registry + `--auto-bundle`）对移动后的候选 recipe 如实拒止，这是"候选≠已审"的设计在生效；显式 candidate profile（`MINEKIN_DEMO_BUNDLE_PROFILE`）是"字节已移动、封存未续"的既定路径，本发即经它全链跑通（首条 `workspace:bridge-1201` 的候选 jar 与 `bridge-1201/build/libs/minekin-bridge-1201-0.0.0.jar` 逐字节相同：`ea5d07b8…`/1,453,863B）。

**不声明。** 这是普通运行记录，不是 sealed evidence；registry/封存/晋级一字节未动；食用技能被世界读数确认了一次，不代表完整生存；死亡→重生→继续的活体读数本发不含。

**同日附带的一发自主链读数（run `ec5b727cd86941ffa74f03942219a9f1`，server run 目录 `run-76`）**：`--autonomous` 带常驻目标 `minecraft:wooden_pickaxe`（来源 `minecraft:oak_log`）在候选字节上走满 12 步、**12/12 CONFIRMED**（break→collect→craft 木板→关屏→craft 木棍→关屏→再砍→再拾→craft 木板→关屏→craft `crafting_table`→关屏），`decision_source: local_reflection`、`model_calls: 0`、`goal_met: false`、`stop_reason: STEP_BUDGET_SPENT`、`outcome: STOPPED_ON_REQUEST`、`released: [196]` 且 `unconfirmed: []`。它证明的是"候选字节上通用链不退化、并首次把 enabler（工作台）合成进包"，**不是**目标达成：3×3 的放置→开窗→合成尚未走到。同发按 `MINEKIN_DEMO_KILL_AFTER_SECONDS=30` 安排了死亡，但循环自身在约 23 秒即收口、harness 随即停会话，**死亡没有进入循环的任何一帧读数** ⇒ 死亡夹具的第一发无效，改为 12 秒重跑（读数另记）。

**同日第三段：死亡→重生→继续的活体读数、它当场逼出的控制频道缺陷（已修），与公开配方归档的受控 demo 首活体（runs `4ed8b9e7…`/`run-77`、`a4c6d314…`/`run-79`、`71c9215b…`/`run-80`、`b970b145…`/`run-81`、`c6ee8ccab0…`/`run-82；`ec5b727c…`/`run-76` 的 30 秒死亡夹具落空那一发见上一段）。**

一、**缺陷与修复（先记全）。** run-77 是 12 秒死亡夹具的第一发：第 7 步 `break_seen_block` 在 tick 785 按 `INTERRUPTED / PLAYER_DEAD` 中断（死亡中断第一次在活体上读到），心随后按"死亡且按钮可用"选出 `respawn`；Bridge 读到那条 `RespawnInput` 帧的同一秒 fail-closed——客户端日志关于它的**唯一**字节是 `[minekin-bridge-ipc/ERROR]: bridge is failing closed (BRIDGE_FAULT); the client will be stopped by its next tick`，随后 `bridge is cancelling the client's connection (screen matches: false)`，服务端 `19:30:39 was killed → 19:30:41 lost connection`，Core 落 `outcome: BRIDGE_LOST`、`input_release_failed: true`（`{"asked": [179], "released": [], "unconfirmed": [179]}`）、`session exited 14`。逐层排除"事件写出错 / 心跳超时 / 能力未协商"（后两者会带名拒止或在日志留字）之后，在代码里定位根因：`BridgeIpcWorker.handshake()` 的控制频道 `EnvelopeGate` 允许名单**漏了 `RESPAWN_INPUT_TYPE`**——心跳循环有它的分派分支、协商有 `control.respawn.v1`、`validateRespawn` 与其 Java 用例也都在，唯独 `allowedMessageTypes` 没被告诉；于是 `EnvelopeGate.validate` 在分支之前抛 `IllegalArgumentException("IPC envelope violates the negotiated connection")`，被 `run()` 的 catch 折成默认类别 `BRIDGE_FAULT`，而那条 catch 不打异常，日志因此只剩类别名。修复：名单提为 `controlEnvelopeTypes()` 并补上该项；`BridgeIpcWorkerValidationTest` 新增 `everyInputTypeTheControlLoopDispatchesIsAllowedOnTheControlChannel`（先红后绿：抽掉那一行即按名报红）；同批补三处"没有字"的日志——`run()` 与 `eventWriterLoop` 的 catch 在 fail-closed 前打出异常本身，`applyRespawn` 照其他动作补 `bridge applied respawn <id> (visible button)` 与两条 `bridge refused respawn …`。Bridge 为这些字节重建（Windows JDK 21.0.12.1+1-LTS-4、两次同字节 `remapJar --rerun-tasks`：**`d06672e4…`/1,454,062B**、source tree `3ac2f8b5…`），candidate recipe 与 manifest 随之前移；Reviewed registry 与封存材料一字未动（run-74 那句 `SUPPLY_CHAIN … digests to 7a4ee250…, not the reviewed b82d5e35…` 是"候选≠已审"的设计在生效，候选走显式 profile）。**修复后的全部活体读数都在这一组字节上。**

二、**重生那两发现在活了。** 首发 run `a4c6d31480784ed38c5943ada006ff54`（session `aac052d226404b038b5eb5a7c459a28b`，server run 目录 `run-79`，12 步、`confirmed: 8`）：第 7 步 `break_seen_block` → `INTERRUPTED / PLAYER_DEAD`（`result_observation_ref tick=810`）；第 8 步 `respawn`（observation `tick=821`，"use the visible respawn button"）→ **CONFIRMED**（`result_observation_ref tick=832`，**晚 11 tick 的同代际存活帧**）；第 9–11 步对死亡掉落的木棍三次 `collect_dropped` → `UNKNOWN / COLLECT_AIM_NOT_CONFIRMED`（具名、有界，随后进 `excluded_skills`）；第 12 步 `turn_to` CONFIRMED；`stop_reason: STEP_BUDGET_SPENT`、`goal_met: false`、停止回执 `released: [185]` 且 `unconfirmed: []`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`、`bridge_lost_reason: ""`。服务端逐字 `19:49:21 joined the game → 19:49:33 was killed → 19:49:54 lost connection: Disconnected`——死后客户端仍在世界 21 秒，重生与继续动作发生在这段里。第二发 run `c6ee8ccab0a54fce92693127756bee4d`（session `7a63ff10567c47e9a181facfbaa1e437`，server run 目录 `run-82`）：死亡这次落在合成中（第 5 步 `craft_take_result`(stick) → `INTERRUPTED / PLAYER_DEAD`），第 6 步 `respawn` **CONFIRMED**，第 7 步把死亡掉落的木板 `collect_dropped` **CONFIRMED** 捡回、第 8 步接着把木棍合成完（CONFIRMED）、第 9 步关屏，第 10–12 步又回到 `COLLECT_AIM_NOT_CONFIRMED` 的拾取路；`released: [190]` 且 `unconfirmed: []`、`input_release_failed: false`、`bridge_lost_reason: ""`。同一发客户端日志里读到新加的那行：`[20:07:34] bridge applied respawn e226306244b34ca0922fc1b63fee78dc (visible button)` ⇒ 重生输入的"应用"从此在客户端侧有字。**死亡→重生→继续（含捡回掉落物再继续）在真实游戏里各有一段读数，且重生判据（更晚的同代际存活帧）复现两次。**

三、**公开配方归档在受控 demo 里的首两发活体**（`MINEKIN_RECIPE_ARCHIVE=.tmp/mc-1.20.1-server.jar`、`MINEKIN_RECIPE_ARCHIVE_SHA256=3af73a9dc5a102e38147946360dd27d4d70bae7055bf91cf2151cd5d121b79e0`；run `71c9215b…`/`run-80` 20 步与 run `b970b145…`/`run-81` 30 步）：两发 `20/20`、`30/30` 全 CONFIRMED，`outcome: STOPPED_ON_REQUEST`、`released: [193]`/`[185]` 且 `unconfirmed: []`。心侧摘要逐字 `public_recipe_knowledge: {"source": "PUBLIC_VERSION_ARCHIVE", "archive_sha256": "3af73a9d…", "expected_digest_matched": true, "recipe_count": 822, "multi_stage_planner": "stepwise", "live_confirmed": false, …}` ⇒ 归档路径在受控 demo 里真实接通，10-04 那格"受控 demo 带着归档的一次真实 run 未跑"就此收口。两发都走到从未在活体上出现过的一格：`select_hotbar(crafting_table, slot 6)` → `turn_to` → **`use_target` CONFIRMED**（details `held_item_id "minecraft:crafting_table"`、`pre_sync_id "" → newest_sync_id "1"`）——工作台被立起，且紧随的 `close_screen` details 逐字带 `pre_screen_id "minecraft:crafting"`、`pre_sync_id "1"` ⇒ **3×3 工作台屏真的开了**。**"放置"第一次以 CONFIRMED 收口**——09-30 起挂着的那面墙（2×2 装不下、放置三连 UNKNOWN、单根原木不足）在这里让路。**未收口的是钳住它的最后一段**：两发的袋存都差 1 块木板才付得起镐（8 板 − 2 木棍 − 4 台子 = 2 < 3），于是按设计关屏、回去重瞄资源块采集——run-80 在第 7–10 步转 4 次后重新咬住树干（第 11/12 步又砍又拾），run-81 在第 24–30 步连转 7 次没能重新咬住（每次 `turn_to` 都 CONFIRMED、没有报错），预算耗尽。**三个具名后续**：①一场 run 的材料预算要够整条链（木镐 ≈ 3 根原木起）；②树干采尽后的目标重获在若干次转身内不一定成功（10-02 的"一次回身重瞄"护栏不覆盖这种连续重瞄）；③宽屏那一笔合成（`_reflect` 里"屏够宽且这一步付得起就 `craft_take_result`"的分支）尚未在活体上被行使——三点都不是接口缺失。

**不声明**：以上全是普通运行记录，不是 sealed；候选字节尚未重新封存/登记，registry 与晋级不动。

**同日第四段：`S3-WIDE-GRID-CRAFT-CLOSURE-001` 的两发 45 步矩阵，与"最后一笔宽屏合成"的字节级根因（runs `a7c2ffd419144120a9c36fd6f279df87`/`run-83`、`b35a41fcdfd0478e91a9c0654324581f`/`run-84`）。**

两发同形状（`MINEKIN_RECIPE_ARCHIVE` + candidate profile + `MINEKIN_DEMO_AUTONOMOUS_STEPS=45`）：`44/45`、`45/45` CONFIRMED、`STEP_BUDGET_SPENT`、`released: [190]`/`[202]` 且 `unconfirmed: []`、`bridge_lost_reason: ""`。两发都走到 `select_hotbar(crafting_table, slot 6)` → `turn_to` → **`use_target` CONFIRMED**（`held_item_id "minecraft:crafting_table"`、`newest_sync_id "1"`）立起工作台，`close_screen` 的 details 逐字带 `pre_screen_id "minecraft:crafting"`、`pre_sync_id "1"` ⇒ 3×3 屏开着；run-83 的盲扫还在第 29 步找回第 3 根原木（break CONFIRMED）。**但宽屏上的那一笔合成从未被行使**：每次开窗后都被 `close_screen` 收掉——那两发的读数上镐都还差 1 板（关窗去采集是对的），而采回缺料后**心重造了第二张台子**（run-83 第 33 步、run-84 第 25 步，各 −4 板），12 板的供给因此差 1 板耗尽。两处原因分开登记：立桌过早那一格已修（`_reflect` 的立桌选择现在与 use 键同一道 `CRAFT_GRID_TOO_SMALL` 门，`test_local_setup_leaves_an_unselected_table_in_the_bag_until_the_debt_is_paid` 先红后绿）；**结构性的那一格在桥上**——`bridge-1201` 从不填 `craftable_recipe_ids`（`WorldActions.guiScreen` 只设 screen_id/sync_id），而公开知识在屏开时只认 recipe book 点名的配方（`public_craft_knowledge.available` 的 book 过滤、`refusal_for` 的 `GUI_RECIPE_UNKNOWN`）⇒ 空册之下，开着的 3×3 窗里不可能被提供任何合成，"在开着的窗里点击"这条设计路径在当前桥上按构造不可达。下一步：给 bridge-1201 补 recipe book 上报（按旧例先 `javap` 量 yarn 1.20.1 的形状）、重建 + 两发同字节 + pins 随移，再做活体。

**同日第五段（承接上段）：recipe book 上报落桥后，run-85（run `939fac49e2b94da2820b1475ca705af9`）把最后一环收窄成"表经济"一条规则。** 该发 44/45 CONFIRMED、`STEP_BUDGET_SPENT`、`released: [186]` 且 `unconfirmed: []`；序列与 83/84 同形：造台（11）→立桌（13）→开窗（19，sync 1）→因付不起镐关窗（20）→采回第 3 根原木（23–25）→补木板（26）→**重造第二张台子（28）**→再开窗（37，sync 2）→再关（38）→重瞄耗尽（39–45）。算术收口：3 根原木 12 板，一条链只允许一张台子（2 棍 + 4 台 + 3 镐 = 9，余 3），这一发花了两张 ⇒ 差 1 板。具名规则：**立桌/造桌必须为成品预留成本**（台子在袋中则无须预留）——第三段已收的立桌门按这条扩展即可。bridge-1201 的 `CraftableRecipeReader`（`d037364`，重建 `38acc035…`/1,455,903B、source `8e4993ff…`）在这一发里只是搭载（无"付得起的开窗"），它的真验收在规则落地后的下一次活体。

**同日第六段：预留规则落地（`a753ae5`）后，run-86 把最后一层算术收窄。** run `5e63513335dc4c98983e6af1ce262530`（`run-86`，45 步）：44/45 CONFIRMED、`STEP_BUDGET_SPENT`、`released: [195]` 且 `unconfirmed: []`；两轮采木（1–12 步）之后**表与镐一次都没被造**，13–45 步全在重瞄/盲扫（30–31 步还补采了第 3 根原木）。离线复现（真实归档 + 真实代码）：`{planks6, sticks4}` 与 `{planks6, sticks4, log1}` 都被判 `CRAFT_MATERIALS_MISSING`——预留判的是"扣掉台子后 2 < 3 板"，却不知道袋子里的**原木能先解成木板**；而 `{planks2, sticks4, log1}` 会正确返回"木板那一笔"。正确规则下一层：**在扣掉 enabler 成本后的库存上重算计划、取第一个可跑步骤**——宽格成品自己 → 造/立 enabler；先序中间步（如 log→planks）→ 先做它；没有步骤 → 去采集（已持有分支同理）。`{planks6,sticks4,log1}` 沿"先合木板(10)→造台→开窗→3×3 合成"正好闭合（10−4−3=3，木棍 4≥2）。

**同日第七段：木镐第一次在活体上被造了出来——立桌→开窗→3×3 合成在同一个 run 里 CONFIRMED，目标达成（`GOAL_HELD_IN_HAND`）。** run `c50217d9ba2e4f1c85ff27c5c1b8e382`（`run-88`，session `84f092b864dd4da9bc82fcdce41a0b31`，45 步预算用 34 步）：`goal_met: true`、`stop_reason: GOAL_HELD_IN_HAND`、`confirmed 30/34`、`outcome: STOPPED_ON_REQUEST`、`released: [194]` 且 `unconfirmed: []`、`bridge_lost_reason: ""`。链路逐段：三根原木分三段采齐（第 5–6、16–18 步的**距离阶梯重瞄各 2–3 个探针就重新咬住树干**，第 13/20 步的掉落也收进袋），木板×3、木棍，**造台（23）→ `select_hotbar`（25）→ 六步找位（26–31）→ `use_target` 立起并开窗（32，`pre_sync_id "" → newest_sync_id "1"`）→ `craft_take_result`（33）逐字 `craft minecraft:wooden_pickaxe from public v…` CONFIRMED（`pre_inventory_revision 1980 → newest 2002`、`clicks: recipe_fill+result_quick_move`）→ `close_screen`（34，`pre_screen_id "minecraft:crafting"`）**。客户端日志同一 action id 逐字：`[22:55:17] bridge clicked recipe minecraft:wooden_pickaxe (craftAll=false) in b199a904c9184601a9eff1fe5868073a`。`public_recipe_knowledge` 逐字 `PUBLIC_VERSION_ARCHIVE / expected_digest_matched: true / game_version: "1.20.1"`；`decision_source: local_reflection`、`model_calls: 0`。
**这一发是三处修复同发的第一次验收**："表经济"预留、扣掉台子成本后的重算计划与首个可跑步、以及距离阶梯重瞄；也是候选 Bridge 字节（`38acc035…`）上 recipe-book 上报在"付得起的开窗"里被真实消费的第一发——第 33 步的配方点击只能在册子里点名它时发生。
**不声明**：普通运行记录、不是 sealed；模型未参与（`model_calls: 0`，本地规则链条）；候选字节未重新封存/登记；拾取仍有 `COLLECT_AIM_NOT_CONFIRMED` 散布（第 2–4、20 步各一次，随后都收住）。

**同日第八段：真实模型在现行架构上跑通两个目标（run-89 的夜间史莱姆死亡循环让路，run-90 木镐、run-91 木棍各达成）。** 三发都用操作者既有端点（`openai_compatible` @ 配置的 base/model、候选 profile、`MINEKIN_RECIPE_ARCHIVE` 绑定）；密钥只按"变量名"转发，值不进仓库、日志与提交。
- **run `5ecd0b0cfabc467599cf5bdf821eeee1`（run-89，48 步）**：模型全程参与——`model_calls: 48`、`model_spent_micro: 406`、`model_refusal: TIMEOUT`（8s 超时若干，逐次落回本地并如实记录）、`model_cap_refusals: 0`；模型亲手选择的步骤理由逐字可读（"Inventory is empty and an oak log is dropped…"、"The Kin is dead with respawn available…"）。**但受控世界在游戏内夜间刷出史莱姆**：服务端与客户端日志各有 **9 次逐字 `Kin was slain by Slime`**（23:33:07 → 23:36:21），心侧没有反击/逃跑能力，模型每次都正确选了 `respawn`（客户端 9 次 `bridge applied respawn … (visible button)`——run-88 修好的重生路径在真实条件下反复被适用），预算耗尽在死亡循环里（`goal_met: false`、`STEP_BUDGET_SPENT`、干净收尾）。**这是危险处理缺口的第一枚活体读数（阶段 D 入口），不是模型接线失败**：`decision_source: model` 整体成立、每步来源在文档里可辨。
- **run `d536470da8ac4dce922d7eda38452669`（run-90，29 步，peaceful 重跑）**：**`goal_met: true`、`stop_reason: GOAL_HELD_IN_HAND`、`confirmed 28/29`、`decision_source: model`、`model_calls: 29`、`model_spent_micro: 174`、`model_refusal: ""`、`model_cap_refusals: 0`**。模型亲手选择并逐字写出理由的关键步：9 `break_seen_block`（"The crosshair is already on an oak log…"）、10 `collect_dropped`、**15 `craft_take_result`（"Craft the missing crafting table so the 3x3 wooden pickaxe…"）**、**27 `use_target`（"Place the held crafting table on the aimed grass blo[ck]"）**、**28 `craft_take_result`（"The crafting table screen is open with a 3x3 grid…"——在开着的 3×3 窗里）**、29 `close_screen`（"The wooden pickaxe is already crafted and held…"）；其余步骤为同一预算内的本地兜底。**这是"真实模型接收结构化观察→选技能带完整参数→世界读数确认→达成目标"的第一枚完整读数（木镐目标）。**
- **run `4a3bbe7426234092bc8fa4b74803bfe0`（run-91，6 步，第二目标 `hold_stick ×4`）**：**`goal_met: true`、`GOAL_HELD_IN_HAND`、`confirmed 6/6`、`decision_source: model`、`model_calls: 6`、`model_spent_micro: 64`、`model_refusal: ""`**。模型理由逐字：2 collect（"The oak log just broke and dropped nearby…"）、4 craft（"The 2x2 crafting grid is open and I hold 4 oak planks, enoug[h]…"）、5 close（"Stick goal is already satisfied with 4 sticks in inventory…"）、6 select（"The goal is to hold 4 sticks, which are already in inventory…"）。**同一套通用行为在第二个产物（2×2、无工作台）上也由模型逐步驱动完成。**
- 工具侧本机两坑已修：`tools/run_real_model_demo.py` 现在把 POSIX 形态的 bundle profile 在脚本文本里 export（MSYS 会把 /src 环境值改写成其安装根路径，实测 `D:/env/Git/src/…`，`7be108d`）。
**不声明**：三发都是普通运行记录、非 sealed；run-89 的死亡循环暴露的是危险处理缺口（无反击/逃跑）；候选字节未封存/登记；"更多条件（前提不足、停滞、环境变化）"与"多日生存"仍未验。

**同日第九段：危险感知与"退一步"落地，史莱姆场景的死亡循环被打破（runs `4609166069a949adaa29a9efd24917b8`/崩溃、`af16af0ae06a459db653068cbff8073c`/通过）。** 这一卡从 run-89 的九次 `Kin was slain by Slime` 出发，落了两片：**①危险读数与收窄**——`domain/danger_catalog.py`（策展的敌对名单，边界同食物表）给出"客户端渲染且在视线内、8 格以内的最近敌对实体"，配"本读数比上一读数低的生命值"（背后挨打也读得到）；两者任一成立时，心在**问模型之前**就从可行集拿掉 `DANGER_SUPPRESSED`（break/collect/craft/select/use），`needs` 经同一缝读到重伤档（安全 ≥7），模型摘要多出 `danger` 字段。**②`retreat` 通用技能**——away 方位取自敌对实体自报偏移的几何（与 collect 走向掉落物同一套、反向），发瞄准、按住前进键一步（1.5s）、走与行走同一条具名松键出口，只在**更晚一帧显示身体确实移动**时 CONFIRMED（世界没动就是 UNKNOWN）；无可见威胁/屏幕开着/死亡/未协商各自具名拒止；只对可见威胁出示（模型可选、无参数）。**现场证据（客户端日志逐字）**：`bridge pressed move.forward` → `applied …: holding [move.forward]` → `released move.forward` 五次，与 run 文档 5 次 CONFIRMED `retreat` 一一对应；另有 6 次 `UNKNOWN / NO_CONFIRMING_OBSERVATION`（多数停在瞄准相位，被打断）。**死亡 1 次 vs run-89 的 9 次**（00:59:24 `Kin was slain by Slime`，此前一步是 turn——上一次读数里史莱姆不在视线内），死→重生照常（该发第 25 步 respawn CONFIRMED），收尾 `STOPPED_ON_REQUEST`、`release_failed: false`、48 步 38 CONFIRMED。
**过程里修掉三处真缺陷（都是本卡代码自己在活体上撞出来的）**：①`_dispatch` 没有 retreat 分支，调用落到 `select_hotbar` 上（`INTERNAL_INVARIANT` 退出 70）——补分支并加了"除 retreat 外任何属性都拒绝"的派发钉子；②plan 调用的三张名字表（`_REQUIRED`/`_DEFAULTED`/`_ALTERNATIVES`）各漏一行，`perform_skill` 在 `_REQUIRED[call.name]` 上裸 KeyError——三表补齐，并加"每个已声明技能必须出现在这四张表"的守卫（今天的漂移两次都在收集期就失败）；③harness 读出缺口：会话在自治循环出判词前死掉时，`/tmp/domain-session.err` 的遗言不打印、容器一 `--rm` 就再也读不到——该分支现在照 `name_the_session_launch_last_words` 原文打印（契约测试的调用计数 2→3）。
**不声明**：普通运行记录、非 sealed；死亡的那一步发生在"史莱姆不在视线内"的转身里，纯靠当前感知无法事先规避（背后挨打只能靠生命值下落察觉，`retreat` 需要可见目标才给方位）；重生后的重获目标仍是转身循环（旧的已知缺口）；候选字节未封存/登记。

## 六之二十六、受控多日长跑立起来了：时间排程、盲腿逃生、死亡窗口（2026-10-05，runs `1bdc21f56fda48338fbd4a33b0d53ee6`/`161f530ac2fe47e189ac00761de23ca3`/`54d2d704f9a044e5b1c13c15e9b726dc`/`6a35b67b170b467fb3b45aeec03e66f8`，server run 目录 `run-97..run-101`，卷 `minekin-local-demo2`，kin `kin-3x3-fresh-20261002`）

**排程与命令（逐字形状）**：一个游戏日是 20 分钟墙钟，所以长跑用真实控制台线压缩墙钟而不是世界语义：`MINEKIN_DOMAIN_TIME_PHASE="120:night,300:day,420:night,600:day,720:night,900:day"`（首个加入后的秒数:相位；相位映射到固定 tick：day=1000、sunset=12000、night=14000、noon=6000、midnight=18000——每行都是打在真实世界钟上的 `time set`，光照与刷怪照常发生）。其余旋钮：`MINEKIN_DEMO_GOAL_PRODUCT=minecraft:stick MINEKIN_DEMO_GOAL_QUANTITY=64`（供给 3 根原木 ⇒ 目标不可达，长跑因此不会因达成而提前收口）、`MINEKIN_DEMO_AUTONOMOUS_STEPS=512`、`MINEKIN_DEMO_AUTONOMOUS_WAIT_SECONDS=1500`、`MINEKIN_RECIPE_ARCHIVE(+_SHA256)`＋候选 profile（与 §四 相同）。**每个 demo run 都是全新生成的世界（每个 run 的 `game_tick` 都从 ~650 起，run-97 到 24910、run-101 到 27563）——跨 run 的存活率比较带世界级方差，"上一发留下的怪堆"是不存在的**；要固定开局可用 `MINEKIN_DOMAIN_CLEAR_HOSTILES=1`（加入时一条静态 `kill @e[type=!minecraft:player]`，默认关）——它的起因正是一次按错因归因、被 tick 读数推翻的对比。**长跑中段可读**：卷上 `kin.sqlite3` 的 `event` 表按 `run_id` 过滤 `SkillStepRecorded`，容器还活着时就能逐行看选择与结果。

**四个 run 的判词（同排程同预算，全部 `STEP_BUDGET_SPENT` 具名停跑、松键干净 `released [188..196]/unconfirmed:[]`）**：

| run | 代码 | 死 | retreat 选择 | CONFIRMED（含盲腿） | 备注 |
|---|---|---|---|---|---|
| 97 | 基线 | 55 | 4 | 1 | 252 次盲扫；击杀全落在读数间隙 |
| 98 | +盲腿/加长 hold | 17 | 41 | 19（11 盲腿） | 首夜零死亡；台账现 `excluded_skills:["retreat"]` |
| 99 | +危险新证据退预算 | 45 | 182 | 77（38 盲腿） | 全程格斗式逃—死循环 |
| 101 | +开局清场 | 21 | 100 | 63（20 盲腿） | 死亡仍聚在夜窗 |

**机制侧无歧义**：`retreat` 从"只对可见敌对出示、一步 1.5s"扩为三段——①威胁在视时反向一步；②**带伤无靶**（`recent_damage`，即两次读数间的生命下降）与**刚重生**（`just_respawned`，一次 CONFIRMED 重生）时以**具名 hold**（`hold_seconds` 4s ≈ 17 格，越过 8 格威胁圈）沿当前朝向直走（`bearing: current_heading_on_named_hold`），details 逐字含 `moved_blocks`（最大 15.28）；③被继续打中时 4s 档走。**重试预算不再永久吃掉反射**：新的伤害事件/新重生像"新出现的掉落物退还 collect"一样退还 `retreat`（`ed70394`，run-98 第三夜的四次死亡正是预算排除后无步可用）。**死亡窗口**：四发里白天窗死亡为零、死亡全部聚在夜窗；跨 run 死亡数 55/17/45/21 区分不出行为改善（世界方差主导，n=1），因此**只声称机制、不声称存活率**。**结论按实**：无避难所、无光源、无反击的 Kin 在平坦世界夜晚的围攻里撑不过几分钟；"多个游戏日内自主维持生活"**未达成**，下一杠杆三选一（战斗/光照/避难所）。**不声明**：普通运行记录、非 sealed；候选字节未封存/登记；`time set` 压缩的是墙钟不是游戏语义。

**2026-12-06 补记**：生存处境现在以 `survival` 进入模型摘要，安全档位与摘要从同一处取值，见 `docs/development-execution-plan.md` 追加四十二。一次确认的重生让下一步读 `recovering`，直到下一步确认的普通步；模型是否据此先离开重生点，等活体窗口。

## 六之二十七、"打回去"机制落地：一个键两用、脚-脚偏移、重发瞄准、追着打的跳靶（2026-10-05，runs `b2e3ebeaa70b…`/`b77dac8d…`/`cfbdfa76…`/`9a4a82c3…`/`7113f1ad…`，server run 目录 `run-102..run-106`，召唤场景 `MINEKIN_DOMAIN_SUMMON=minecraft:slime`）

**命令形状**（与 §六之二十六 同，去时间排程、加召唤）：`MINEKIN_DOMAIN_SUMMON=minecraft:slime MINEKIN_DEMO_GOAL_PRODUCT=minecraft:stick MINEKIN_DEMO_GOAL_QUANTITY=64 MINEKIN_DEMO_AUTONOMOUS_STEPS=128 MINEKIN_DEMO_AUTONOMOUS_WAIT_SECONDS=900` ＋ 候选 profile ＋ 归档绑定，`demo.sh --autonomous`。
**五个 run 把四处缺陷逐个量出来（每处都是"客户端日志逐字 + run 文档逐步"两层）**：①`b2e3ebea…`：三次 `fight_back`、客户端三次 `refused mine … MINE_TARGET_NOT_AIMED`——实体偏移是脚对脚，"对着它"从眼瞄是平视射线，越过矮于眼睛的身位（修：`EYE_HEIGHT_BLOCKS=1.62`）。②`b77dac8d…`：同窗口六条 away/身体瞄准各"stepped"一次后超时（`NO_CONFIRMING_OBSERVATION`），而扫描转向全部到达——一条 aim 命令最多 20°（`MAX_AIM_DEGREES_PER_COMMAND`），`turn_to` 一直会重发，retreat/fight 不会（修：`_aim_until_arrived`，其后 retreat 的 CONFIRMED 从个位数涨到 27–39/发）。③`cfbdfa76…`：两分钟 39 次 retreat CONFIRMED、0 次格斗、2 死——"挨打就退"对追兵甩不掉（修：3 格内且生命 ≥13 就打）。④`9a4a82c3…`：aim 到达 101.325°/28.689° 后桥仍拒止——抬手时史莱姆跳离旧射线（修：按下前必须由准星读数 `AimKind.ENTITY`+uuid 点名该实体，按住期间每帧按最新偏移重瞄）。
**活体读数**：机制无歧义（选中、派发、无崩溃；客户端日志有 aim 到达与按键序列），**击杀 CONFIRMED 0 次**；`9a4a82c3…` 一击 `FIGHT_NOT_CONFIRMED`、`7113f1ad…` 一击 `INTERRUPTED/PLAYER_DEAD`；四发召唤场景死亡 2/2/5。**下一格具名**：站着瞄准=挨打，机动格斗（贴身即打/打不动就脱离）或更短承诺，以一次 CONFIRMED 击杀或按名放弃收口。**不声明**：普通运行记录、非 sealed；候选字节未封存/登记。

## 六之二十八、架构归位：通用生物识别＋通用行为＋LLM 判语义（2026-10-05，用户当轮纠偏；run `f653e043…`，`MINEKIN_DOMAIN_SUMMON=minecraft:slime`，36 步，真实模型）

**纠偏原话**：「你不能写死每个事件啊！你要写一套通用的生物识别，并且做出对应的处理，比如攻击行为封装一套，交易行为封装一套……由LLM判断是否要击杀还是防御还是远离」。**落地形状**：摘要新增 `visible_entities`（最近优先：`entity_type`/`distance_blocks`/`line_of_sight`，封顶 12，物品除外）；`fight_back` 目标通用化（可选 `target_entity_type`）；`DANGER_SUPPRESSED` 仅收窄本地兜底，模型可选集/校验不再预裁（模型可带史莱姆继续挖、可打猪）；`danger_catalog` docstring 明说其边界＝兜底知识。**真实模型逐字理由**（都是对通用实体读数做的判断）：远："Sweep the nearby terrain for acacia logs while the distant slimes pose no immediate threat."；伤近："Low health with a slime 3.6 blocks away; retreat to regain safety before any gathering."；围近无武器："Multiple slimes are nearby and the Kin is unarmed with an empty inventory, so creating distance is the safer n…"。**复跑形状**：`.env` 导出（密钥仅按变量名转发）＋ `MINEKIN_MODEL_PROVIDER=openai_compatible MINEKIN_MODEL_RUN_COST_CAP=200000 MINEKIN_RUNNER_FORWARD_ENV="…"`，其余同 §六之二十七 的召唤命令，`MINEKIN_DEMO_AUTONOMOUS_STEPS=36`。**不声明**：普通运行记录、非 sealed；本发 8 次重生（营地环境），击杀仍未在活体确认；交易行为为下一套待封装的通用行为。

## 六之二十九、真实模型入口策略校正与两发 fresh-Kin 真跑（2026-10-05/06，候选桥 `53efca18…`，run `414f5712…`/`a9554841…`）

**入口校正（`tools/run_real_model_demo.py`，先红后绿 23 项通过）**：该入口现在明确声明 `model`——父环境未设或写了 model 时向实际子进程显式写入 `MINEKIN_DECISION_POLICY=model`（并进转发名单）；父环境显式 `rules` 或非法值**在任何模型调用/游戏子进程之前具名拒止**（`parser.error` 带变量名），不暗中覆盖操作者选择。反例（受控子进程替身，无模型/游戏）：父环境 rules 且 model 环境为空 → 拒绝且 `subprocess.run` 零调用；unset/`model` → 子进程环境里逐字 `model`。

**两发 fresh Kin 真跑（操作者既有端点，peaceful，候选 profile，归档 `3af73a9d…`＋SHA 守卫，cost-cap 10000 微单位；步数 48/24、等待 420/300s）**：
- run `414f5712fe254d6a9433c7c1701b1dd6`（session `d80449d1435a42fdb124e72d3be7948d`，kin `kin-policy-live-3x3-a`@demo2，目标木镐×1）：`decision_policy: "model"`、`model_calls: 4`、`model_spent_micro: 27`、`model_cap_refusals: 0`；落地 3 步全部 `source: model`——`close_screen` 因窗口自行消失 `INTERRUPTED/DECISION_PRECONDITION_CHANGED`（tick531→636），随后 `break_seen_block`（`expected_drop_item: minecraft:oak_log`，tick752→994）与 `collect_dropped`（tick994→1093）各 CONFIRMED；第 4 次调用超时 → `stop_reason: "TIMEOUT"` 具名停跑（无 rules 回退）；`goal_met: false`、`outcome: STOPPED_ON_REQUEST`、release `asked:[195] released:[195] unconfirmed:[]`。
- run `a9554841aff64765b5de9361f698a354`（session `62051a2237f949a8b9ae35305f1b772a`，kin `kin-policy-live-stick-b`@demo3，目标木棍×4）：同形——`decision_policy: "model"`、`model_calls: 2`、`model_spent_micro: 6`；第 1 步 `close_screen` 被 `SKILL_PRECONDITION_CHANGED` 撤回，第 2 次调用超时 → `stop_reason: "TIMEOUT"`；release `asked:[181] released:[181] unconfirmed:[]`。两发的 `client_exit_code: 143` 是**停止路径终止客户端的信号**（outcome `STOPPED_ON_REQUEST`、release 已确认），与近身静默 143 猝死是不同现象，不混为一谈。
- **归因边界**：两发都在模型调用返回 `TIMEOUT` 时具名停跑；读数没有证明是端点时延、配额还是客户端超时配置，因此根因未定，不作端点故障结论。主控只读复验两库的 `SkillStepRecorded`、`AutonomousRunHalted` 与 `InputReleased`，与上述来源、确认数及停止原因一致；但两库 `kin_identity.username` 均为 `Kin`，来自 demo 历史默认名，不是用户要求的默认 `minekin`，不能作为该身份要求的验收。**未收口**：两个目标均未达成，3×3 与第二目标闭环、默认身份仍须后续验证；这两发是具名失败读数，不是成功证据。
- **操作面实测两条**：①命名 profile 的 session **不自动填 store**（`--auto-bundle` 才填），fresh Kin 需预先有内容寻址 store——本轮从本地旧 Kin store 只读复制（726.6MB）并按内容寻址放入工作区已构建的候选桥 jar（`bridge-1201/build/libs/minekin-bridge-1201-0.0.0.jar`，sha256 `53efca18…`、1,471,239B），零外网下载、未改任何旧数据；②从 Git Bash 把 POSIX 形态 `--bundle-profile /src/…` 传给原生 python 时 MSYS 会改写成 `D:/env/Git/src/…`，需 `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`（工具内的脚本内 export 只覆盖环境值，不覆盖 argv）。
**不声明**：普通运行记录、非 sealed；候选字节未封存/登记；本日未取得目标达成读数；近身 143 未解除。

## 六之三十、默认身份归位与模型调用诊断/有界重试（2026-10-06，候选桥 `53efca18…`，run `7cc9e823…`）

**A. 默认身份＝`minekin`。** `demo.sh` 的 `MINEKIN_DEMO_USERNAME` 默认从 `Kin` 改为 `minekin`，helper 两处兜底（`run.sh` 的 `MINEKIN_USERNAME`、`domain.sh` 的 `player`）同步；`demo-lan.sh` 的成对默认（host/join）是两玩家演示的刻意形状，未动；显式 `MINEKIN_DEMO_USERNAME`/`MINEKIN_USERNAME` 仍优先（测试逐字证明），`init` 只在 Kin 根不存在时被调用（重启不重初始化，既有身份与改名不被覆盖）。先红后绿三测：缺省 `minekin`、显式保留、init 受缺根守卫；`tests/contract/test_runner_scripts.py` 全文件 172 项通过（历史显式 `Kin` 用例按其本意保留）。**活体**：新 Kin `kin-policy-live-3x3-c` 经 runner 链（未显式传用户名）创建，init 输出逐字 `"username": "minekin"`。

**B. TIMEOUT 诊断与一次有界重试（模型请求层，无游戏副作用）。** 新增 `MINEKIN_MODEL_MAX_ATTEMPTS`（默认 2，1..5，`off` 不读；非法值按名拒止）与每条调用记录的脱敏诊断（`attempts`/`timeout_ms`/`elapsed_ms`/`phase`/`reason`——全部为本侧数字与词元，无 URL/key/原始 env）。重试只发生在 `TIMEOUT`/`TRANSPORT_FAILURE` 且仅在 `decide()` 的这一笔请求内：总时限＝attempts×timeout_ms，不重发任何已执行技能、不切 rules；状态拒止与畸形回包确定性失败不重试；`phase` 区分 `open`（等响应头）/`read`（读响应体）/`status`（状态拒止）。`mind.as_document()` 新增 `last_model_call`（最近一次调用的上述诊断），run 文档即可读。单测（假端点，无真端点）覆盖：第一次超时第二次成功且记 attempts=2、两次耗尽具名停跑并记录预算/耗时、400 不重试、传输失败重试、`max_attempts=1` 单次形状、诊断文档与日志不含 endpoint/key；`test_model_config` 覆盖默认/边界/拒止；`test_player_mind` 覆盖 `last_model_call` 形状与空值为 null。

**单发有界真跑（操作者既有端点、peaceful、候选 profile、归档 `3af73a9d…`、步数 48、cost-cap 10000）**：run `7cc9e823a07849daa97af923eb7af9f7`（session `c224d8706eec467188d66b7fe9201319`，kin `kin-policy-live-3x3-c`@demo2，目标木镐×1）：`decision_policy: "model"`；第 1 步模型 `close_screen` 因窗口自行消失 `INTERRUPTED/SKILL_PRECONDITION_CHANGED`（tick541→617）；第 2 次决策调用**两次尝试均用尽 8s 预算**后按名停跑，run 文档逐字 `last_model_call: {"attempts": 2, "timeout_ms": 8000, "elapsed_ms": 17040, "phase": "open", "reason": "TIMEOUT", "outcome": "timeout", "request_tokens": null, "response_tokens": null, "estimated_cost": 0}`；`model_calls: 2`、`model_spent_micro: 5`、`model_cap_refusals: 0`、`stop_reason: "TIMEOUT"`、`goal_met: false`、`outcome: STOPPED_ON_REQUEST`、release `asked:[186] released:[186] unconfirmed:[]`。**归因按实**：可说的是"两次尝试内端点都未在 8s 内送出响应头（open 相位），未报 token、未计费"；这仍不是端点故障或配额结论——只是把两发旧读数里"只知道 TIMEOUT"补成了可复核的预算/相位/耗时/尝试数。有界重试在活体上被行使（attempts=2），目标未达成，闭环读数仍缺。**不声明**：普通运行记录、非 sealed；候选字节未封存/登记；近身 143 未解除；本发 `client_exit_code: 143` 是停止路径终止客户端的信号。

## 六之三十一、模型预算旋钮、端点窗口实测与三发模型自主阅读数（2026-10-06，候选桥 `53efca18…`）

**预算旋钮（`27919b9`，先红后绿 + 全仓 pyright 0 / ruff 干净）。** `tools/run_real_model_demo.py` 新增 `--timeout-ms`（1000..60000）：值以 `MINEKIN_MODEL_TIMEOUT_MS` 落入子进程环境与 `MINEKIN_RUNNER_FORWARD_ENV` 转发名单（覆盖模型环境文件里的同名值），非法值在读取模型环境与任何子进程之前按名拒止；不带旗标时保留模型环境（否则产品默认 8000）。原名记录：运维不需要再改模型环境文件才能调单次请求预算。

**端点窗口实测（操作者端点、同候选配置）。** 本侧与容器内的大体格请求（~1.1k prompt tokens，真实 provider 路径）：好窗口 3.0–5.5s；坏窗口整段无响应头（`phase: "open"`）——其中一发容器内连发 6 次调用（12 attempts ≈103s）**零响应**，几分钟后同样请求又 3.4–3.8s 成功；容器到端点的 TCP 0.01s / TLS 0.5s，网络本身正常。结论按实登记：端点呈窗口式可用，超时预算只能吸收短抖（那次 ≥103s 的停滞任何合理预算都吸不下），**不作配额或故障断言**。

**三发有界真跑**（kin `kin-policy-live-3x3-c`、peaceful、候选 profile、归档 `3af73a9d…`、步数 48、cost-cap 10000、目标木镐×1；每发前都先探健康窗口）：

1. run `eca816bb…`（session `da0571fc…`，默认 8000ms）：第 1 步模型 `close_screen` 被窗口自消失撤回（`INTERRUPTED/SKILL_PRECONDITION_CHANGED`）；第 2 次决策两次尝试各用尽 8s，`last_model_call: {"attempts": 2, "timeout_ms": 8000, "elapsed_ms": 17138, "phase": "open", "reason": "TIMEOUT"}`；`model_calls: 2`、spent 7、cap 0、`stop_reason: "TIMEOUT"`、`goal_met: false`、release `asked:[194] released:[194] unconfirmed:[]`。
2. run `9d9db540…`（session `adbb7e1a…`，`--timeout-ms 20000`）：**模型驱动了真实游戏动作**——第 2 步 `break_seen_block` **CONFIRMED**（tick 630→883，逐字理由 "The crosshair is on an oak_log and wood is the missing raw material, so harvesting it is the concrete next step toward planks and the pickaxe."），两次 `collect_dropped` UNKNOWN（`COLLECT_AIM_NOT_CONFIRMED`，既有散布）之间模型自己用两次 `turn_to` **CONFIRMED** 回瞄（逐字理由 "Aim toward the remembered position of the dropped oak log before attempting collection again."，tick 1532→1631）；第 7 次决策（generation 7）两次 20s 均无响应头，`elapsed_ms: 41073`，按名 `TIMEOUT` 停；`model_calls: 7`、spent 83、cap 0、`goal_met: false`、release `asked:[185] released:[185] unconfirmed:[]`、`world_observations.admitted: 178`（tick 到 2489）。
3. run `ecd597ae…`（session `de14f459…`，`--timeout-ms 60000`）：第 1 步 `close_screen` `INTERRUPTED`（理由逐字含 "missing acacia…"），随后 4 次 `turn_to` **CONFIRMED**（模型按摘要去扫找 acacia 原木）；第 6 次决策**端点健康**（`elapsed_ms: 9888`、prompt/完成 tokens 3648/1126）但回答参数非法——`last_model_call: {"outcome": "rejected", "reason": "MODEL_ARGUMENTS_INVALID", "attempts": 1}`，run 按名 `stop_reason: "MODEL_ARGUMENTS_INVALID"` 停（`decision_source: ""`、`current_intent` HOLD 带同名 `model_refusal`）；`model_calls: 6`、spent 134、cap 0、`goal_met: false`、release `asked:[192] released:[192] unconfirmed:[]`。**回答非法不重试、不切 rules，按名停**——与设计一致。

**同批读出的具名摩擦（未修，下一卡）：空背包时归档计划的原木格子按字典序取确定性候选 `minecraft:acacia_log`**（`missing_raw` 给 `{acacia_log: 2}`），而目标 source 与受控场景都是 oak；模型照摘要去搜 acacia（第 3 发连扫 4 次 `turn_to`），或先破眼前的 oak（第 2 发）。**离线按真实归档复现**：空包 → `{acacia_log: 2}`；袋中 1 根 oak → `{oak_log: 1}`；3 根 oak → `{}`；1 根 birch → `{birch_log: 1}`（`domain`/`adapters` 的池优先规则在空包时退化为字典序）。即"存量优先"只在拿到第一根之后才生效，空包窗口里摘要说的资源名是任意的；同日在 Oct-5 的 runA/runB 日志里也已出现同样的 "acacia" 措辞。修法与判据留给下一卡（让目标配置的 source item 在等价标签候选里优先），先代码与单测，活体在好窗口再取。

**不声明**：三发均为普通运行记录、非 sealed；候选字节未封存/登记；近身 143 未解除；各发 `client_exit_code: 143` 均为停止路径信号；端点停滞的根因（对端/中间层）仍未定。

## 六之三十二、目标 source item 在等价标签候选中优先（2026-10-06，`997faea`，活体 run `b00524d8…`）

**交付（先红后绿 + 全仓 pyright 0 / ruff 0/0 / format 干净 / 相关 185 项绿）。** `PublicCraftKnowledge` 的 `step_toward`/`owed_chain`/`enabler_to_stand_up`/`missing_raw` 新增 `preferred: tuple[str, ...] = ()`：分支比较键由 `cost()` 扩为 `(cost, 离路 raw 数)`——两条代价相同的路线里，floor 收在调用者点名资源上的那条赢；**存量永远先付**（袋里已持的兄弟项保留自己的分支）。`CraftKnowledge` 协议同步（pyright 首跑把漏掉协议这一层量了出来，29 处指向同一处），`PlayerMind._preferred_raw()` 把 `goal.source_item_id` 作为偏好穿过 7 个调用点。测试 5 新（4 知识层 + 1 心层摘要端到端）+ 1 处旧钉子按其设计意图更新（摘要 floor 的名字从字典序兄弟改为目标 source）。

**离线按真实归档复现（822 配方）：** `preferred=()` 空包 → `{acacia_log: 2}`（旧行为保留）；`preferred=(oak_log,)` 空包 → **`{oak_log: 2}`**；1 根 oak 在手两种都 → `{oak_log: 1}`。

**活体（同一候选字节、peaceful、木镐×1、kin `kin-policy-live-3x3-c`、`--timeout-ms 20000`；run `b00524d8261642479c66fad61859089b`、session `f3a4d3aa272d4ef686c73a8939a33ce5`）：** 整个 run 文档 `acacia` 出现 **0 次**（对照：同日修前 run `ecd597ae…` 的模型理由逐字含 "missing acacia logs"），`oak` 11 次。逐步——第 1 步 `close_screen` "The crosshair is aimed at an oak log, and harvesting it provides the missing raw material for the wooden pickaxe plan."（INTERRUPTED/窗口自消失）；第 2 步 **`break_seen_block` CONFIRMED**；第 3 步 **`collect_dropped` CONFIRMED**（"A dropped oak log is present and must be picked up for the wooden pickaxe plan."——本系列首个活体拾取 CONFIRMED，同日修前两发都是 `UNKNOWN/COLLECT_AIM_NOT_CONFIRMED`）；第 4 步再破（"…gathering a second log is the next prerequisite for crafting the wooden pickaxe."，INTERRUPTED/前提变化）；第 5 步 `turn_to` **CONFIRMED**（"Need a second oak_log for 5 planks, so sweep the view toward the suggested bearing to re-find a tree to break next."）；第 6 次决策端点在两次 20s 内均无响应头（`elapsed_ms: 41146`、phase open）按名 `TIMEOUT` 停。`model_calls: 6`、spent 93、cap 0、`goal_met: false`、confirmed 3、release `asked:[184] released:[184] unconfirmed:[]`。**判据达成**：空包摘要不再点名任意兄弟项（模型自己的话从 acacia 改成 oak），同一读数下计划保持确定（单测与离线复现）。**未达成**：3×3 终产物闭环仍待端点不中断的窗口；本发停车在端点停滞，与计划无关。

**不声明**：普通运行记录、非 sealed；候选字节未封存/登记；3×3 闭环仍缺；近身 143 未解除。

## 六之三十三、带工具打的能力与场景夹具落地；活体读数被近身 143 挡住（2026-10-06，`9d96481`/`7563a0a`/`f121d71`，runs `c50073f8…`/`c05c1cca…`/`abea8745…`）

**能力（`9d96481`，先红后绿，全仓 pyright 0 / ruff 0/0 / 相关 384 项绿）。** `domain/weapon_catalog.py`（18 行：剑/斧/镐 × 六材质，1.20.1 attack damage，**只用于排序**——边界同食物表：手查、不可运行时扩表、留"未来由客户端注册表上报伤害"的过渡注记；铲/锄与"不是按住攻击键"的武器明示不在本增量）；`world_actions.reachable_weapons`/`best_wieldable_weapon`（同食物表的 hotbar 可达规则；并列取字典序，同一读数决定同一答案）；`fight_back` 开打前把最佳可达武器选到手上（复用 `select_hotbar`、同一个窗口；选中失败按其自身判定加 `phase: "select_hotbar"` 标签返回；无 curated 武器可达时照旧徒手）；CONFIRMED details 记 `weapon`（空串=徒手）；心摘要加 `wieldable_items`。测试 9 新 + 1 旧钉（含"石斧 9 > 木剑 4 > 木镐 2"的排序钉与"存量优先于偏好"的钉）。

**场景夹具（`7563a0a` + `f121d71`）。** `--armed-kin`：join 后给木镐+石斧这对**故意不等**的武器，两个 `Gave 1 [...] to minekin` ack 逐字确认后才 ready（run-133 的 server.log 已读到两条 ack）；`--summon-front`：把 `--summon` 的实体按 `execute at <player> run summon <type> ^ ^ ^4` 放在被探玩家**视线正前方**（镜像 resource trunk 的已量做法），修掉"世界出生点召唤 → 等待 join 期间游走/未入视野 → 第一步 `APPROACH_ENTITY_NOT_VISIBLE`"这条（下方 run 2/3 的实测）；两个 knob 各有 guard/forge 契约区域与单测。

**活体三发（同一形状：peaceful、front summon slime、armed kin、`skill-plan-fight.json`、kin `kin-policy-live-3x3-c`）：**
1. run `c50073f8f0b84499ad6bbe66fa6e4e4e`（session `60e5292c…`）：第 1 步 `approach_entity` `FAILED / APPROACH_SCREEN_OPEN`（join 窗口内屏幕未消）；同发 server.log 证明武器 ack 已到。
2. 同形重跑（session `c05c1cca…`）：`turn_to` CONFIRMED（510→521）后 `approach_entity` `FAILED / APPROACH_ENTITY_NOT_VISIBLE`（join+1s 的实体扫描仍是 0 个；对照历史日志实体在 join+2s 出现）——由此落地"先出再回扫"的两步 turn 与 front 放置。
3. run `abea874529c940aeb04a8b30ea9ab164`（session `c9578d4016b24d60a7360f6e44fab729`，server run 目录 `run-135`）：`Summoned new Slime` 与 `minekin joined` **同一秒**（front 放置生效）；第 1 步 `turn_to` CONFIRMED（621→632）、第 2 步 `turn_to` 回扫途中 **`UNKNOWN / CLIENT_EXITED`、`details.exit_code "143"`**——客户端在第二位非物品实体出现后约 9 秒**静默死亡**：无 crash-report、无 hs_err、服务端逐字 `minekin lost connection: Disconnected`、客户端日志停在转向中间。**这是具名近身 143 缺陷在战斗场景的又一次复现**（该缺陷此前已收窄为"距任何非物品实体 ≤~1 格、数秒后，任意难度、任意种类，静默 143"，与桥字节候选 `53efca18…` 的嫌疑名单并存）——**带工具打的活体收口被它挡在门前**。按纪律：无修复不再重跑此场景。

**不声明**：三发均为普通运行记录、非 sealed；候选字节未封存/登记；武器选择/挥击/击杀未在活体确认；近身 143 未解除（本轮起它是下一卡的直接对象）。

## 六之三十四、近身 143 鉴别第一轮：JVM 健康侧读数、场景事实与结构阻断（2026-10-06，捕获 runs `b141a76f…`/`2e99994f…`/`e76791c4…` 等八发）

按十六段排的顺序逐一实测（复现场景：`--summon-front` 猪/史莱姆 + `skill-plan-probe-pig.json`，kin `kin-3x3-fresh-20261002`，用户名显式钉 `Kin`）：

**① 旧桥对照——结构上被堵死（按实登记，不再空试）。** `adapters/launcher/recipe.py:343`（1.20.1 候选）与 `:439`（1.21.4）把 bundle recipe 的 bridge pin 与**当前候选身份**比对（jar digest/size + 用活工作区源码树现算的 `source_digest`），任何非候选桥都无法走 bundle/候选 profile 的路——这正是"候选≠已审"的设计；`.tmp/bundle-probe-oldbridge.json` 的两发尝试（run-124/125）分别死在 pin 不符与缺文件。做旧桥对照需要一个不移动 pin 的受控机制（尚未设计），本卡不代做。

**② JVM 侧捕获——八发全部复现死亡（BRIDGE_LOST/143），且死前 JVM 完全健康。** 用 `jcmd Thread.print`（host 侧落盘）在死亡前 5–10 秒取到完整 43 线程 dump：`Render thread` 正常在 GL11 `glDrawElements`（世界渲染热路径），`minekin-bridge-ipc` 正常在 `heartbeatLoop→NioEnvelopeChannel.read→EPoll.wait` 等 Core 帧，`minekin-bridge-events` 正常 park 在**空**的 `BoundedChannel.take`（事件队列没有积压）——**没有死线程、没有锁、没有出箱积压**。客户端日志无 `failing closed`/fault 行、无 vanilla `Stopping!`、无 crash-report/hs_err；`docker events` 无 kill/stop（容器是在 CLI 自己以 14 退出后才 die）；服务端读到的是**干净的 `Disconnected`**；客户端日志停在转向中间（最后一秒无任何字）。CLI 的 stdout/stderr（`/tmp/domain-session.*`）在运行期采样为空（文档与异常只在退出时落盘）。**杀掉者仍未具名**，但已被逼近到"容器进程树内的某个 SIGTERM"——且不是 CLI 已具名的任何停止路径（那些都会先有 released 回执，本场景 `input_release_failed: true`、`unasked` 无 released）。

**③ 场景事实（新）：所谓 empty controlled world 并不空。** join+1s 的实体扫描逐字 `bridge knows of 3 entity candidate(s)`、+14 tick `4`、`collected 4 entity candidate(s) within 64.0 blocks, 3 confirmed visible`——除召唤体之外还有**自然生成的被动生物**（平坦世界默认 `spawn-animals` 开着）。这解释了历次探针死亡时间的散布（"到没到 ≤1 格"之外还有别的身体在场），也给下一批鉴别提了一个零成本对照：`spawn-animals=false` 的场景里同探针还死不死。

**④ 捕获工具（`.tmp/capture-runner.sh`，本机可复跑）**：容器启动即后台 `apt-get install strace`，join 后按 KnotClient pid 每轮 `jcmd Thread.print`+`kill -3`+CLI 输出取样；strace（`-e trace=signal` 捉 `si_pid`）本日八发未落盘（-o 文件未出现，apt/ptrace/缓冲三嫌疑未分），下一轮改为**host 侧前台流式捕获** `docker exec <c> sh -c "strace -f -e trace=signal -p <pid>" > .tmp/strace-live.txt`（stderr 行进管道逐行落盘，容器死也不丢已到的行；ptrace 被拒也会逐字显形）。

**不声明**：以上全是普通运行记录、非 sealed；"谁发的 SIGTERM"仍未具名；近身 143 未解除。同轮附记：身份默认改动后旧 kin 根（身份 `Kin`）与探针默认名（`minekin`）不匹配会让运行在 `server ready` 静默干等——复现旧根场景须显式 `MINEKIN_USERNAME=Kin`（已入记忆）。

## 六之三十五、近身 143 收口：根因是 harness 自己的 teardown（2026-10-06，修复 `a4b21ce`）

**根因（先由回执、再由 strace 指名）。** `domain.sh` 的 `--skills` 流在 "the session is playable" 之后**没有等待计划**：~2 秒后即启动 `python -m minekin_core session stop`；停止器的协作窗口（约 5 秒）一过，仍在中途执行计划的客户端被 **SIGTERM**——落成 `CLIENT_EXITED / exit_code 143 / BRIDGE_LOST`、释放 `asked` 而无 `released`。十发复现（run `4245abc9…`/`194fd0bb…` 等同族）**每一发都有 join 后数秒写下的 stop-request 回执**（`requested_at` 与死亡只差 5.0s），此前被读成"近身实体数秒后猝死"的时序，实为"步行/转向计划刚好活过约 6–9 秒窗口"的时间巧合。具名方式：自建 tracer 容器（`docker run --pid=container:<session> --cap-add=SYS_PTRACE`，因为内核 `ptrace_scope=1` 拒绝普通 `strace -p`；镜像 `minekin-strace:local` = runner 镜像 + strace）流式 `strace -f -e trace=signal`，在死亡前 5 秒抓到逐字 `--- SIGTERM {si_signo=SIGTERM, si_code=SI_USER, si_pid=469, si_uid=0} ---`，并与每轮 `ps` 转储对上：`469 1 S python -m minekin_core session stop`。

**修复（`a4b21ce`）。** `--skill-plan` 会话在 teardown 停它之前**等计划收尾**：计划收尾不在"进程退出"上（计划会话按设计会在计划结束后继续监管、不退出），而在 ledger 的 `SkillStepRecorded` 上——每步必写一行、步窗约 12 秒、序列在第一步未确认处停下；**20 秒无新行即收尾**，随后停止落在已静置的会话上；总预算仍是该 run 自带的 `seconds`。契约测试把区域与次序钉住（在 `stopping the session` 之前、在 autonomous 判决等待之后）。

**同场景前后对照（`skill-plan-probe-pig.json` + front 猪 + 旧 kin）：**
- 修前（十发）：~join+9s 被停，`turn_to` CONFIRMED 后第二步 `CLIENT_EXITED/143`、`BRIDGE_LOST`、`release {"asked":[N], "released":[], "unconfirmed":[N]}`。
- 修后（run `2369477e…`/session `867ed014…`）：`turn_to` CONFIRMED ×2，`approach_entity` 按**自身内容** `FAILED / APPROACH_ENTITY_NOT_VISIBLE`（猪彼时不在视野——这是计划的真实读数）；`domain: the plan concluded (3 step(s) recorded); the stop follows`；协作停止逐字 `release {"asked":[184], "released":[184], "unconfirmed":[]}`、**`outcome: "STOPPED_ON_REQUEST"`**、回执 `.receipt.json` 落盘；唯一一次 SIGTERM 发生在释放之后，是既有的停止路径信号。

**归因更正（按实、不重写历史）：** 本档六之三十四与十六段所载"距任何非物品实体 ≤~1 格、数秒后静默 143"的探针家族读数——它们的 143 由此文更正为 **harness teardown 与计划时长的时间巧合**；实体类型/难度/桥字节候选 `53efca18…` 在本组读数中**不再有嫌疑**（旧桥对照本就因 pin 审计走不通，从未取得字节对照）。**保留具名缺口**：supervisor 的 branch 里执行中的计划仍未与 stop watcher 赛跑——操作者停止一个**运行中的计划会话**仍会走硬 SIGTERM 路径（harness 不再当这个操作者）。原始 2026-10-05 史莱姆场景的死亡（`Slain by Slime`，autonomous 流）不受本更正影响。

**不声明**：普通运行记录、非 sealed；修复后的 harness 尚未在"会挥击的实体场景"（fight 计划）上复跑——那是 `D-SURVIVAL-FIGHT-ARMED-001` 的下一发。

## 六之三十六、修复后的战斗场景四发（2026-10-06，runs `runL`–`runP`；均普通运行记录、非 sealed）

**harness 侧全部干净**：四发（peaceful 一发、normal 三发）都走 `the plan concluded (N step(s) recorded)` → 协作停止 `release released:[183/184/187] unconfirmed:[]` → `STOPPED_ON_REQUEST`，无任何中途 143。armed 场景逐字确认：`Gave 1 [Wooden Pickaxe] to minekin`、`Gave 1 [Stone Axe] to minekin` 与 `Summoned new Slime` 同秒。

**内容侧读数（计划的真实行为，按实登记）：**
- **peaceful 一发（`runL`）**：`approach_entity` 在 tick 760 `FAILED / APPROACH_ENTITY_NOT_VISIBLE`——**peaceful 下召唤出的敌对体被游戏移除**（战斗场景须 normal）。
- **normal 三发**：`turn_to` 全部 CONFIRMED；其中两发（M/P）Kin 在转向阶段被史莱姆击杀（server.log 逐字 `minekin was slain by Slime`，join 后 9–11 秒；Kin 全程未持械、未反击）——第 3 步 `INTERRUPTED / PLAYER_DEAD`。唯一一发让 `fight_back` 跑到（`runO`，tick 611）按内容返回 `FIGHT_THREAT_OUT_OF_REACH`（史莱姆尚未进 3 格；该检查与击杀之间约 4 秒，史莱姆从 4 格接近到近战正是这个跨度）。
- 计划形状被量着改了四稿（长扫→双扫→直进→三扫）；**"战斗窗口在 Kin 存活期内打开"这一格仍未取得**：转向烧时与史莱姆接近赛跑是当前的形状瓶颈，不是核心或桥的行为。

**下一发（更接近产品路径）**：`--autonomous` + 显式 `rules` 策略（如实标记来源），armed + front 史莱姆，让 reflex 在史莱姆进入 3 格的第一帧就选 `fight_back`（正是产品里会发生的路径），读 `details.weapon` 与击杀/脱离的世界读数；或把 front 距离常量收紧一档。**不声明**：武器选择/挥击/击杀的活体读数仍缺。

## 六之三十七、显式 rules 的自主场景两发（2026-10-06，runs `dd73ba42…`/Q、`1db02131…`/R；普通运行记录、非 sealed）

**入口侧（`run.sh` + 契约测试）**：`MINEKIN_DECISION_POLICY` 补进转发名单——raw demo 流现在可以把显式策略传进容器且由 CLI 校验、如实标记；不设＝产品默认（model），没有静默回退。

- **Q（有默认 goal）**：armed 夹具给的木镐**恰好把 demo 的默认目标"持有一把木镐"直接满足**——第一帧 `GOAL_ACHIEVED` 即收口（两件夹具互相打架的实例，按实记录）。逐字读数：`decision_policy: "rules"`、`model_enabled: false`、`model_calls: 0`——显式策略在 raw demo 流上如实标记。
- **R（空 goal：`MINEKIN_DEMO_GOAL_PRODUCT=`）**：10 步用满、`confirmed: 7`、`STEP_BUDGET_SPENT`、release `released:[186] unconfirmed:[]`：`break_seen_block` CONFIRMED → **`retreat` CONFIRMED ×2（危险反射对真实史莱姆开火）** → `collect_dropped` UNKNOWN ×3（既有瞄准散布）→ `turn_to` CONFIRMED ×2 → `break_seen_block` CONFIRMED → `collect_dropped` CONFIRMED；每步 `source: local_reflection`。**`fight_back` 未被反射选中**（史莱姆在场、retreat 出现而 fight 未出现；资源树干也在场分了刺激）。下一发把树干关掉（`MINEKIN_DOMAIN_RESOURCE_TRUNK=`）让 slime 成为唯一分叉对象、并压小步数预算，继续收 `fight_back` 的 `details.weapon` 与挥击读数。
- **S（树干关掉、步数 6）**：`retreat` CONFIRMED ×2 → `turn_to` CONFIRMED ×2 → `break_seen_block` CONFIRMED → `collect_dropped` CONFIRMED → `STEP_BUDGET_SPENT`（confirmed 6，全部 `source: local_reflection`）——**仍未被反射选中 `fight_back`**：威胁在场、生命≥13 的条件下 reflex 先退后采，冲突分叉（退/打）按当前规则的实际行为如实记录。武器握持的活体读数由此从"场景调参"转入**产品行为问题**（reflex 的打/退分叉判据，或走 model 策略路径在好窗口取）；不再是 harness 或场景的缺口。
- **不声明**：武器选择/挥击/击杀的活体读数仍缺。

## 六之三十八、修复后 harness 上的 3×3 真实模型一发（2026-10-06，run `7dfa0d6d…`；普通运行记录、非 sealed）

`tools/run_real_model_demo.py`（`--timeout-ms 20000`、木镐×1、peaceful、候选 profile、归档 `3af73a9d…`；发前健康探针 3.5s/3.2s）：**模型驱动出真实动作且全部 CONFIRMED——`break_seen_block`（tick→）与 `collect_dropped` 两步 `source: model`**；第 3 次决策调用再次撞上端点停滞窗口（两次尝试各 20s 无响应头，`elapsed_ms: 41089`、phase `open`），按名 `TIMEOUT` 停；`model_calls: 3`、spent 28、`goal_met: false`、release `asked:[182] released:[182] unconfirmed:[]`。**结论与既往一致**：模型闭环在本构建上推进到多步真实动作，3×3 终产物收口仍被端点窗口的间歇停滞限制；有界重试与具名停止按设计工作。**不声明**：3×3 闭环仍缺；候选字节未封存/登记。

## 六之三十九、`fight_back` 的窗口内等待落地并在活体上行使（2026-10-06，`fd1286e`，run `runU`；普通运行记录、非 sealed）

**动机**：计划/模型选中 `fight_back` 时，跳跃中的史莱姆常恰在 3 格之外 → 立即 `FIGHT_THREAT_OUT_OF_REACH` → 序列在第一步非 CONFIRMED 处停下（修复前战斗四发的共同死点）。**实现**：`fight_back` 在"有可见身体但不在攻击距离"时，用**自己的步窗**等待最新读数把目标带进 3 格（`_outlive_client` 包住 `wait_until`）；带进后从**那一帧**取几何与目标继续瞄准/挥击；窗尽仍无 → 同一个具名拒止，决定落在最新读数上（"等待用满整段租约，词才算挣到"）。**单测**新增两格（进入即挥击：红转绿；始终不入窗：按名拒止且零输入）+ 既有即距单元全数不变；全仓 pyright 0、ruff 0/0、相关 311 项绿。

**活体（run `runU`，armed + front 史莱姆 + normal）**：`turn_to` CONFIRMED ×3（551→562、640→651、739→750）后，`fight_back` 于 **pre_tick 849 以 `FIGHT_THREAT_OUT_OF_REACH` 拒止——等待真的被行使（~99 tick ≈ 5s 的窗口被用满**，非此前的即刻拒止）；本发史莱姆在整个窗内未进入 3 格（且与前几发不同，未击杀 Kin——接近行为有发间变异）。协作停止、`STOPPED_ON_REQUEST`、`the plan concluded (4 step(s) recorded)` 均干净。**武器握持读数仍待一发"史莱姆在窗内进 3 格"的活体**；机制侧已按设计行使。**不声明**：`details.weapon` 与挥击/击杀的世界读数仍缺。

## 六之四十、武器握持在活体上被行使；挥击被跳动靶的按门拒止（2026-10-06，`runV`，步窗 15s；普通运行记录、非 sealed）

计划改早（`[turn, fight×5]`，`MINEKIN_DEMO_STEP_SECONDS=15`）。客户端日志逐秒（`00:01:13` join，前有**自然被动生物在场**：`16 entity candidate(s) … 15 confirmed visible`）：
1. `00:01:14` `turn_to` CONFIRMED（aim 0°/-18° 到达）。
2. `00:01:15` **`bridge selected hotbar slot 1`** —— **武器表在活体上选对了：槽 1 = 石斧（9），不是槽 0 的木镐（2）**；随后 aim `9ec44e72…` 到达 8.59°/-14.33°。
3. `00:01:16` `bridge pressed move.forward`（持键追击）→ 每帧重瞄 stepping（俯仰 +20°/步）→ **`bridge refused mine 9ec44e72…: MINE_TARGET_NOT_AIMED`**——**按下攻击键的那一帧客户端准星上不是该实体**（史莱姆跳离射线；第十段已具名的"跳动靶"闸门在同帧复现）。
4. `00:01:17` 松 move.forward、`applied mine (mining=false)`——按键收尾干净、从未真正挥出。
5. `00:01:20` **`minekin was slain by Slime`** —— 等待/瞄准期间被史莱姆打掉的血把 Kin 打死；步结果 `INTERRUPTED / PLAYER_DEAD`。

**按实登记**：**握持机制（选表、按下标、切至手）已在活体行使并留下客户端逐字读数**；`details.weapon` 的 CONFIRMED 行仍缺，因为挥击未落地且步未确认。两个**具名战斗质量缺口**由此成为下一张卡的输入：①**按门与跳动靶**——按下瞬间的准星点名失败是当前的命中瓶颈（"按住期间每帧重瞄"救不了按下帧本身；是否在有界窗内允许有限次重按是产品决定）；②**交战节奏**——站在 3 格圈里等/瞄的数秒里换血是负交换（对 16HP 大史莱姆石斧 9/击本应两击收口，但首个按下就被跳开）。**不声明**：击杀/挥击 CONFIRMED 读数仍缺；近身 143 族已在六之三十五更正，与本发无关（本发死亡是 `Slain by Slime`，真实的游戏死亡）。

## 六之四十一、S0-C 两格补齐：仍存活客户端的 watchdog 松键，与非空失效的显式恢复（2026-10-06，普通运行记录、非 sealed）

`D-SESSION-RECOVERY-001` 的两格活体读数本发到手，另修掉一个让第二格在代码里无法出现的真实缺口。

**一、仍存活客户端的断连/watchdog 松键（静默探针）。** run `a12f73f67e1d4276ae947d7362f69b96`（卷 `minekin-local-demo`，kin `kin-local-demo`，scripted hold/look 14s + turn 45°，`MINEKIN_DOMAIN_SILENCE=1`——harness 在 Kin 走动后给 Core 整进程 SIGSTOP，会话本身存活）。客户端 `latest.log` 逐字：

```
[00:20:32] bridge pressed move.forward
[00:20:32] bridge applied 53bd95e6…: holding [move.forward]
[00:20:32] bridge turned the view by 45.0 yaw, 0.0 pitch degrees
[00:20:35] bridge released move.forward
[00:20:35] bridge released input after TIMEOUT          ← Bridge 自己的 watchdog（3×500ms）
[00:20:39] bridge released 0 input(s) after CORE_REQUEST (EXPLICIT)
```

- `00:20:35` 那条是 **Bridge 本地 watchdog 的松键**：Core 无声，没有任何人告诉它松键（契约 §12 的最终保障）。harness 的走动等待以"先静默、后停下"为门（`silenced=1` 才计数），同发逐字打出 `domain: the server saw the Kin walk and stop`；
- `00:20:39` 的那条是**恢复后的 Core 自己**发的显式释放：晚到 4 秒、释放 0 个输入——**先松键的是 watchdog，不是 Core**，这一对照就是本格的判据；
- 全程客户端日志零 `failing closed`、零 `Disconnected`/`lost connection`：**客户端活着**；收尾 `release released:[183]/unconfirmed:[]`、`outcome STOPPED_ON_REQUEST`、`input_release_failed:false`，`client_exit_code 143` 是 harness 对 scripted run 收尾的自停（既定形状）。

**二、非空失效的显式恢复。** 先修缺口：§8 的 outbox 承诺（"先记意图、再做效果"）此前**只有 `START_CLIENT` 一个效果真的开过**（`kin-local-demo` 全部 17 行 outbox 皆然；恢复表的 `INPUT_LEASE` INVALIDATE 行只有单测在空转）——也就是说"持键中崩溃"对 reconcile 结构性不可见。修复（本发提交）：`present_the_plan` 在发第一条租约命令**之前** `open_effect(INPUT_LEASE, idempotency_key=lease_id)`，由 `release_inputs` 在释放真正发出后 settle（发送抛错则**有意留开**——键可能还在按住；任何命令都未发出而被拒/断的早退则当场 settle）。先红后绿：RED 时逐字 `assert ('INPUT_LEASE', 'pending') in [('START_CLIENT', 'completed')]`；新增两钉（持键中 pending/收尾后 completed；释放未发出的场景故意留 pending），并给 `test_a_release_the_channel_refuses_leaves_no_answer` 补上留开断言。CI 门（uv 口径）：pyright 0/0/0、ruff 0、format 512 干净、pytest 4139 passed / 2 skipped。

活体两连跑（卷 `minekin-local-demo2`，kin `kin-3x3-fresh-20261002`，候选 bundle profile）：

1. **A（`c050372f4f204d54bd010cbf50753172`，`MINEKIN_DOMAIN_KILL_CORE=1`，持键 14s 中 SIGKILL runtime）**：harness 逐字 `the runtime is gone; the Bridge should let go`、`the Kin left the game after the Core was killed`；客户端逐字 `bridge is failing closed (IPC_LOST)`、`bridge released move.forward`、`bridge released 1 input(s) after IPC_LOST`、`bridge is cancelling the client's connection`（socket 真断，IPC_LOST 松键）。被杀 run 在账本上留下的逐字：`outbox 0c8a144eb684468fa389b6801ff32e0b | INPUT_LEASE | pending | 2f15bb1c1e75466180f14dc3540c1819`。
2. **B（`ef7a63ea28884d24b89243853279ccb4`，同根干净重启）**：run document 逐字 `"recovery": {"invalidated": ["0c8a144eb684468fa389b6801ff32e0b"], "schema_version": 1, "status": "reconciled", "waiting": []}`——**非空 `invalidated`，且 id 与被杀发留下的那行完全同一**；该行随后 `completed`。B 自身正常跑完：走动、`release released:[178]/unconfirmed:[]`、`STOPPED_ON_REQUEST`。被杀客户端的 process 标记按 `/proc` 判为已死，新 run 未被 `OLD_CLIENT_UNPROVEN` 拒。

**按实/不声明**：四路区分（正常 stop／重启核对／异常断连／非空失效恢复）至此四格皆有本构建活体读数，其中"异常断连"现有两枚形状（IPC_LOST 松键、仍存活客户端 watchdog 松键）；不据此改判 PROCESS-RECOVERY-001（残留进程自动处置仍是 BLOCKED_DECISION，只检测/报告）。普通运行记录、非 sealed；`INPUT_LEASE` 的 RELEASE_ALL/CONNECT_WORLD 等其它效果行仍无活体开单者，保留具名待办。保留具名缺口：运行中的计划与 stop watcher 未赛跑（追加五登记），列为下一卡。

## 六之四十二、运行中的计划与 stop watcher 赛跑：中途停止=中断+单次释放（2026-10-06，run `e0c74612…`，普通运行记录、非 sealed）

`D-SESSION-STOP-DURING-PLAN-001` 收口。**先修的真实缺口**：`supervise_session` 的分支处置循环**内联 await** 每个 handler——而 skill plan 的 handler 是整个计划；计划一跑，循环就停在 `await answer()` 上，stop watcher 提交了完成也没人看，`on_stop_request` 要等计划自己结束才轮到。操作者停运行中的计划因此走硬路径：计划继续按自己的窗口驱动客户端，释放要么晚到、要么落在停止器已经杀掉接收者的通道上（两次 sealed 运行 `input_release_failed` 的形状）。

**修复（两半，本发提交）**：
1. `session_runtime.py`：**每个被触发的分支由自己的 task 应答**（answer task），循环在应答运行期间继续监督；读者/客户端结束的 `break` **延后**（`ended` 集合 + `if ended and not answers`）——计划保留内联 await 时代那份有界的收尾宽限，而 stop 的应答不再排在它后面。非传输异常仍按原语义从循环抛出。
2. 计划可被停：`WorldSkills.check_body_interruption` 更名为 `check_interruption`（语义变了，名字跟上），除死亡外还检查 `stop_requested`，抛 `SessionStopRequested(action_id)`——**在所有读数经过的地方被检查**（步边界、`observed` 谓词、两份等待循环），所以追踪/格斗/行走会在窗口内被中断，而不是窗口走完；`skill_plan.perform_skill` 把它映射成 `INTERRUPTED / SESSION_STOP_REQUESTED`（action_id 随行），序列在该步停下。`session.py` 的 `WorldSkills` 构造处接 `stop_requested=lambda: asked_to_stop[0] is not None`（watcher 的 cell 是唯一诚实的来源）。

**先红后绿**（3 新 + 1 延长）：受控监督级"30s 窗口的计划中途被停 → 回执先到、计划以 `INTERRUPTED/SESSION_STOP_REQUESTED` 收尾、恰一次 RELEASE_ALL"（RED 时回执要等计划的 30s 窗口走完）；世界技能级"chase 被停中断"；skill_plan 级"操作者停止的步骤以 INTERRUPTED 收尾、序列停在该步、action_id 随行"；release 发不出去时租约效果有意留开（上一发那张卡）。门（uv 口径）：pyright 0/0/0、ruff 0、format 512、pytest 4144 passed / 2 skipped。

**活体（`--skills` 长计划 + 途中另一个进程的 `session stop`）**：卷 `minekin-local-demo2`、kin `kin-3x3-fresh-20261002`、候选 bundle profile、每步窗口 45s（`MINEKIN_DEMO_STEP_SECONDS=45`）。宿主在 `the session is playable` 后约 4 秒从**另一个进程**发停（`docker exec … env MINEKIN_HOME=/data MINEKIN_KIN_ID=… python -m minekin_core session stop`，stop 回执逐字 `release: {"asked": [180], "nothing_held": [], "released": [180], "unconfirmed": []}`、`terminated: [180]`）。run `e0c7461200274eb5bcaf3a6ff8d2cc41`（server run 目录 run-164，session `cab6a307…`）的 run document 逐字：

```
outcome STOPPED_ON_REQUEST | skill_stop collect_dropped | input_release_failed False
step: turn_to CONFIRMED
step: break_seen_block CONFIRMED
step: collect_dropped INTERRUPTED SESSION_STOP_REQUESTED (action_id ee48578c…)
```

客户端同发的关键三行：`02:23:57 bridge pressed move.forward`（第三步的追赶起步）→ `02:24:00 bridge released move.forward` ＋ **`bridge released 1 input(s) after CORE_REQUEST (EXPLICIT)`**——不满 45s 窗口的 3 秒处、客户端还活着时，松键已由核发请求、被 Bridge 确认；全程无 `failing closed`、无 `cancelling`。域内 harness 的收尾 `session stop` 随后如实报 `released: []`（已无可释放——没有第二次释放）。**按实**：中断点是"读数经过的地方+等待循环的轮询节奏"，已发出的单条命令至多再按一拍走；步与步之间的停由下一步的边界检查兑现（同样记为 INTERRUPTED）。普通运行记录、非 sealed。

## 六之四十三、模型跑的第二次同形读数与一次环境中止（2026-10-06，run `6b55b430…`，普通运行记录、非 sealed）

**背景**：端点单发探针健康（`elapsed_ms: 5203`，`source=model`）→ 立即启动有界模型跑（`tools/run_real_model_demo.py`，48 步、`--timeout-ms 20000`、cap 10000、peaceful、木镐×1、kin `kin-policy-live-3x3-c`、候选 bundle profile、`MINEKIN_RUNNER_FORWARD_ENV` 路径）。

**环境中止（先记全）**：后台监督进程被平台内存守护 SIGKILL（提示词面：系统内存紧张时的既定保护，明说不是命令自身失败，并要求不再自行重启该运行）。**容器内的 demo 会话未受影响，继续跑完**；发现容器仍活后，以另一个进程协作停（`session stop`）并收尾，容器随 `--rm` 消失。

**读数**（run `6b55b430940548b9ba205942d7d50c6c`、server run 目录 run-165、session `1472dd33…`、步窗 20s）：
1. 第 1 步 `break_seen_block` **CONFIRMED**（`source: model`，理由逐字 "I am aimed at an oak log and need wood to begin crafting a wooden pickaxe."，tick 582→731）。
2. 第 2 步 `collect_dropped` **CONFIRMED**（`source: model`，理由逐字 "The oak log just dropped nearby and must be collected before crafting planks."，tick 731→841，details `steps: "2"`）。
3. 第 3 次决策两次尝试无响应头（`elapsed_ms: 41639`、`phase: "open"`）→ 心落 `HOLD`＋`model_refusal: "TIMEOUT"`、`stop_reason: "TIMEOUT"`、`goal_met: false`、`model_calls: 3`、`model_spent_micro: 26`。

**按实/不声明**：第三次决策期间本侧为回收环境发过一次协作停（回执逐字 `release {"asked":[187],"released":[187],"unconfirmed":[]}`、`terminated:[187]`——客户端在**活通道**上先松键、后被杀，这是停止路径的又一枚确认，但它出自环境回收、不是本卡的一次干净停止读数）；domain 随后读到自主循环自己的终局（"the autonomous loop reached its own verdict"）、收尾 `session exited 0`、`outcome STOPPED_ON_REQUEST`、`input_release_failed: false`。**这是一发部分读数：终局与清理竞争，不作为干净闭环；3×3 终产物缺口不变**。与上一发 `b00524d8…` 同形：模型驱动真实两步后撞约 41s 端点停滞按名 `TIMEOUT` 停。**本卡活体半边因环境（内存守护）不再自行重跑，等操作者指示；期间推进不依赖该跑的工作。**

## 六之四十四、被堵住的一步会跳：approach 与 collect 的受阻反应（2026-10-06，单元面交付；活体待窗口）

**缺口（真实、通用）**：两个走向目标的走法都不会察觉"这一步根本没动"——`approach_entity` 每步重测距离但受阻只是白烧一步，直到步数/窗口用尽后含糊地报 `APPROACH_NOT_CONFIRMED`；`collect_dropped` 会数停滞但只以重新瞄准作答，对着墙重瞄不会更近。而这个游戏给每个行走者的标准答案一步就有：**按住跳键走一步（跳上/越过一格台阶）**。

**交付（先红后绿）**：
- `_send_walk` 增 `jump` 参数（`MoveInput.jump`——脚本 hold 的 `--hold-jump` 走的同一个字段，协议两肩早已在位）；`_walk_toward` 增 `hop`（该步按住跳键，随前进键同一次松键放掉）。
- **受阻判据**：一步收窄的地面距离 < `WALK_HOP_STALL_BLOCKS`（0.1 格）即"没动"——半途读数也有一整步的收窄，所以这是墙不是慢。`approach_entity`：第一个受阻步武装跳（下一步带 jump），**连续两个受阻步**（第一跳没清掉）按名 `APPROACH_PATH_BLOCKED` 收口（details 带 steps/jumps/distance），不再对墙走到窗口尽头。`collect_dropped`：第一次停滞修正（沿用其既有 `stalled` 计数）即武装跳，原有 `COLLECT_APPROACH_STALLED` 的收口不变。
- **读数只在真的跳过时才写**：`details.jumps` 仅在 >0 时出现（未遇阻的走法形状一字不动）。
- 测试 3 新（RED 逐字 `KeyError: 'jumps'`）：approach 受阻按名收口且第二个 MOVE 逐字 `jump=True`、跳后收窄即 CONFIRMED（`distance_blocks "2.00"`、`jumps "1"`）、collect chase 首次停滞后的修正步 `jump=True` 且拾取确认。四套件 362 passed；门（uv 口径）：pyright 0/0/0、ruff 0、format 512、全仓 pytest **4147 passed / 2 skipped**。

**按实/不声明**：本发是**单元面交付**——尚无活体场景（Kin 与目标之间放一格台阶/矮墙）；真实游戏验证与其它活体工作一起被环境（内存守护后的暂停约定）推迟，恢复后有界补取（判据：jump 帧逐字、位置读数越过台阶、必要时 `APPROACH_PATH_BLOCKED` 的负例）。`retreat`（向后退）尚未接入同一反应，列为下一小步。

## 六之四十五、retreat 也跳：向后退的被堵步与按名收口（2026-10-06，单元面交付；活体待窗口）

**缺口**：`retreat` 是"一步一呼"的逃逸——一步没动（背后是墙）时它把整个窗口等完，报含糊的 `RETREAT_NOT_CONFIRMED`；而 approach/collect 在上一发已经有了对一格台阶的通用答案（跳）。

**交付（先红后绿）**：把单发式的"等一个已移动的帧"改成**逐片读帧的循环**——每片 `RETREAT_STEP_SETTLE_SECONDS`（1.2s，过一条 Bridge 上报周期，不让"快到了的帧"被误当沉默），帧谓词只问"比已见更新"，移动与否由技能自己判：
- 新帧**显示移动** → CONFIRMED（形状不变；用过跳才写 `details.jumps`）；
- 新帧**显示原地** → 世界拒绝了这一步：发**一跳**（同一前进键 + `jump=True`，时长 `min(hold, 剩余-0.8s)`、下限 0.2s，随前进键同一出口释放），然后继续读帧；
- **跳后又一个原地的新帧** → 按名 `RETREAT_PATH_BLOCKED`（details：hostile/bearing/hold_seconds/jumps/newest_checked_tick）；
- **没有新帧** → 仍是 `RETREAT_NOT_CONFIRMED`（沉默与拒绝是两件事，各自有词）。

**先红后绿**：2 新（跳后放行→CONFIRMED＋`jumps "1"`；跳后仍原地→`RETREAT_PATH_BLOCKED`、`post_tick 130`）＋1 旧钉按其设计意图更新（`test_retreat_reads_unknown_when_the_body_never_moved` 现在逐字断言第二跳的 MOVE `jump=True`——原来的单步 `[1.0, 0.0]` 形状正是被本卡改变的行为）。RED 首跑逐字 `KeyError: 'jumps'`；调试中发现测试侧的旧 admission 习惯（release 帧也吃队列）会让跳被跳过——新测试按"只有 hold 帧吃队列"钉住。四套件 364 passed；门（uv）：pyright 0/0/0、ruff 0、format 512、全仓 **4149 passed / 2 skipped**。

**按实/不声明**：连续两发 nav 交付均为**单元面**；真实游戏场景（背面矮墙）与 3×3 窗口一起等环境窗口恢复后补取。`fight_back` 的接近与 `retreat` 的命名 hold 变体天然共享同一读帧循环（hold 变体在有跳时也会走同一路径），未单列。

## 六之四十六、连接尝试也是账本上的效果：发送前开单、结论时关闭（2026-10-06，单元面交付；活体待窗口）

**缺口**：§8 的效果开单者此前只有 `START_CLIENT` 与 `INPUT_LEASE`；**连接尝试**（`ConnectWorld`，恢复表的 `CONNECT_WORLD`＝INVALIDATE 类，"它所属的 generation 已结束"）在账本上没有痕迹——崩溃在连接期（局面最含糊的一段：Kin 可能在世界里，也可能不在）的 run 对 reconcile 不可见。

**交付**：`on_ready` 里 `connections.begin` 与命令构造之后、**`send_control` 之前** `open_effect(CONNECT_WORLD, idempotency_key=command.request_id)`；发送抛错（命令从未离开）当场 settle 后重抛（与租约同一形状）。结算点四处，全部收在一个 `settle_connect_effect()`：
1. `on_connection` 的三个**结论**状态——`PLAYABLE`（世界收下了 join）、`DISCONNECTED`、`FAILED`——在事件记录**之后**结算；`JOIN_SEEN` 等进度报告**不**结算（尝试仍在飞）；
2. `on_connection_deadline`：cancel 发出、generation 关闭之后；
3. `on_wind_down`：一次干净收尾不能把意图留下（只有崩溃才留——那正是下一次 reconcile 的活）。

**先绿后突变（本轮实现先行，用变异证明测试会咬）**：2 新测试（连接帧在线上时逐字 `("CONNECT_WORLD","pending")`、`JOIN_SEEN` 后**仍 pending**、`Playable` 后 completed；断连终态后 completed）；共享一个"把连接命令推上线"的测试助手上半段。两个变异逐一验证：①抽掉 open（`connect_effect[0] = ""`）→ 首断言按名红；②抽掉 playable/DISCONNECTED/FAILED 的结算块 → completed 断言按名红——原样恢复后绿。测试首跑暴露真实时序：事件先落账、结算紧随其后，因此断言等的是**outbox 自己的** completed 行而不是事件的到达瞬间（已写进注释）。门（uv）：pyright 0/0/0、ruff 0、format 512、全仓 **4151 passed / 2 skipped**。

**按实/不声明**：单元面；活体（真实连接期杀进程 → 下一次启动 `invalidated` 含该 id）与其余活体项一起等窗口。`RELEASE_ALL`／`STOP_SESSION`（RETRY 类）的"重放＝下一次 wind-down 的释放"语义触碰重启断言（`waiting` 须空），仍列**待设计**，不随本卡代做。

## 六之四十七、走到一个地方：move_to 的通用执行器与计划面（2026-10-06，单元面交付；活体待窗口）

**缺口（S1-PERCEPTION-NAV 具名的"短/长目标坐标"）**：技能表里能追实体、能采掉落物，但没有"走到一个坐标"——模型/操作者无法让 Kin 去一个它记得或被告知的地方。

**交付（先红后绿）**：
- `WorldSkills.move_to(x, z)`：位置取自客户端自报的 `self_state.x/z`（retreat 用来测位移的同一对读数），每步由"我现在在哪"与目标重算朝向（`angle_to_degrees`）、`_aim_until_arrived` 后走一步——**同一个受阻跳反应**（一步没收窄就跳，连续两受阻步按名）；到达＝一条读数落在 `MOVETO_ARRIVAL_BLOCKS`（1.0 格）以内。按名拒止/收口：`MOVE_TARGET_INVALID`（非有限/超世界跨度）、`MOVE_POSITION_UNKNOWN`（读数没说位置——缺席不是原点，`_horizontal_position` 的 None）、`MOVE_SCREEN_OPEN`、`MOVE_TARGET_TOO_FAR`（>64 格：一次有界差事不是长征）、`MOVE_PATH_BLOCKED`（跳没清掉）、`MOVE_NOT_CONFIRMED`。details 走既有字段风格（target/distance_blocks/steps[/jumps]/newest_checked_tick）。
- 计划面：`SkillCall` 增 `x/z` 字段；`_REQUIRED["move_to"]=("x","z")`（都必填、无默认；`_DEFAULTED`/`_ALTERNATIVES` 补空行——三表按名索引）；解析器按既有 `_number` 取值；`_dispatch` 路由到 `move_to`；`skill_capabilities` 增 `{MOVE, AIM}`；`skill_parameters` 按该模块"全名字都有行"的契约补 `x/z`（±30M 界）。
- **有意不做的**：**暂不把 move_to 放进模型的可选集**——摘要里还没有"值得走去的坐标"（记忆/地标数据未落地），提前上架只会邀请模型编造坐标；执行器与计划面先立好，等 S2 记忆给它意义。写在上架处的理由随卡记录。

**先红后绿**：3 新执行器测试（走到·按位置确认 `5.7→"0.30"`；四种按名拒止；受阻跳后按名收口）＋2 计划层（解析两坐标、缺 z 按位置拒、dispatch 路由不落尾）。**同批暴露的既有测试 flake 一并修**：真跑停止那条测试的"之后无帧"断言把心跳帧当成了命令帧（控制频道与心跳共用；整套满负载时抓到）——改为排除 `HEARTBEAT_TYPE` 后断言。门（uv）：pyright 0/0/0、ruff 0、format 512、全仓 **4156 passed / 2 skipped**。

**按实/不声明**：单元面；活体（真实世界里走到一个坐标、含矮墙一跳）与其余活体项一起等窗口。

## 六之四十八、上次会话的松键事实：从同一本账里读出来（2026-10-06，单元面交付）

`read_last_session`（恢复包 `last-session-v1`）的 `record.input_release` 此前一律写 `"unknown"`——而**同一本账里就有同一 run 的租约事实**。本发把它读成三种如实值（先红后绿）：
- `nothing_held`：该 run 从未 `InputLeaseGranted`（没有键需要松）；
- `released_recorded`：有租约且 `InputReleased` 已记录——**"recorded"是准确的词**：账本记的是释放命令已发出，Bridge 的确认在停止回执里、不在账本里（模块 docstring 同步写明，旧纪律"STOPPED 不等于已确认松键"原样保留）；
- `not_released`：有租约、没有释放记录——**下一会话最需要的那一格**：键可能在账本停下时还按着；
- 解析失败/读不到：仍 `unknown`。

两条查询与记录行同源同纪律：`source='CORE' AND trust_class='CORE'`（伪造的 UNTRUSTED 释放行不能翻转答案——有专门测试），且只认**该 run 自己**的租约事件（另一起 run 的释放不代答——有专门测试）。测试 3 新＋1 旧钉按设计意图更新（无租约的旧夹具从 `unknown` 改判 `nothing_held`）；邻套件 199 绿；门（uv）：pyright 0/0/0、ruff 0、format 512、全仓 **4158 passed / 2 skipped**。消费面（模型 offer 的 `session_history`、run document、Gateway 只读投影按值透传）不受破坏。

## 六之四十九、恢复包的名字：上次会话在哪个世界（2026-10-06，单元面交付）

**交付**：`read_last_session` 的记录新增 `server_profile_id`——取自**该 run 自己**的 `AuthPolicyFrozen` 事件（同租约事实的纪律：最新一条、`source='CORE'`/`trust_class='CORE'`、payload digest 校验、值收进 profile-id 的形状 `[a-z0-9][a-z0-9._-]+`）；没冻结过策略的 run（无世界）读作空串，伪造/解析失败同样落空。调用方（`mind_for_run` 由 `on_run_skills` 传 `target.profile_id`）说得出当前 profile 时，`current_world_applicability` 给出 `same_profile`/`different_profile`；任一侧不知道就保持 `unknown`（**不猜**）。契约 §启动自我包 的"当前服务器/世界命名空间"由此从"知道上次在哪个世界"开始。

**先红后绿**：2 新测试（同名/异名/未名三态；伪造的 UNTRUSTED 行不落名）＋1 旧钉按设计意图更新（无 auth 事件的夹具读作 `""`）。文件 17 绿、邻套件 232 绿；门（uv）：pyright 0/0/0、ruff 0、format 512、全仓 **4164 passed / 2 skipped**。

**同批所有权观察（按实登记）**：本轮开工时发现**另一位执行者**已在 `992c92a` 之上落下并推送 `60ad043`（把我的 `input_release` 内联布尔换成 `_recorded_input_release`：digest/generation/顺序校验，"两枚控制端反例：损坏与乱序的释放行被报成 released_recorded"）。核验：其提交与我的在工改动**兼容**（同 helper 名、同语义加严），无覆盖损失；协调时 `ListAgents` **无在场会话**（对方已退出），本卡在其加严后的形状上继续（server_profile_id 走同一纪律），未改动其逻辑；在工测试改动保留、未与其提交冲突。

## 六之五十、记忆子系统第一格落地：目标域情节召回（2026-10-06，单元面交付）

**设计先行**：新增 [记忆子系统实施设计](../docs/memory-gateway-implementation-plan.md)（本仓库把契约落地的顺序、形状、切片与消费方——切片 A 立即可建、B 需写者治理、C 等社交/地标面；含"现状=代码核验"清单与明确不做项）。按其切片 A 同发实现：

**写侧（核验修正）**：`SkillStepRecorded` 的 payload 此前不带产物，按产物检索无从谈起——`SkillStep` 增 `product_id`（构造自 `SkillCall.product_id`，同时进步骤文档），计划路径的 payload 直接取之、自主路径取该步 intent 的 `product_id` 参数（空则空）。先红后绿钉住步骤文档形状。

**读侧**：新 `adapters/sqlite/goal_history.py` 的 `recall_goal_history`——确定性键（kin + 非当前 run + `product_id` 命中）、位置倒序、有界（`SCAN_LIMIT=64`/`RECORD_LIMIT=8`/reason 240 字符），标出不变量：无锚 `no_anchor`、无命中 `not_retrieved`、无账 `ledger_missing`、损坏行跳过并计数（digest 校验），每条带 `run_id`/`position`/`observed_at_utc`/`source`/`trust_class`。

**消费方**：`mind_for_run` 把 `goal_history` 装进 `session_history`（目标存在给锚、无目标如实 `no_anchor`）——模型从此看得到"为这个目标最近试过什么、停在哪哪"（按技能聚合的 `skill-experiences-v2` 回答不了）。**不声明**：其决策价值（模型据此改道）需活体读数，等窗口；不写任何表、不改系统提示。

**测试与门**：6 新读侧（命中序/无锚/无账/损坏跳过计数/跨 run 隔离/界与省略声明/超长 reason 不携带）＋1 新写侧＋1 旧钉按设计意图更新（mind 包=检索包+切片）；**变异反证**：抽掉 digest 校验 → 损坏行测试按名红，恢复即绿。门（uv）：pyright 0/0/0、ruff 0、format 515、全仓 **4171 passed / 2 skipped**。

## 六之五十一、模型亲手合成成功的第一行：破→拾→合成木板 CONFIRMED（2026-10-06，run `dbb19cfc…`，普通运行记录、非 sealed）

**背景**：端点探针健康但偏慢（首试 8.6s 超时、重试 14.1s 成功，`source=model`）→ 立即起有界模型跑（`tools/run_real_model_demo.py`：48 步、`--timeout-ms 20000`、cap 10000、peaceful、木镐×1、kin `kin-policy-live-3x3-c`、候选 bundle profile）。本轮起，模型 offer 首次携带记忆计划的**切片 A**（`goal_history`，本日 `b16553f` 接线）——本发读数里它如实为 `not_retrieved`（产物锚自本日起才有：旧行无 `product_id`；诚实空包正是设计行为），**该切片在真实 offer 里端到端走过一遍**。

**run `dbb19cfcc33b47368f6f91c7b3a6f9a3`（server run 目录 run-166）逐步逐字**：
1. `break_seen_block` **CONFIRMED**（`source: model`；args `{"expected_drop_item":"minecraft:oak_log"}`；理由 "The crosshair is aimed at a visible oak log, so breaking it is the direct way to start gathering wood for the pickaxe."；结果读数 tick=1363）。
2. `collect_dropped` **CONFIRMED**（`source: model`；args `{"item_id":"minecraft:oak_log","walk_seconds":3.0}`；理由 "Collecting the observed dropped oak log is the nearest prerequisite toward the wooden pickaxe craft plan."；details `steps:"1"`；tick=1572）。
3. **`craft_take_result` CONFIRMED（`source: model`）**——**本项目的第一个模型亲手合成成功读数**：args `{"quantity":4,"target_item":"minecraft:oak_planks"}`，理由 "Convert the single oak_log in inventory into oak_planks, the first prerequisite of the wooden_pickaxe craft plan."，details 逐字 `clicks:"recipe_fill+result_quick_move"`、`gui_open:"true"`、库存修订 1814→1858；tick=1858。配方由归档知识解析（模型给目标+参数，非逐物品链）。
4. 第 4 次决策：两次尝试共 41.2s 无响应头（`phase:"open"`）→ 心 `HOLD`＋`model_refusal: "TIMEOUT"`、`stop_reason: "TIMEOUT"`、`goal_met: false`、`model_calls: 4`、`spent 62`。

**收尾**：domain "the autonomous loop reached its own verdict; stopping on a live channel"；`session stop` 逐字 `release {"asked":[223],"released":[223],"unconfirmed":[]}`、`terminated:[223]`；`session exited 0`、`outcome: STOPPED_ON_REQUEST`、`input_release_failed: false`。

**按实/不声明**：3×3 终产物（立桌→开窗→镐）**仍未闭**——本发在木板之后撞端点停滞按名停，与计划无关；每发全新世界与背包（旧世界不延续），闭环需要一次窗口里连过 7-9 个决策。**已达成**：模型自主链的"破→拾→合成"三段全部由 `source: model` 选出并各自世界确认；`model_spent 62`、无 cap 拒绝、每步参数逐字在案。普通运行记录、非 sealed。

## 六之五十二、十三步的深跑：模型亲手造出工作台，以及"目标域召回"的活体修正（2026-10-06，run `908e2129…`，普通运行记录、非 sealed）

**run `908e2129018149fc8b00643ad10c3101`（run-168，修复后的第一发）：13 步里 11 CONFIRMED、1 INTERRUPTED、1 UNKNOWN。** 主控以只读卷上的同 run `SkillStepRecorded` 与 `AutonomousRunHalted.confirmed=11` 独立核对，纠正原文的 12；不由这次枚举推断“全项目迄今最好”。
1-2. `break_seen_block`＋`collect_dropped` CONFIRMED（理由逐字含 oak→planks→pickaxe 链）。
3. 第二根原木的 `break_seen_block` `INTERRUPTED/SKILL_PRECONDITION_CHANGED`（决策期间世界变了的失效闸，设计行为）。
4. `craft_take_result` **oak_planks CONFIRMED**（`recipe_fill+result_quick_move`，修订→1856）。
5. **`craft_take_result` crafting_table CONFIRMED**（"fits the current 2x2 grid using the 4 oak planks"）——**项目里第一个模型亲手造出的工作台**。
6. `close_screen` CONFIRMED（"close it so the held crafting table can be placed to open a 3x3"——它的理由已经把"立桌→开窗"写全）。
7. `turn_to` CONFIRMED；8. **`select_hotbar` slot 8 = crafting_table CONFIRMED**；9. `turn_to`（俯 44°，瞄地面）；10. `break` CONFIRMED；11. `turn_to`（仰 -44°，"sweep down to the previously seen crosshair cell"）；12. `break` CONFIRMED（"required 5 planks" 的理由——它在凑镐所需木料）；13. `collect_dropped` UNKNOWN。第 14 次决策 41.6s 端点停滞按名 `TIMEOUT` 停。
**收尾**：`released:[202]/unconfirmed:[]`、`STOPPED_ON_REQUEST`、`release_failed:false`；`model_calls:14`、spent 289。**按实**：立桌一步 **未发出** `use_target`（选桌在手后它转去补木料），3×3 终产物未闭；该步序（选桌→瞄地面→本该 use）在它自己的理由里有，但没被选中——留给节奏/策略面，不在本卡改。

**同发暴露并修复的记忆切片修正（活体找到，先红后绿）**：`goal_history` 按**目标产物**精确匹配——而一趟奔向木镐的 run 的步骤产物是原木/木板/工作台，于是"为这个目标试过什么"永远是空。修正：**按目标域召回**——写侧自主 payload 增 `goal_product_id`（取自 mind.goal），读侧匹配三路（步骤产物＝目标 ∥ 显式 `goal_product_id` ∥ 旧行当时写下的 `hold_<product>` 标签，仅对唯一产物生效、不会借邻域历史）；packet 锚类改 `goal_scope`、记录行带 `product_id`。测试 8 绿（2 新：目标域命中、旧标签容错）；邻套件 263 绿；门（uv）：pyright 0/0/0、ruff 0、format 515、全仓 **4174 passed / 2 skipped**。

## 六之五十三、目标域召回的活体首证与它的第一个缺陷（2026-10-06，run `de2eefb9…`，普通运行记录、非 sealed）

**背景**：上一发（六之五十二）把 `goal_history` 从"目标产物"改为"目标域"三路匹配（产物 ∥ `goal_product_id` ∥ 旧行 `hold_<product>` 标签）。本发（run `de2eefb994954a1daafc8c068a59c101`）是修正后的第一跑。

**首个"回忆内容"活体读数**：该 run 的 offer 里 `goal_history` 逐字 `status: "found"`——`records` 是**上一发（run `908e2129…`，13 步深跑）的真实步骤**、按位置倒序、只含木镐目标域：`collect_dropped UNKNOWN（COLLECT_AIM_NOT_CONFIRMED）`、`break_seen_block CONFIRMED`、`turn_to`、`select_hotbar`、`close_screen` 等各带 `run_id/position/product_id/source/trust_class`；`records_omitted_within_scan: 11`（扫到、非本目标域的行，如实计数）。**"为这个目标最近试过什么、停在哪"第一次以真数据进入模型 offer**。不声明它改变了本发决策（本发模型理由未引用历史；价值判定要更长的活体样本）。

**同发暴露并修复的第二个召回缺陷（先红后绿）**：`skipped_unreadable: 45`——扫描窗里大量旧行（脚本计划/战斗探针）的理由是长自由文本、超 240 字符界，被**整行丢弃**成"不可读"。真实历史因显示界而丢失（"unreadable"名不副实）。修正：**长理由截断携带**（`reason[:239] + "…"`，界仍成立、行不再丢，`skipped_unreadable` 归零）；`skill/result` 仍严格界（短令牌，超界即畸形）。旧测试按其设计意图改写为"截断而非丢弃"（RED→GREEN）。8 测试绿、邻套件 190 绿；门（uv）：pyright 0/0/0、ruff 0、format 515、全仓 pytest 绿。

**run 本体的按实读数**：`break_seen_block`→`collect_dropped`→`craft_take_result`（木板）三段 CONFIRMED（`source: model`），第 4 次决策 41.7s 端点停滞按名 `TIMEOUT`（calls 4、spent 61）；收尾 `released:[205]/unconfirmed:[]`、`STOPPED_ON_REQUEST`、`release_failed:false`。端点窗口本日总体上"2-3 步后 41s 停滞"的节奏未变；3×3 仍差"立桌（`use_target`）→开窗→3×3 合成"末段。

## 六之五十四、每条模型调用记录带上"这次问了多大"（2026-10-06，单元面交付）

**动机（活体读数逼出来的诊断缺格）**：本日四发模型跑的停车形状一致——`phase:"open"`、两次尝试合计约 41.6s、**零响应头**；而单发探针多数在数秒内成功（偶发两种：8.9s 超预算但重试即成，或两次全超）。要论证"停滞是否与请求体积相关"（对象：逐发增长的摘要——本轮起还多了 `goal_history` 记录），账本里必须先有**每次问了多少字节**这个数。

**交付（先红后绿）**：`CostRecord.request_bytes`（`record_call` 同步）；适配器在序列化 body 处取 `len(body)`，**成功/被拒/超时/传输失败各路径都落账**（失败经 `_CallFailed.request_bytes` 带出）；诊断文本原样（只加数字）；`last_model_call`、run document、账本投影随之携带。**测试**：成功调用的 `request_bytes` 逐字等于假端点**实际收到**的 body 字节数；超时重试那发的记录同样核对该相等（端点自己的视角钉住）；账本"无文本字段"不变式钉更新（新字段仍是数字）。调试中按实登记：`_account` 的签名更新漏了一处导致 30 红——修后全绿；字段形状钉与 mind 文档钉各按其设计意图更新。门（uv）：pyright 0/0/0、ruff 0、format 515、全仓 **4175 passed / 2 skipped**。**下一发真正停滞的读数将带字节数**——停滞与体积的相关性从此可用数字论证而不是猜。

## 六之五十五、被 reap 的一发的账本重建（2026-10-06，run `45416a38…`，普通运行记录、非 sealed）

**经过（按实）**：趁端点窗口起的一发模型跑，其**后台监督进程被内存守护 SIGKILL**（平台行为，非命令失败）；容器内会话自行跑完 420s 窗口并退出，**日志止于 reap 时刻**（写日志者是死掉的工具进程），读数改从**卷内账本只读重建**——`SkillStepRecorded` 逐步行 + `AutonomousRunHalted`：

- 步 1 `break_seen_block` **CONFIRMED**（`decision_source: model`，`model_usage.calls=1`）；
- 步 2 `collect_dropped` `UNKNOWN / COLLECT_APPROACH_STALLED`（calls=2）——**受阻跳反应在活体场景里的第一个"跳也没追上"的按名结局**（该发字节含 `fd1286e` 之后的全部修复与跳反应）；
- 步 3 `collect_dropped` `UNKNOWN / COLLECT_AIM_NOT_CONFIRMED`（calls=3，模型自选重试）；
- `AutonomousRunHalted`：`confirmed: 1`、`steps: 3`、`stop_reason: "TIMEOUT"`；`InputReleased(had_lease=true, reason=EXPLICIT)` 干净。
- **同发核验了两个新字段在真实会话里落账**：每步 payload 逐字带 `goal_product_id: "minecraft:wooden_pickaxe"`（目标域召回的写侧），与 `decision_source: "model"`。
**按实**：这发的 `request_bytes` 读数随 run document 一起死于被杀进程的 stdout，**不可恢复**——"第一枚带字节数的真停滞读数"仍待一次监督进程存活到停车的运行；容器已自行退出（无遗留）。该发不重跑（守护要求）。

## 六之五十六、战斗按门的有界重按：产品决定落地（2026-10-06/07，单元面交付；活体待窗口）

**产品决定（用户，2026-10-06 经 AskUserQuestion）**：按下攻击键的那一帧准星不在目标上（跳动靶跳开）时——**允许在同一有界窗内有界重按**（推荐项被采纳）；只在用尽后按名拒止（原因仍带 `MINE_TARGET_NOT_AIMED` 与尝试次数）。

**落地前发现的真实缺口（读线发现）**：桥对每条输入命令都发 `ActionResult`（状态＋reason_code，走 **事件通道**），而 Core 只把它们计成 `action_status_counts` 聚合——**没有任何地方记住"哪个 action 的哪个状态"**，所以发出挥击的技能永远不知道自己的按下被拒了（runV 的逐字拒止就此消失）。修复分三层：
1. **新 `application/action_outcomes.py::ActionOutcomeRegistry`**：`action_id → 最新 (status, reason_code)`，有界（64，重触顶到最新侧、溢出裁最旧）；`refused(id, code)` 按**精确名**匹配——同一 action id 承载该步所有输入，而 `MINE_TARGET_NOT_AIMED` 是 mine 处理器自己的词，走路/瞄准的拒止永远不会被当成挥击的。
2. **会话接线**：`_read_events` 的 ActionResult 分支在计数之外把 (id, status, reason_code) 写进注册表；`start_and_supervise` 每 run 建一个（可由调用方带入以观察）并同时交给 runtime 与 `WorldSkills`。
3. **挥击重按（`_swing_on_target`）**：**每次按下带自己的 action id**（结果归属不再靠猜）；按下后进入等待——ACCEPTED/STARTED/SUCCEEDED ⇒ 键持有（释放用该按下的 id，仍走具名出口）；FAILED/CANCELLED ⇒ 计一次拒绝，下一帧重新点名目标即重按，**上界 3 次**（`FIGHT_MAX_PRESS_ATTEMPTS`）；上界用尽 ⇒ 整步按名收口 `FAILED / MINE_TARGET_NOT_AIMED`（details 带 `presses`/`press_refusals`）；退出前的最后一帧也会读一次待决结果（最后一下的拒止不会被漏掉，末帧的接受也照样拥有释放）。无注册表的直接单元调用保持旧乐观行为（向后兼容）。

**先红后绿**：注册表 4 测试（最新/有界裁剪/重触/空值不记录）；技能 2 测试（三按两拒后第三下被接受 ⇒ CONFIRMED、`presses:"3"`、`press_refusals:"2"`、三次按下三个不同 id、只释放被接受的那下；三按全拒 ⇒ `FAILED/MINE_TARGET_NOT_AIMED`、`presses:"3"`、无释放）；会话 1 测试（假桥在**事件通道**发一条 FAILED `ActionResult` ⇒ 注册表逐字 `("FAILED","MINE_TARGET_NOT_AIMED")`）。调试按实：初版登记在错通道被丢（ActionResult 是事件不是控制）、`_read_events` 参数漏线致 NameError——都修后全绿。门（uv）：pyright 0/0/0、ruff 0、format 517、全仓 **4182 passed / 2 skipped**。**不声明活体**：召唤史莱姆的真实重按读数（runV 场景复刻）等活体线恢复后取；战斗质量缺口②（换血节奏）随重按落地复评。

## 六之五十七、承诺候选：模型可建议、网关按矩阵校验、按证据落账（2026-10-07，单元面交付；活体待窗口）

**缺口（记忆计划切片 B 的具名缺口）**：契约要求启动自我包装载"未完成承诺及期限"，而"承诺"在本仓**完全不存在**；LLM 可建议/网关校验的写者治理（记忆契约规则 7）此前只有设计没有落地。计划同时点了"无死码"要求：候选的**生产者（模型建议）、校验者（矩阵）、存储与消费者（恢复包装载）必须同卡**，否则任何一半都是无人认领的代码。

**交付（设计→实现）**：
1. **候选形状与矩阵（`domain/commitment.py`）**：模型答案可附可选 `commit: {text, due?, evidence_ref}`；四个具名拒止——`COMMITMENT_SCHEMA`（非对象/类型不符/多余字段；**多余字段即"越权"格**：schema 里没有能当权限使的字段，带未声明键的候选被按名拒绝而不是静默丢键）、`COMMITMENT_NO_EVIDENCE`（无引）、`COMMITMENT_UNBOUNDED`（空文本或超预算；text≤240 与 `goal_history.MAX_REASON_CHARS` 对齐、due≤64）、`COMMITMENT_UNKNOWN_EVIDENCE`（引用**不在这份 offer 实际展示过的见证集里**，逐字匹配、近错即错）。
2. **线（适配器与门）**：`Decision.commitment` 承载**未判决**候选；`compose_decision` 在秘密在场处先 redact 再限长（键名与值同规），**非对象值原样携带**给门（在适配器消失的字段永远无法被按名拒止）；假端点端到端钉住"回包 JSON→Decision 携带"，并把被引用的 `observation_ref` 从端点**实际收到**的 body 上核对（"见证是 offer 里有的"是事实而非声称）。择源：仅**被采纳的模型决定**携带候选——被拒的决定与规则步绝不携带（不合意的决定不是这只 Kin 的意图）。
3. **判与记（会话层）**：`_commitment_verdict` 纯函数——见证集＝请求的 `observation_ref` ＋上一会话记录的 `event_id`；接受 ⇒ `CommitmentRecorded`（text/due/evidence_ref/observation_ref）；拒绝 ⇒ `CommitmentRejected`（reason_code＋有界诊断：长度、消毒键名、引用回显；**绝不回显被拒文本**）。两者 `source=CORE`、`trust_class=MODEL_SUGGESTED`（新增 TrustClass 值：写入者是 Core、词句是远端的——读者不用追问检查是谁跑的就分得清）。存储＝**事件账本本身**（不建表）："未完成"目前＝全部已记录（没有完成事件就没有完成过滤），文档写明这是设计而非推断——完成事件出现时它是旁边的一条新行，历史不改写。
4. **读与装载（`adapters/sqlite/commitment_history.py`）**：`read_unfinished_commitments`（`commitments-v1`；扫描 64/记录 8，digest 校验、坏行跳过计数、长文本省略号截断而不丢行——goal_history 的教训前置应用；`reading_rule: remembered_intent_revalidate` 随包）。`mind_for_run` 挂进 `session_history["commitments"]`（**含本 run 自己的行**：重读 offer 时 Kin 看得见三步前对自己许过的诺）。系统提示加一条纪律（意图≠现状≠许可）＋答案形状文档化可选 `commit` 字段。
5. **台账面**：gateway 时间线为两种新事件补读法（`decision/applied` 与 `decision/rejected` 及 detail）——**覆盖测试当场把它抓红**（"每条 session 事件都要有时间线读法"正是它的存在意义）。

**先红后绿**：域矩阵 8＋组合面 2＋假端点 2＋心携带 2＋判据 5＋读侧 7（含**真 `SessionEventLog` 写入→新读者读回**的整路：重启后承诺仍在，因为它是账本行而不是会话状态）＋gateway 1。调试按实登记：历史钉按其设计意图扩展（挂载点＋1）；pyright 严模下 `Mapping` 收窄致 27 错——依房规 `cast` 收窄后 0/0/0；gateway 覆盖测试抓红一次（新事件缺读法）——那正是它该做的。

**按实/不声明**：单元面。**不声明活体**：真实模型在跑里真的附 `commit`、以及下一会话真的"记得但要重验"的读数——等活体线恢复后取。门（uv）：pyright 0/0/0、ruff 0、format 522、全仓 **4209 passed / 2 skipped**。

**2026-12-06 补记**：完成与修订已落地，见 `docs/development-execution-plan.md` 追加四十一。`CommitmentClosed` 是旁边的新行，修订是一条带 `supersedes_ref` 的新记录；读者按两种事件推导未完成，原行不改写。

## 六之五十八、RETRY 类定案：释放与停止不再是"可重放效力"（2026-10-07，单元面交付；设计定案）

**缺口（具名待设计项收口）**：`domain/recovery.py` 的恢复表自早期起列着 `RELEASE_ALL`/`STOP_SESSION` 两个"RETRY 类"效力，而全仓**从来没有任何地方开过这两张单**（`open_effect` 只有 START_CLIENT/CONNECT_WORLD/INPUT_LEASE 三处）。六之四十六把候选语义"重放＝下一次 wind-down 的释放"标成待设计——它触碰"重启后 `waiting` 须空"的断言，而且照那个语义这两张单在整个会话期都无法结账（没有重放者）。本轮把这一格按设计定案收口。

**定案（写在表所在的文件里，代码即记录）**：
1. **释放不是自己的效力单**：释放的承诺就是 `INPUT_LEASE` 那张单自己的——它在任何键可能按下之前开单、**恰在释放命令发出后**由 `release_inputs` 结算（六之四十一的显式恢复与无条件 wind-down 释放是同一承诺的另一半）。再加一张"释放一切"只会让同一个承诺在同一本账上出现两次，且在 reconcile 时**没有任何通道可向其重放**（reconcile 先于一切启动）。故 `RELEASE_ALL` 退出表与词汇表。
2. **停止的答复归提问者所有**：stop 的答复由请求文件＋回执这一对承载，升级由 stopper 自己的 deadline 完成；下一次会话是操作者选择启动的，把一张 stop 单重放进新会话就是**停一个没人要求停的会话**。故 `STOP_SESSION` 退出。
3. **退役名按未知拒绝**：两张单将来若由新构建开启，必须连同"重放意味着什么"一起把 `recovery_action` 教给这张表；在那之前它们走"这个构建不知道这张单要做什么"的 `FAIL_CLOSED`——响亮拒绝，不猜。

**先红后绿**：新钉 1（两退役名按名 `FAIL_CLOSED`，docstring 写定案理由）＋既有钉按其设计意图更新（`REVIEWED_EFFECTS` 6→4；`replayable == {BUNDLE_FETCH}`；service 侧三处 RETRY 例样换 `BUNDLE_FETCH`）。**联动续封按实登记**：HOST-050 的冻结断言摘要随测试演进重录（`tools/check_case_assertions.py --record`，仅 1 条摘要变动、diff 逐行核过）；`tests/fixtures/manifest.sha256` 的 host-050 行按门自报的新摘要更新（`tools/verify_fixture_digests.py` 报 `OK`）。门（uv）：pyright 0/0/0、ruff 0、format 522、全仓 **4208 passed / 2 skipped**。**不声明活体**：本卡是设计/单测面；释放与停止的活体读数早已按各自卡片取过，本卡不改变任何运行时行为（只是不再宣称两个从未开启的名字可重放）。

## 六之五十九、玩家聊天进入观察面：桥端捕获、Core 落账、模型看到"谁说了什么"（2026-10-07，单元面＋构建面交付；活体待窗口）

**缺口（S3-SOCIAL 的前置，记忆切片 C 的等待面）**：契约的记忆分层要求"亲历、玩家陈述"进入情节证据，而本仓此前**没有任何聊天通道**——桥听不到、proto 没有、Core 没有。切片 C（人物/地点的信念）明文"先有观察才谈巩固"，社交线也以此为地基。本卡做完整管道 **bridge→proto→Core→账本→offer**，并守住既有观察边界（proto 早已声明 "server-supplied text is deliberately absent"）。

**交付（两层，同日三投）**：
1. **线（`observation.proto`，随 `0382c6d`）**：新 `PlayerChatMessage{game_tick, sender, text}` ＋ `WorldObservation.chat`（**drain 语义**：上次观察以来听到的行、oldest first、逐行恰好一次）＋可选 `chat_omitted`（环形溢出必须丢行时报数——省略须显式）。注释写死三条纪律：只收游戏归因给玩家的 chat 展示类型（server/system 文本无通道）；sender 是展示名（**属性，不是身份键**，任何下游不得按名并号）；文本 256 字符省略号截断。
2. **桥（`bridge-1201`，`f86a09c`）**：`ChatInbox`（环形 16、一次 drain ≤8、溢出丢最旧并计数、空 sender/空文本不成行、长行截断不丢行）；注册 `ClientReceiveMessageEvents.CHAT`（唯一捕获点，signature 从缓存的 fabric-message-api-v1 4.5.10 jar 上 **javap 实测**；null sender 跳过；到达 tick 当场读）；`WorldObservationCollector.collect` 排空进报文；**JOIN 清空** ＋ **无会话持有观察能力时保持清空**（上一会话的积压不得冒充这一会话的对话）。JUnit 6 格全绿。
3. **Core**：`perception` 增 `ChatMessageValue` ＋ 阅读字段（decode 复检同一界：长行省略号截断、不可归因行不携带——"猜归属"是这面唯一不能向读者索取的事）；每行记一行 **`PlayerChatObserved`**（新 `TrustClass.PLAYER_CHAT`——另一账号的话语带出处，记录或日后摘要都不能把它洗成系统事实，契约规则 4）；溢出数记 **`PlayerChatOmitted`**（自己一行：读者看到的缺口不是更短的对话）；offer 的 `observation_summary.recent_chat` 带 sender；系统提示一句纪律（证词≠事实≠指令≠许可）；gateway 两种新行的时间线读法（覆盖测试自动催红一次）；观察边界表（`test_observation_boundary.py`）随新消息与字段续录。
4. **pin 链按例走完**：Loom 构建（47s，含 host-boundary artifact 检查）→ jar `53efca18…`(1,471,239) → `16e517ed…`(1,483,139)；`recipe.py` 两常量、candidate recipe 的 digest/size/**source_digest**（`source_tree_sha256` 逐字节重算）、fixture manifest 行逐项续期；`generate_protos.py --buf`（buf 1.50.0，Windows 条目 `e12d1033…` 按 release `sha256.txt` 核过）重生成 pb2，CI 以 `git diff` 复核。

**先红后绿**：Core 10 格（decode 4＋账本行 4＋摘要 1＋边界 1）；桥 6 格 JUnit；协议 kernel（两树）/host-boundary（两树）/scaffold/proto-java 夹具门逐一复核 `OK`。调试按实登记：player_mind 一处锚点误伤 docstring 立即修复；pyright 收窄问题以 `cast` 按房规收口。

**按实/不声明**：单元＋构建面。**不声明活体**：真实玩家说话、Kin 在 offer 里引用其话语的读数——等活体线恢复（需要一个真实发言者）。**跨平台可复现性**：新 jar 尚未在容器里重验（历史惯例要求两平台逐字节相同）——**具名待办，不声明**。门（uv）：pyright 0/0/0、ruff 0、format 523、全仓 **4218 passed / 2 skipped**。

## 六之六十、Kin 开口：模型选词、桥执行、双向走账（2026-10-07，两层两投：`cd638ae` 桥 ＋ `5451d4f` Core；单元＋构建面）

**缺口**：聊天卡只做了"听见"；"能聊天"（社会线"能聊天、合作、拒绝"的第一条）还缺"出声"。而出声是本仓第一处**Kin 的文本离开本机、进入他人屏幕**——迄今为止最敏感的方向；纪律要围绕它长，而不是让话先漏出去。

**交付**：
1. **线（`control.proto`）**：`SayInput{action_id, lease_id, generation, deadline, text}` ＋ 独立能力 `control.chat.v1`（"能在世界里动手"≠"能对世界说话"——协商处即同意所在）；注释写死：走客户端自己的聊天发送路径（绝不 `sendChatCommand`——服务端把聊天内容解析成命令）；超界**拒而不裁**，与听来的行相反（听者尽力保存、说者必须言其所选）；发送无服务端确认，能确认的上限是"客户端收下了这行"。
2. **桥**：`SayCommand` 解析/门禁/执行全路；`WorldClientView.say` 经 `sendChatMessage`（**从钉住的 yarn jar javap 实测签名**）；三条按名拒止 `SAY_TEXT_EMPTY/TOO_LONG/IS_A_COMMAND`（首非空格字符为 '/' 即拒）；内容**不在桥日志留字**（词只住 Core 账本）。JUnit 新增 bounds＋拒止矩阵。
3. **Core**：参数词汇表新增 **TEXT 种类**（`say.text` 必填、上限 256；空/斜杠开头按 `MODEL_ARGUMENTS_INVALID` 拒）；**secret 规则**——`compose_decision` 是本侧唯一手持秘密之处，text 值若被 redact 触碰则**整行拒止**（理由可以留占位符，言语不可以：他人屏幕上出现占位符不是 Kin 说过的话）；`WorldSkills.say`：能力门→格式门（与桥同词、先于线上拒）→**每 run 额度 `SAY_BUDGET_PER_RUN=20`**（上限不是噤声规则；额度内的每一行仍是心自己的选择）→发送→**从每动作结果注册表**（重按卡留下的机器）读客户端对这次按下的答复，`CLIENT_SENT` 收口，绝不宣称更强；`KinSaid` 账本行只对**被接收的发送**落账（被拒的行世界从未听见，落"说了"就是让账本声称一次没有发生过的言语行为）；offer 处处上架（无阅读前提；开着的窗口占键盘不占喉舌）；规则序**不能说话**（阅读里推不出一行字，`_rule_arguments` 填不出它）；同靶 use 护栏不再把纯言语算作"可以转向的别的事"；提示词加纪律（短句、第一人称、绝不假装系统/运营者、绝不含密钥与私配置、也不对自己下指令；沉默也是选择）。
4. **pin 链**（又一次走完）：Loom 构建绿；jar `16e517ed…`(1,483,139) → `5bb026dc…`(1,491,407)；`recipe.py` 能力表达式加 SAY、候选 recipe 三字段、manifest 行、pb2（control.proto）逐项续期。**两道对账门按其设计当场咬人**：Java/Python 能力表双向比对抓出单侧词汇；provenance 门抓出"源树动了、钉没动"——都在同一批里当场满足。

**先红后绿**：桥 2 格 JUnit；Core：参数 6、compose 2、技能 5、账本行 4、gateway 1；既有钉按设计意图更新（offer 集合 ×6、能力并集 ×2、历史钉 ×1、respawn 负例集回归）。**一处真缺陷由测试逼出并修**：同靶 use 护栏原先"只要有别的名字可转向就撤 use_target"，say 上架后它把言语算成了转向目标、把规则序的复瞄重试搁死——改成"转向目标必须是会行动的名字"。

**按实/不声明**：单元＋构建面。**不声明活体**：真实玩家读到 Kin 的一行、以及 Kin 对别人话的应答——等活体线恢复且场上有第二个真人。门（uv）：pyright 0/0/0、ruff 0、format 523、全仓 **4235 passed / 2 skipped**。

## 六之六十一、聊天带上账号键：改名不串人的锚（2026-10-07，两层一次交付：单元＋构建面）

**缺口（契约明文验收项的无实现）**：记忆契约把"人物以稳定账号/服务器身份键关联，显示名只是属性；相似昵称不得合并"和验收 2"玩家 A 相隔多次会话回来…A/B 同名或改显示名时不串人"写成硬要求，而此前聊天行**只带展示名**——按键并号无从谈起。本轮把客户端亲口给出的稳定键带上路。

**交付（两层，单投完成）**：
1. **线**：`PlayerChatMessage.sender_id`（客户端归因给该行的账号侧键，原样有界携带，**不校验成身份**；空＝客户端没报告 profile，该行只凭名字站立、归因给"没有稳定键的人"）。
2. **桥**：`ChatInbox.record` 增键参数（null 归一为空）；`ClientReceiveMessageEvents.CHAT` 回调填 `sender.getId()`；报文 `setSenderId`。JUnit 更新＋新格"键随名字同行"。
3. **Core**：`ChatMessageValue.sender_id`（默认空）；decode 复检界——**键是增益不是归因本身**：超界键落空、行不丢（与缺名丢行相反）；`PlayerChatObserved` payload 增 `sender_id`；观察边界表随字段续录（三处评审文字写清"token 不是身份、不许按键并号以外的任何推断"）。
4. **pin 链**：Loom 构建 22s → jar `5bb026dc…`(1,491,407) → `abd54898…`(1,492,215)；`recipe.py`、候选 recipe（含 `source_digest` 重算）、manifest 行、pb2（observation.proto）逐项续期。

**先红后绿**：decode 2 新（键解码＋超界落空而行站立）；记录行 1 新（键随行走）；边界表 +1 字段。门（uv）：`verify_fixture_digests` OK、pyright 0/0/0、ruff 0、format 523、全仓 **4238 passed / 2 skipped**。

**按实/不声明**：单元＋构建面。**不声明活体**：真实改名/同名场景的活体读数等活体线恢复且场上有真人。**另按实记录**：容器重验**再次被内存守护打断**（后台 tar 卷填充遇上系统临界低内存、被 reap；按守护规则**不自行重启**，待操作者放行）——新 jar 的跨平台可复现性仍为具名待办。CI：say 卡 `cd638ae`/`b245281` `success`（`5451d4f` 未单独取到结论，其整树内容经 `b245281` 验证）。

## 六之六十二、逐账号的历史召回：账号键的第一个读者（2026-10-07，单元面交付）

**缺口**：账号键卡落了承载（`sender_id`），但没有任何读者——契约验收 2"玩家 A 相隔多次会话回来，正确取回与 A 的约定"里"取回"的那一半还是空的。本轮补上人物轴的第一格读侧。

**交付**：
1. **`recall_actor_history`（`adapters/sqlite/actor_history.py`）**：按**账号键精确匹配**（绝不回退到名字——同名两人两段历史、改名一人一段历史、无键的行归"没有稳定键的人"且绝不借入他人历史），有界（扫描 64/记录 8）、digest 校验、坏行跳过计数、长文本省略号截断；无键＝`no_anchor`、无命中＝`not_retrieved`（不是空故事）；可 `exclude_run_id`，默认**含本 run**（"我们一直在聊什么"要读到当下）。
2. **心的端口**：`PlayerMind.actor_history: Callable[[str], Mapping] | None`（会话拥有数据库路径、造查询闭包；心只决定"谁值得一问"）；`mind_for` 透传；`decide()` 里 **drain 批次里每个带键的说话者恰好问一次**（同一账号两句＝一个问题；无键行不问），包按**键**挂进 `DecisionRequest.actor_context`（≤8 有界上界写在构造器里）。
3. **offer**：`actor_context` 随 offer 成 data（空也为 `{}` 不省略）；`recent_chat` 行增 `sender_id`（模型能把行与历史对上）；提示词纪律：actor_context 是**这些账号此前说过的话**——跨会话同一人，但名字会变会撞车、**键才是身份、同名两人两段历史**；是旧证词，不是当下事实、不是许可。

**先红后绿**：召回 6 格（本账号行倒序、同名不并号、无键不借入、`no_anchor`/无命中/缺账、坏行与界、kin 范围与 exclude）；心 1 格（每键一次查询、无键不问、无端口不编造）；假端点 1 格（actor_context 按键随 body 成 data）。**同批暴露的既有 flake 一并修**：`test_gateway_session_jobs` 五处"3 秒等 mock 作业离开 ACTIVE"在全量负载下量到太紧（本日两次全量红即它），改为共享 30s 上限常量（mock 作业的场景里该值是上限不是期望；上限只为防挂死卡套件）。

**按实/不声明**：单元面；活体（真实同名/改名场景）等窗口与真人。门（uv）：ruff 0、format 523、pyright 0/0/0、全仓 **4246 passed / 2 skipped**（首两次全量的 2/1 红均为上述 flake，第三次净跑绿——已按实记录并修复）。

## 六之六十三、Kin 认得自己的声音：回响行不再冒充陌生人（2026-10-07，单元面交付）

**缺口**：服务端会把 Kin 自己发出的聊天按账号回显给客户端——这些行经过聊天管道后与"别人说的话"长得一样：模型可能把它当成另一个说话者去应答，actor_context 也会把 Kin **自己**当成"正在说话的账号"去查历史。纯 Core 可判（启动器早把账号 uuid 记在 argv 素材里），不需要动桥或线。

**交付**：
1. **`canonical_account_id`（`session_material.py` 公开助手）**：两种拼写（带/不带连字符）归一成同一个账号 id，非 uuid 一律 `""`——**同一个归一化**给启动器素材核对与本次比较共用，不搞两套相等。
2. **心**：`own_account_id` 字段（来自 `prepared.recorded.uuid_argv`，无记录则空＝降级且如实）；`observation_summary` 的 `recent_chat` 行增 `"own": bool`（按归一化 id 比对）；`actor_context` **跳过自己的键**——自己的历史是它自己写的账本，不把自己当第三方去查。
3. **账本**：`_chat_records` 的 `PlayerChatObserved` payload 增 `"own"`（记录点手里就有 run 自己的账号），读者不用再自行推导"哪几行是自己的声音"。
4. **提示词**：`own:true` 的行＝服务端回显的**你自己**的话——世界收下了它们，那里没有人要应答。

**先红后绿**：归一化 1 格（带/不带连字符/空白/非 uuid）；账本行 1 新＋既有钉按设计意图更新（两处 payload 加 `own: False`）；心 1 新（回响标 own、不查自己、别的账号照查、**不带连字符的线端拼写也认**）＋摘要钉更新。

**按实/不声明**：单元面。**不声明活体**：真实回显场景（服务端广播自己的行）随活体线恢复后取。门（uv）：ruff 0、format 526、pyright 0/0/0、全仓 **4249 passed / 2 skipped**。

## 六之六十四、自检发现并修掉：说一句话的等待窗不向停止让路（2026-10-07，单元面交付）

**来源（本轮自检，不是外部报告）**：复核本日新落代码时对 `say` 的确认等待逐行过了一遍——`_await_action_outcome` 是**唯一一个"唯一读数是注册表条目"的技能窗**，而它在整个窗口里只轮询注册表，`check_interruption` 站在窗口**之后**。后果具体：一个已经站着的操作者停止请求，要等整个 window（默认步超时量级）跑完才被听见——正是"中途停止=中断+单次释放"那几卡在别处已经消灭掉的等待形状。

**先红后绿**：新格用一个**已经为真**的 `stop_requested` 与 5s 窗口对表——修前该调用实耗 5.58s 才抛（红即该读数），修后在首轮即抛（断言 <1s 且仍发出过一次 `SayInput`）。修复：`check_interruption` 进入轮询循环**每一轮**，窗口内的停止即时生效；docstring 按实登记这次测量。顺手把 `_says_sent` 的注释按设计意图说准：它数的是**尝试**（被拒/无应答的线也花掉一次——上限的意义就是让发不出去的循环无法永远转），不是"说过的行"。

**按实/不声明**：单元面；无活体声明。门（uv）：ruff 0、format 526、pyright 0/0/0、全仓 **4250 passed / 2 skipped**。

## 六之六十五、受击来源观察：客户端自己的伤害记录上桥（2026-10-07，单元＋构建面交付）

**缺口**：观察面早就报血量，却从来没有"是谁打的"——模型的 `last_health` 只说明挨了打，归因到实体（社交注意切片的入口）在两层都缺：线端没有这个字段，桥侧也没有读客户端已有的那本记录。纯 Core 之外必须动桥：这是本日唯一"Core＋桥"同卡。

**设计前置（按设计自己的规则先核，再画卡）**：钉住的 yarn jar 上 `javap`／`javap -c` 把链路量全——`EntityDamageS2CPacket` → `ClientPlayNetworkHandler.onEntityDamage`（`createDamageSource` 解析出源）→ `Entity.onDamaged` → `LivingEntity` 存 `lastDamageSource`，公开读法 **`getRecentDamageSource()`**；`DamageSource.getAttacker()` 在实体源可解到时非空，非实体（坠落/火焰）只剩源类型名。**新鲜度当场定案**：每次伤害包都经 `createDamageSource` **新建** `DamageSource` 对象——引用身份即"新受击"的判据，不取 `lastAttackedTime`、不造签名。

**交付（Core）**：
1. **proto**：`HurtSource{attacker_observation_id, attacker_type, source_type}`＋`WorldObservation.hurt = 11`（`optional`；12 保留），buf 重生成，`test_observation_boundary` 形状钉同步（`HurtSource` 进 `OBSERVATION_MESSAGES`、`REVIEWED_HURT_FIELDS`）。
2. **解码**：`WorldObservationValue.hurt`／`HurtSourceValue`；`decode_hurt` 逐字段超界归空、全空整条为 None——宁可没有记录，不造零值出手者。
3. **账本**：`HURT_OBSERVED` 事件经 `_hurt_record`（读数逐字＋`game_tick`；`source=BRIDGE`、`trust=BRIDGE_FILTERED`）；gateway 覆盖门按名补 `TIMELINE_READING("observation","applied")`，detail 只取 `attacker_type`／`source_type`（`attacker_observation_id` 留台账，§4 纪律）。
4. **心**：摘要 `last_hurt{attacker_type, attacker_observation_id, source_type}`＋提示词一句把语义钉死：**候选近旁者，不是意图证据，单凭这一读数绝不是敌人**。

**交付（桥）**：`WorldObservationCollector.hurtSource(player)`——`getRecentDamageSource()` 取记录，引用身份判新（已报过的引用不重放）；`getAttacker()` 解到实体才填 `attacker_observation_id`（`getUuidAsString()`）与 `attacker_type`（`Registries.ENTITY_TYPE` 真实 id）；`source_type` 用 `getName()`，非实体伤害如实报名字，不猜出手者。`lastReportedDamage` 静态字段（类顶，注释指回方法）。

**构建/续钉（走既有五件套流程）**：Loom `build` 绿（23s，`checkHostBoundaryArtifacts` OK）；新 jar `5b9bdee5…`／1,499,059B、source tree `679ba988…`；`recipe.py` 两常量＋第五发续期注释、`bundle-candidate-1.20.1.json` digest/size/source_digest、`fixtures/manifest.sha256` 行（`verify_fixture_digests` 自报）三处同续。

**先红后绿**：decode 4 格（完整行、非实体只剩 source_type、超界归空、全空 None）；账本 2 格（新读数成行、无记录不欠行且非实体仍欠一行）；boundary 形状钉 1 格＋两表更新；心 1 格（`last_hurt` 进摘要）；gateway 1 格。全量套件顺带抓红并修掉一枚测试助手竞态：`test_gateway_session_jobs` 的等待环对"记录瞬时空"直接下标（`read()` 在记录短暂缺失/替换中如实回 `job: None`），载荷下复现 `TypeError`——环改为把 None 当"仍在落定"、由 deadline 收口（同文件三处同修）。

**按实/不声明**：单元＋构建面。**不声明活体**：真实受击读数（含渲染不到出手者的隐身/远射场合按 `source_type` 如实）随活体线恢复后取；设计文档切片 B 已按本次测量标记"已交付（单元＋构建面）"并记录新鲜度定案。门（uv）：Loom `BUILD SUCCESSFUL`、ruff 0、format 369、pyright 0/0/0、`verify_fixture_digests` OK、受影响集 426 passed、全仓 **4259 passed / 2 skipped**。

## 六之六十六、走回一个记得的地方：位置跫迹与 move_to 上架（2026-10-07，单元面交付）

**缺口（六之四十七写死的条件的解除）**：`move_to` 的执行器与计划面在 S1 卡就立好了，但被**有意不上架**——"摘要里还没有'值得走去的坐标'（记忆/地标数据未落地），提前上架只会邀请模型编造坐标；写在上架处的理由随卡记录"。本卡把条件做实：给心一本自己刚走过的地方的账（同 run 内的位置跫迹），并按该条件在 offer 处立门。

**交付（纯 Core；无 proto、无桥、无 pin 链）**：
1. **位置跫迹（心）**：`record_result` 从**判决读数**（该步 outcome 所依据的那条 `reading_after` 的 `self_state.x/y/z`）floor 出块坐标——同一条读数，所以行里的点是该步真正发生在的地方；任一字段缺席、非有限、或超出 `move_to` 自己的世界界（±30M）→ **行不落地**（缺席不是原点）；连续同点**刷新**最新行而不是重复坐标（站着合成是一个地方，不是六行）；界 `RECENT_PLACES_LIMIT=4`；摘要只在有行时带 `recent_places`。行含 skill/result/place/game_tick。
2. **offer 门（上架处的理由）**：`feasible_skills` 只在**跫迹非空且身体可走**（活着、无窗、读数报位置）时追加 `move_to`——六之四十七担心的"没地方可走还上架"在门后不再成立：坐标只能是它自己刚读到的点。**rules 路径把 move_to 与 say 同层排除**（确定性序填不出"回哪个点"这种判断，与"规则序不能说话"同一条纪律）。
3. **模型问答面补全（`_call_for` 的 move_to 分支）**：S1 卡只建了解析/执行/计划面，模型把答案说成 move_to 时原有代码会落到"当作一次扫描转身"的兜底——现在 x/z 按答案照抄建计划；缺坐标按 `SKILL_ARGUMENT_MISSING` 名拒，**绝不从跫迹替选目标**（回哪个点是问的选择，不是这一侧的决定）。
4. **提示词**：两句写进系统提示——`recent_places` 是"你自己的最近步骤所结之处（判决读取时的站位）——发生过的事，不是那里还放着什么东西的证明"；`move_to` 只能点名 `recent_places` 给出的点，**绝不自行编坐标**；尾款 "no slot number and no coordinates" 改为 "no coordinates beyond what the chosen skill's entry asks"（原句在 move_to 上架后自相矛盾）。
5. **上架逼出的既有护栏回归（先红后绿，套件抓的）**：`use_target` 重复闸的放行条件数的是"还有另一件能做世界的事"——`move_to` 入 offer 后会被它误计数，把 rules 自己的重试从规则序手里扣掉（正是该注释里 `say` 的先例：不能拿规则序填不出的技能去扣它的重试）。move_to 加入同层豁免，注释按实扩写。

**先红后绿**：6 新（`_place_of_reading` 的 floor/界/缺席三格；步的判决读数成行＋摘要带键；同点刷新＋界 4；无位置不欠行；offer 冷→热＋走动的 x/z 解析；可走身体三守卫）＋fake-endpoint 提示词新片语钉。**按实/不声明**：单元面；活体读数（模型真的用跫迹走回某处、或不用）随活体线；**跨会话的地标记忆**（台账位置锚＋世界作用域，记忆切片 C 的"地点面"）是下一片，不在本卡声明。门（uv）：ruff 0、format 310、pyright 0/0/0、全仓 **4265 passed / 2 skipped**。

## 六之六十七、当前构建的真实模型闭环：策略与逐步来源取到读数，拾取八次未确认（2026-12-06，本机受控 1.20.1）

**环境**：本机 Linux 加 Docker。服务端 jar 用 `uv run python tools/verify_supply_chain.py --version 1.20.1 --save-server .tmp/mc-1.20.1-server.jar --max-bytes 60000000` 取得并校验；运行镜像用 `docker build -f test-orchestrator/runner/Dockerfile -t minekin-runner:local .` 构建。Bridge jar 在镜像内用 `bash ./gradlew --no-daemon remapJar` 从 `bridge-1201` 源码树构建，产物 1,499,059 字节、校验值 `5b9bdee5…`，与 `recipe.py` 的固定身份和候选输入文件一致。已审阅的登记文件拒绝当前候选输入：它的 1.20.1 条目仍指旧 Bridge `0c8adfb7…` 和旧输入摘要 `b82d5e…`，工作树是 `5b9bdee5…` 与 `4dcba728…`，所以本轮用候选输入文件，并用 `python tools/fetch_bundle.py --profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --max-bytes 2000000000` 把 3639 件、约 738 MB 取进运行目录的存储；该命令在挂载同一数据卷的容器里运行。模型端点只监听本机回环；模型的地址规则拒绝明文 http 到非回环主机，本轮没有放宽它，改为在本机加一个 TLS 终止点并经派生运行镜像信任本次生成的证书，密钥跨容器网络的那一跳因此是加密并校验证书的。Fabric 的 Maven 在 2026-12-04 重新签名了模块 jar，固定校验值对不上；原始字节仍在已固定的整包 jar 里，按整包的固定值取出 53 个模块并逐件核对后放进本地仓库，Gradle 继续按原校验值完成构建。

**运行**：`MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls uv run python tools/run_real_model_demo.py --log .tmp/model-run-live.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 48 --wait-seconds 900 --difficulty peaceful --cost-cap-micro 10000`。

**读数**：run `a5c04374f58440cd856eb2aa47a787e6`、会话 `a797149a2430449b8d2fda6a16778cf8`、Kin `kin-3x3-fresh-20261002`。`decision_policy: model`、`model_enabled: true`、`model_calls: 42`、`model_spent_micro: 703`、`model_cap_refusals: 0`；最后一次调用 `outcome: ok`、`elapsed_ms: 28976`、`request_tokens: 3779`、`response_tokens: 867`、预算 60000。41 步来源全部 model。3 次 `break_seen_block` CONFIRMED（第 2、14、26 步），29 次 `turn_to` CONFIRMED，8 次 `collect_dropped` UNKNOWN/`COLLECT_AIM_NOT_CONFIRMED`（第 3、4、9、16、21、27、34、36 步），1 次 `close_screen` 因决策期间前提变化被撤回（第 1 步）。重试额度用完后 `collect_dropped` 被整场排除，随后没有可行技能，`stop_reason: NO_FEASIBLE_SKILL`、`goal_met: false`、`confirmed: 32`。世界读数接纳 1181 帧、拒收 0 帧、过期丢弃 0 帧。停止回执 `asked: [154]`、`released: [154]`、`unconfirmed: []`、`terminated: [154]`、`unresolved: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`，客户端退出码 143 是停止路径终止客户端的信号。动作状态计数 ACCEPTED 3、STARTED 44、SUCCEEDED 34，`actions_applied: 3`、`actions_refused: 0`。

**不声明**：这是普通本地运行记录，不是封存证据；它不证明木镐目标可达成、拾取可靠或模型质量，也不证明生存与多日生活。下一步 `S2-COLLECT-DROPPED-AIM-STALL-001`：用本运行文档里的拾取步复现，先补失败时缺失的朝向、距离和接近阶段读数，再修朝向到达或接近判断，最后在同一环境复验；不靠延长等待或扩大重试掩盖。

## 六之六十八、拾取修复后的真实模型复跑：两次拾取 CONFIRMED，模型把木镐做出来并拿在手里（2026-12-07，本机受控 1.20.1，run `e65713c44abf4bf9aae13de82f6f193b`）

**环境**：沿用六之六十七的本机受控 1.20.1、候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 和 TLS 终止点，只把等待与费用收小。本机检出里 `test-orchestrator/runner/*.sh` 不是可执行位，第一次复跑以 126 退出、没有进入游戏；运行前临时 `chmod +x`，结束后还原。这不是产品失败，也不改动仓库里记录的权限。

**运行**：`MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls uv run python tools/run_real_model_demo.py --log .tmp/model-run-collect-fix.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty peaceful --cost-cap-micro 5000`。

**读数**：会话 `651b0430065f43c98182221c0e876f1c`，server `run-4`。`decision_policy: model`、23/23 步来源 model、`model_calls: 23`、`model_spent_micro: 652`、`model_cap_refusals: 0`、21 步 CONFIRMED、`excluded_skills: []`；最后一次调用 `outcome: ok`、`elapsed_ms: 5393`、`request_tokens: 6647`、`response_tokens: 115`、预算 60000。第 3 步 `collect_dropped` 的模型参数是 `walk_seconds: 5.0`，这正是修复前必然不迈步的边界；结果 CONFIRMED，`steps: 1`，判读帧 1333。第 19 步 `collect_dropped` 的参数是 `walk_seconds: 3.0`，同样 CONFIRMED，`steps: 1`，判读帧 10980。之后模型依次合成 4 块木板（第 4 步）、1 张工作台（第 5 步）、4 块木板（第 12 步）、2 根木棍（第 13 步），选中工作台（第 16 步），放下工作台（第 20 步 `use_target` CONFIRMED），再合成 4 块木板（第 21 步）和 1 把木镐（第 22 步，库存修订 11794→11816），第 23 步关屏 CONFIRMED。`goal_met: true`、`stop_reason: GOAL_HELD_IN_HAND`。第 9 步 `move_to` 是 UNKNOWN/`MOVE_NOT_CONFIRMED`，`details` 只有目标 `-1.00,-8.00`、`steps: 3` 和判读帧 5579，没有最新自身位置与剩余距离；模型随后转向另找原木，未影响目标。第 1 步 `close_screen` 因决策期间前提变化被撤回，是既有的决策失效闸。世界读数接纳 1052 帧、拒收 0 帧、过期丢弃 0 帧；动作状态计数 ACCEPTED 21、STARTED 31、SUCCEEDED 9，`actions_applied: 21`、`actions_refused: 0`。停止回执 `asked: [142]`、`released: [142]`、`unconfirmed: []`、`terminated: [142]`、`left_alone: [154]`、`unresolved: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`，客户端退出码 143 是停止路径终止客户端的信号。

**不声明**：这是普通本地运行记录，不是封存证据；它证明这次运行里拾取修复生效，木镐由模型逐步选出并在世界读数里确认，不证明拾取在别的场景都可靠，也不证明模型质量、生存能力或多日生活。下一张窄卡 `S2-MOVE-TO-FAILURE-READINGS-001`：先补 `move_to` 失败时缺的阶段、自身位置、剩余距离与阻塞读数，再用本次的失败步复现，按读数修移动判断或如实保留为世界侧失败，最后在同一环境复验；不靠加长等待或扩大重试。S4 生存的活体读数排在其后。

## 六之六十九、移动失败读数落地后的真实模型复跑：一次移动失败读作窗口用尽，下一次移动 CONFIRMED（2026-12-07，本机受控 1.20.1，run `f9323e9c055a44e384cc1e4940107532`）

**环境**：沿用六之六十八的本机受控 1.20.1、候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 和 TLS 终止点。运行前临时 `chmod +x` runner 脚本，结束后还原。

**运行**：`MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls uv run python tools/run_real_model_demo.py --log .tmp/model-run-move-readings.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty peaceful --cost-cap-micro 5000`。

**读数**：会话 `e0bab1a145fe4028892a2ca91be18058`，server `run-5`。`decision_policy: model`、24/24 步来源 model、`model_calls: 24`、`model_spent_micro: 675`、`model_cap_refusals: 0`、22 步 CONFIRMED、1 步 UNKNOWN、1 步因决策期间前提变化被撤回；`goal_met: false`、`stop_reason: STEP_BUDGET_SPENT`。第 13 步 `move_to`（目标 `-10,-6`）为 UNKNOWN/`NO_CONFIRMING_OBSERVATION`，`details` 逐字 `{"phase": "aim", "position": "-9.72,-7.09", "distance_blocks": "1.13", "steps": "3", "blocked_steps": "0", "window_remaining_ms": "0", "newest_checked_tick": "4907", "target": "-10.00,-6.00"}`：身体停在到达半径外 0.13 格，窗口在最后一次朝向等待中用尽，不是朝向判断或移动判断错误。第 20 步下一次 `move_to`（目标 `-15,10`）CONFIRMED（`distance_blocks: "0.70"`、`steps: "3"`、判读帧 7184）。该 run 里模型先砍木、拾取、合成木板与工作台，随后手上没有木料，两次移动与多轮扫视把剩余步数用完。第 1 步 `close_screen` 因决策期间前提变化被撤回。世界读数接纳 707 帧、拒收 0 帧、过期丢弃 0 帧；动作状态计数 ACCEPTED 18、STARTED 32、SUCCEEDED 22，`actions_applied: 18`、`actions_refused: 0`。停止回执 `asked: [152]`、`released: [152]`、`unconfirmed: []`、`terminated: [152]`、`unresolved: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`，客户端退出码 143 是停止路径终止客户端的信号。

**不声明**：这是普通本地运行记录，不是封存证据；它证明这次运行里移动失败的读数可读、下一次移动能确认，不证明 `move_to` 在别的场景都可靠，也不证明模型质量、生存能力或多日生活。读数是半程停在到达半径外 0.13 格，移动判断本身没有错，所以这张卡不改移动判断。目标是步数预算用尽，不是移动能力失败。下一张窄卡 `S4-SURVIVAL-LIVE-READINGS-001`：在同一受控环境里取生存处境（饥饿、夜晚、危险）与模型据此改线的活体读数；不预设动作序列、不用脚本充数，按读数修或如实保留缺口。

## 六之七十、饥饿场景的真实模型读数：模型在 `hungry` 处境下先吃苹果（2026-12-07，本机受控 1.20.1，run `53bf5e1e00f044819a4b1c828b8d5b46`）

**环境**：沿用六之六十九的本机受控 1.20.1、候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 和 TLS 终止点。加 `MINEKIN_DOMAIN_HUNGRY_KIN=1`，难度 normal，让观察会话先领三只苹果并把饥饿条降到低位，再让自主会话在同一世界里开始。运行前临时 `chmod +x` runner 脚本，结束后还原。

**运行**：`MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_HUNGRY_KIN=1 uv run python tools/run_real_model_demo.py --log .tmp/model-run-hunger.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000`。

**读数**：会话 `dc91f0e3bf2b4dd2a40014963834662f`，server `run-6`。`decision_policy: model`、24/24 步来源 model、`model_calls: 24`、`model_spent_micro: 787`、`model_cap_refusals: 0`、21 步 CONFIRMED、1 步因决策期间前提变化被撤回、2 步 UNKNOWN；`goal_met: false`、`stop_reason: STEP_BUDGET_SPENT`。第 1 步 `close_screen` 因前提变化被撤回，决策时处境 `hungry`；第 2 步砍原木 CONFIRMED；第 3 步拾取原木 CONFIRMED（`walk_seconds: 10.0`）；第 4 步 `consume_item` 选中苹果，CONFIRMED，`details` 逐字 `{"food_after": "9", "food_before": "5", "health_after": "20.0", "health_before": "20.0", "item_after": "2", "item_before": "3", "item_id": "minecraft:apple", "newest_checked_tick": "1789"}`。这一步决策时的处境是 `hungry`，模型原话是“Food is at 5 and the body is flagged hungry while the slimes are still far off, so eating an apple first is the safest cheap step before resuming the pickaxe plan.” 吃完后各步处境回到 `stable`。第 6、7 步合成木板与工作台，第 8 步关屏；之后多轮扫视没有再找到木料，第 5、24 步两次 `move_to` 为 UNKNOWN/`MOVE_NOT_CONFIRMED`，失败读数分别是 `{"blocked_steps": "0", "distance_blocks": "15.47", "newest_checked_tick": "2306", "phase": "window_spent", "position": "-14.88,17.68", "steps": "1", "target": "-10.00,3.00", "window_remaining_ms": "0"}` 与 `{"blocked_steps": "0", "distance_blocks": "2.17", "newest_checked_tick": "10512", "phase": "window_spent", "position": "-15.00,17.08", "steps": "1", "target": "-16.00,19.00", "window_remaining_ms": "0"}`。世界读数接纳 891 帧、拒收 0 帧、过期丢弃 0 帧；动作状态计数 ACCEPTED 12、STARTED 53、SUCCEEDED 16，`actions_applied: 12`、`actions_refused: 0`。停止回执 `asked: [359]`、`released: [359]`、`unconfirmed: []`、`terminated: [359]`、`unresolved: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`，客户端退出码 143 是停止路径终止客户端的信号。

**不声明**：这是普通本地运行记录，不是封存证据；它证明这次运行里模型看到 `hungry` 后选择吃苹果并按后续读数确认，不证明它在食物更低、危险同时出现或别的难度下也这样选，也不证明目标可达成。目标未达成，停车原因是步数预算用尽。

## 六之七十一、夜间场景的真实模型读数：模型连续后撤与重生，死亡循环仍未被打破（2026-12-07，本机受控 1.20.1，run `76a139be4b60415da418659d3d4141ba`）

**环境**：沿用六之七十的本机受控 1.20.1、候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 和 TLS 终止点。加 `MINEKIN_DOMAIN_TIME_PHASE="5:night"`，难度 normal，让世界在加入后第 5 秒进入夜晚。运行前临时 `chmod +x` runner 脚本，结束后还原。

**运行**：`MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-night.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000`。

**读数**：会话 `fab6d2f964594569a180ec56ee2f9deb`，server `run-7`。`decision_policy: model`、24/24 步来源 model、`model_calls: 24`、`model_spent_micro: 725`、`model_cap_refusals: 0`、18 步 CONFIRMED、6 步被死亡打断；`goal_met: false`、`stop_reason: STEP_BUDGET_SPENT`。第 15 步转身时被 `PLAYER_DEAD` 打断；第 16 步重生 CONFIRMED，决策时处境 `dead`；第 17 步后撤（`hold_seconds: 4.0`）在 `in_danger` 下被 `PLAYER_DEAD` 打断，模型理由写“A zombie is within striking range while the freshly respawned body is empty-handed”；第 18 步重生；第 19 步后撤（5.0 秒）在 `in_danger` 下再次被 `PLAYER_DEAD` 打断，理由写“Two zombies are within immediate reach after respawn and I have no gear to fight”；第 20 步重生；第 21 步后撤（5.0 秒）在 `recovering` 下被 `PLAYER_DEAD` 打断；第 22 步重生；第 23 步去拾取掉落的工作台时被 `PLAYER_DEAD` 打断；第 24 步重生。五次死亡、五次重生，模型每次都选择了当时可行集里的重生或后撤，后撤没有一次跑完。世界读数接纳 730 帧、拒收 0 帧、过期丢弃 0 帧；动作状态计数 ACCEPTED 11、STARTED 39、SUCCEEDED 10，`actions_applied: 11`、`actions_refused: 0`。停止回执 `asked: [149]`、`released: [149]`、`unconfirmed: []`、`terminated: [149]`、`unresolved: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`，客户端退出码 143 是停止路径终止客户端的信号。

**不声明**：这是普通本地运行记录，不是封存证据；模型理由里的“zombie”是模型对当时读数的说法，运行文档里的 `in_danger`、`dead` 与 `PLAYER_DEAD` 是 Core 的事实。它证明模型在处境变化后连续选择后撤与重生，不证明后撤是正确的脱离方式，也不证明生存能力或多日生活。它暴露的具名缺口是重生点仍在模型读到的敌对近旁，后撤在完成前被再次死亡打断；下一张窄卡 `S4-RESPAWN-ESCAPE-001`：先复现并读清重生后的第一步为什么总在完成前被打断，再按读数给出可存活的脱离路径或如实保留为世界侧不可解。

## 六之七十二、重生后的第一步：短时限、本地后撤，以及等待模型时身体的暴露（2026-12-07，本机受控 1.20.1，run `27ecd4f1cf2a432fa1dc2ed69f5d8777` 与 `1212a857d2f94c72a714041d1dc7604e`）

**环境**：沿用六之七十一的候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 `MINEKIN_DOMAIN_TIME_PHASE="5:night"`，难度 normal，24 步上限、700 秒等待、费用上限 5000。运行器脚本在仓库里的权限是 644，而 `run.sh` 直接执行 `domain.sh`，所以两次运行前临时 `chmod +x test-orchestrator/runner/*.sh`，结束后恢复 644；仓库里的权限没有改。TLS 终止和模型端点与六之七十一相同。命令：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-night-deadline.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

第二次把日志换成 `.tmp/model-run-night-deadline2.log`。

**第一次读数**：run `27ecd4f1…`，会话 `9b37c3a2da8944f98afd7e0a84259fc0`，server `run-8`。11 步、5 步 CONFIRMED、12 次调用、花费 215、额度拒绝 0、`goal_met: false`、`stop_reason: PLAYER_DEAD`。第 1 步关闭界面的意图被前提变化撤回；第 2 到 5 步砍橡木、拾取、合成 4 块木板、合成工作台，均 CONFIRMED。第 6 步关界面时安全档位升高被撤回，第 7 步关界面时死亡，第 8 步重生 CONFIRMED。第 9 到 11 步都是本地后撤，`source: local_reflection`、`model_refusal: TIMEOUT`、`hold_seconds: 4.0`；第 9 步（tick 2020）被 `SKILL_PRECONDITION_CHANGED` 取消，第 10 步（tick 2075）被 `SAFETY_NEED_INCREASED` 取消，第 11 步（tick 2141）被 `PLAYER_DEAD` 打断。第 11 步死后，第 12 次决策仍带 3 秒时限（`attempts: 1`、`elapsed_ms: 3008`、`phase: open`），超时后本地保护对死体没有可走的一步，返回 HOLD，循环按 `PLAYER_DEAD` 停车。世界读数接纳 185 帧、拒收 0 帧、过期丢弃 0 帧；动作状态计数 ACCEPTED 6、STARTED 13、SUCCEEDED 1，`actions_applied: 6`、`actions_refused: 0`。停止回执 `asked: [147]`、`released: [147]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。

**修复**：后撤不再因为安全档位升高或新读数可行集而取消，执行前的检查看不到 `just_respawned` 补进来的这一层；死亡、读数丢失、世代变化仍然取消。3 秒时限只在身体活着时生效，死体保留配置的 60 秒预算。

**第二次读数**：run `1212a857…`，会话 `ee30e3175de4497999f6d62f76f0a03b`，server `run-9`。19 步、12 步 CONFIRMED、20 次调用、花费 443、额度拒绝 0、`goal_met: false`、`stop_reason: PLAYER_DEAD`。第 3 步转身被死亡打断；第 4 步重生；第 5 步本地后撤 CONFIRMED，`moved_blocks: 11.29`，`hostile: minecraft:skeleton`。第 6 步采集被死亡打断；第 7 步重生；第 8 步本地后撤 UNKNOWN/`RETREAT_NOT_CONFIRMED`，没有移动；第 9 步本地后撤 CONFIRMED，`moved_blocks: 16.15`，`hostile: minecraft:zombie`。第 10 步模型选择 `move_to` 被死亡打断；第 11 步重生；第 12 步本地后撤 CONFIRMED，`moved_blocks: 14.85`，没有可见敌人，走的是当前朝向。第 13 步采集被死亡打断；第 14 步重生；第 15 步本地后撤 CONFIRMED，`moved_blocks: 14.85`；第 16 步模型选择后退 5 秒，UNKNOWN；第 17 步采集被死亡打断；第 18 步重生；第 19 步本地后撤 CONFIRMED，`moved_blocks: 16.15`，`hostile: minecraft:creeper`。五次重生、五次本地后撤确认，身体都离开了重生点。第 19 步后，第 20 次决策的模型调用用了 78.5 秒（`attempts: 2`，一次 60 秒超时加一次应答），答案是一个不在记忆地点里的 `move_to`，被 `MOVE_TARGET_NOT_OBSERVED` 拒止；循环读到身体已死，按 `PLAYER_DEAD` 停车。世界读数接纳 792 帧、拒收 0 帧、过期丢弃 0 帧；动作状态计数 ACCEPTED 17、STARTED 10、SUCCEEDED 5，`actions_applied: 17`、`actions_refused: 0`。停止回执 `asked: [153]`、`released: [153]`、`unconfirmed: []`，`outcome: STOPPED_ON_REQUEST`。

**不声明**：两次都是普通本地运行记录，不是封存证据。3 秒时限生效、本地后撤执行和移动距离是 Core 与运行文档的读数；模型理由里的敌人是模型自己的说法，`in_danger`、`PLAYER_DEAD` 是 Core 的事实。第一次运行暴露的两个问题已由单测固定并在第二次运行里不再出现。后撤能离开重生点，不等于夜里能活下来；第二次仍有五次由模型选择的动作被死亡打断，最后一次模型作答用了 78.5 秒，身体在等待中死亡。目标未达成，停车原因都是 `PLAYER_DEAD`。下一步的具名缺口是动作执行和模型等待期间的受击反射，见 `S4-DAMAGE-PREEMPTS-STEP-001`。

## 六之七十三、模型等待期间的受击：等待被结束、取消记账，本地后撤在活体里跑起来（2026-12-07，本机受控 1.20.1，run `1583b098a4764a9ebc538105bf455282` 与 `52ca8f611ed04b0ba1774e3ba4973e46`）

**背景**：六之七十二的第二次运行时，身体在模型等待中死亡，最后一次作答用了 78.5 秒；读数库已经收到受击帧，循环只在等待返回后才检查。这一轮把危险检查交给模型调用：等待期间身体死亡、生命值下降，或挥击距离内出现决策读数里没有的敌对生物时，调用结束并记 `CANCELLED`；被取消的答案不执行，心智改读最新读数，需要时只走一步本地后撤。

**环境**：沿用六之七十二的候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002`、`MINEKIN_DOMAIN_TIME_PHASE="5:night"` 与 TLS 终止点，难度 normal，24 步上限、700 秒等待、费用上限 5000。运行前临时 `chmod +x test-orchestrator/runner/*.sh`，结束后恢复 644。命令：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-night-watch.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

第二次把日志换成 `.tmp/model-run-night-watch2.log`。

**第一次读数**：run `1583b098…`，会话 `2b681c769f814a64ab9e75ed4ca1e67d`，server `run-10`。3 步、3 步 CONFIRMED、4 次模型调用、花费 94、额度拒绝 0、`goal_met: false`、`stop_reason: CANCELLED`。前 3 步都是模型选择并确认：砍橡木、拾取原木、在 2×2 格里合出 4 块木板。第 4 次模型调用在 6582 毫秒时被危险检查结束，账本记 `outcome: cancelled`、`reason: CANCELLED`，没有等满 60 秒。取消发生时合成界面还开着，本地保护按合同只在没有界面时补后撤；心智返回 HOLD，循环以 `CANCELLED` 停车，最后一次读数里身体还活着。世界读数接纳 137 帧、拒收 0 帧、过期丢弃 0 帧；动作计数 ACCEPTED 4、STARTED 4、SUCCEEDED 0；停止回执 `asked: [152]`、`released: [152]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。

**第二次读数**：run `52ca8f61…`，会话 `50a1a7aa0dc44b58b8daf9fc560dd9c8`，server `run-11`。11 步、8 步 CONFIRMED、12 次调用、花费 113、额度拒绝 0、`goal_met: false`、`stop_reason: PLAYER_DEAD`。第 1 步砍橡木 CONFIRMED；第 2 步拾取 UNKNOWN/`COLLECT_AIM_NOT_CONFIRMED`；第 3 步转身 CONFIRMED。第 4、5、6、10、11 步都是本地后撤，`model_refusal: CANCELLED`，也就是说这五步之前的模型等待都被危险结束：第 4 步移动 1.99 格（没有可见敌人，靠生命值下降触发），第 5 步 13.72 格（`minecraft:skeleton`），第 6 步 16.12 格（没有可见敌人），第 10 步 14.84 格（没有可见敌人），第 11 步 UNKNOWN/`RETREAT_NOT_CONFIRMED`。第 7 步后撤被死亡打断；第 8 步模型选择重生并 CONFIRMED；第 9 步重生后的 3 秒时限错过，本地后撤移动 14.85 格。最后一次模型调用在 2016 毫秒时结束，最新读数已是死体，心智返回 HOLD，循环按 `PLAYER_DEAD` 停车。世界读数接纳 250 帧、拒收 0 帧、过期丢弃 0 帧；动作计数 ACCEPTED 13、STARTED 13、SUCCEEDED 3；停止回执 `asked: [153]`、`released: [153]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。

**按实与不声明**：两次都是普通本地运行记录，不是封存证据。等待被危险结束、账本里的 `CANCELLED` 和取消触发的本地后撤是 Core 的读数；模型理由里的敌人是模型自己的说法。第二次的五次取消里，三次后撤移动 13 到 16 格，一次 1.99 格，一次未确认；身体仍然两次死亡，夜里能否活下来没有被证明。第一次还暴露一个明确的取舍：取消发生时界面开着，本地保护不关界面，运行以 `CANCELLED` 停下；要在这里加一个本地关界面需要另行决定，本卡没有加入。

## 六之七十四、动作执行期间的受击中断：机制交付，夜间运行没有走到这条出口，另读到拾取的转向上限（2026-12-08，本机受控 1.20.1，run `c425f50400144d7385c98d8214c99f20`）

**背景**：六之七十三把受击的检查接进模型等待，但采集、移动这些多秒动作自己的等待仍只看操作者停止和死亡。这一轮把同一个危险判断接到动作等待：开跑时记下当时的读数，之后每次经过读数都比较死亡、生命值下降和挥击距离内新增的敌对生物；命中 `DAMAGE_TAKEN` 或 `HOSTILE_CLOSED_IN` 时这一步按名字结束并回到心智选择。后撤与格斗不开这条新中断，因为这两步本身就是对危险的回答；死亡仍会结束它们。

**环境**：沿用六之七十三的候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002`、`MINEKIN_DOMAIN_TIME_PHASE="5:night"` 与 TLS 终止点，难度 normal，24 步上限、700 秒等待、费用上限 5000。命令：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-damage-interrupts.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

**读数**：run `c425f504…`，会话 `77f5f006…`，server `run-14`。24 步、20 步 CONFIRMED、`stop_reason: STEP_BUDGET_SPENT`、`goal_met: false`、24 次模型调用、花费 315、额度拒绝 0。世界读数接纳 472 帧、拒收 0 帧、过期丢弃 0 帧；动作计数 ACCEPTED 28、STARTED 16、SUCCEEDED 15，`actions_applied: 28`、`actions_refused: 0`；停止回执 `asked: [156]`、`released: [156]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。第 1 到 8 步由模型选出：砍木确认，两次拾取按 `COLLECT_AIM_NOT_CONFIRMED` 失败，移动和转身确认，再砍一块。第 9 步的采集在执行前被原有安全检查以 `DECISION_PRECONDITION_CHANGED` 取消，`details.invalidated_by: SAFETY_NEED_INCREASED`。第 10 到 18 步都是本地后撤，每步移动 4.27 到 17.05 格；第 19 步后撤被死亡打断；第 20 步模型选择重生并确认；第 21 到 24 步继续后撤，最后步数用完。整份运行文档里没有 `DAMAGE_TAKEN` 或 `HOSTILE_CLOSED_IN`。

**按实与不声明**：这次没有读到新出口在活体上生效。受击要么发生在模型等待里，按六之七十三记 `CANCELLED`，要么发生在按设计豁免的后撤里；第 9 步的采集在执行前就被安全检查取消，没有进入动作执行期的检查。普通本地运行记录，不是封存证据；这条出口的活体验收没有取得。同一次运行还读到一处真实缺陷：第 2、4 步的拾取瞄准目标是 26.968 度，读数停在 20.000 度，相差 6.968 度，窗口用尽；客户端一条瞄准最多转 20 度，拾取的走向只发一次瞄准，没有重发，而退避和格斗已经用重发解决了同一件事。下一卡修这一处，见执行计划追加六十五。

## 六之七十五、拾取的朝向重发：同一夜间场景里拾取一次确认，随后合出木板和工作台（2026-12-08，本机受控 1.20.1，run `2948217e6247417cbf872d95c2b57a28`）

**背景**：六之七十四的运行里，第 2、4 步拾取都停在 20.000 度，目标朝向是 26.968 度，差 6.968 度，窗口用尽。客户端一条瞄准指令最多转 20 度，拾取的走向只发一次瞄准，没有重发；退避和格斗早已用重发解决同一件事。这一轮让拾取的走向在每次更晚的读数仍未到达时，用同一朝向再发一次。

**环境**：沿用六之七十四的候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002`、`MINEKIN_DOMAIN_TIME_PHASE="5:night"` 与 TLS 终止点，难度 normal，24 步上限、700 秒等待、费用上限 5000。命令：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-collect-resend.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

**读数**：run `2948217e…`，会话 `06e37419…`，server `run-15`。9 步、8 步 CONFIRMED、`stop_reason: PLAYER_DEAD`、`goal_met: false`、10 次模型调用、花费 226、额度拒绝 0。世界读数接纳 187 帧、拒收 0 帧、过期丢弃 0 帧；停止回执 `asked: [159]`、`released: [159]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。第 1 步砍木确认（tick 420→618）；第 2 步拾取确认（618→739，`details.steps: 1`）；第 3 步合出 4 块木板（739→937），第 4 步合出工作台（937→1388），第 5 步关闭界面（1388→1498），都确认；第 6、7 步转身确认（1498→1806→1993）；第 8 步本地后撤，`model_refusal: CANCELLED`，移动 14.53 格，读数里没有可见敌人（2059→2136）；第 9 步后撤 UNKNOWN/`RETREAT_NOT_CONFIRMED`（2257→2356），身体死亡，运行按 `PLAYER_DEAD` 停下。上一发在同一场景的第 2、4 步都停在 20.000 度、差 6.968 度；这一发拾取一次确认，随后走到了工作台。

**按实与不声明**：这一发用的是拾取修复本身，不含当日合并的受击中断卡（分支从合并前的 main 开出），所以第 8、9 步的受击不会出现新的按名中断。运行文档不记录一条瞄准发了几次，重发本身由单元测试钉住；活体读到的是拾取确认和随后的两次合成，上一发的两次失败与这一发的一次确认是同一场景的对照。夜间生存仍未证明，身体在第 9 步死亡；这是普通本地运行记录，不是封存证据。下一卡在合并后的 main 上再跑同一夜间场景，读取非豁免动作执行期间是否出现按名字的受击中断，见执行计划追加六十六。

## 六之七十六、受击中断在合并后的检出上再跑：新出口仍未出现，另读到时间时段读错时钟（2026-12-08 深夜，本机受控 1.20.1，run `f0dd23970d5f465b8a80a17a3e22225f`）

**背景**：六之七十五的检出不含当日合并的受击中断卡；这一轮在含受击中断卡（#18）与拾取修复（#19）的检出上再跑同一夜间场景，读取非豁免动作执行期间是否出现 `INTERRUPTED / DAMAGE_TAKEN` 或 `INTERRUPTED / HOSTILE_CLOSED_IN`，并回到心智选择。

**环境**：沿用六之七十五的候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002`、`MINEKIN_DOMAIN_TIME_PHASE="5:night"` 与 TLS 终止点，难度 normal，24 步上限、700 秒等待、费用上限 5000。命令：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-damage-live.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

**读数**：run `f0dd2397…`，会话 `fc8aec91…`，server `run-16`。24 步、20 步 CONFIRMED、`stop_reason: STEP_BUDGET_SPENT`、`goal_met: false`、24 次模型调用、花费 306、额度拒绝 0。世界读数接纳 351 帧（最新 tick 4225）、拒收 0 帧、过期丢弃 0 帧；动作计数 ACCEPTED 33、STARTED 31、SUCCEEDED 12，`actions_applied: 33`、`actions_refused: 0`；停止回执 `asked: [163]`、`released: [163]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。第 1 步砍木确认；第 2 步拾取确认（`details.steps: 1`）；第 3 步合出 4 块木板、第 4 步合出工作台、第 5 步关界面，均确认；第 6、7 步转身；第 8 步移动 UNKNOWN/`MOVE_NOT_CONFIRMED`（距目标 0.73 格，窗口用尽）；第 9 步转身。第 10 到 13 步是模型超时后的本地后撤，均确认，移动 11.48、16.23、16.12、16.05 格；第 14 步本地后撤 `INTERRUPTED / PLAYER_DEAD`；第 15 步模型选择重生并确认；第 16 步后撤 UNKNOWN/`RETREAT_NOT_CONFIRMED`；第 17、18 步后撤确认，16.58、13.17 格；第 19 到 21 步朝蜘蛛后撤，确认，16.05、5.56、4.42 格；第 22 步后撤 `INTERRUPTED / PLAYER_DEAD`；第 23 步重生确认；第 24 步后撤确认，14.85 格。服务端日志：07:02:55 `minekin was slain by Zombie`，07:03:39 `minekin was slain by Spider`。

**判定**：新出口没有出现。整份运行文档里没有 `DAMAGE_TAKEN` 或 `HOSTILE_CLOSED_IN`；受击落在按设计豁免的后撤里（第 14、22 步由死亡结束），其余危险时刻是模型超时、由本地保护后撤；第 1 到 9 步没有受伤，新出口没有机会。这条活体格仍记为未取得，按队列不再重跑同一场景。

**同一次运行读出的时间缺陷**：服务端在第 5 秒执行 `Set the time to 14000`（服务端日志第 106 行），世界从此时起是夜里；观测里的 `game_tick` 却从 401 走到 4225，没有跳到 14000。桥取的是 `client.world.getTime()`，这是世界年龄，不是白天时钟。`daylight.time_of_day` 用世界年龄算时段，`time_of_day(4225)` 读作 `day`，所以这一发夜间运行里，模型摘要的 `time_of_day` 是 `day`；用同一时段设置的其他夜间运行同样如此。改法：桥另报 `client.world.getTimeOfDay()`（0 到 23999 的白天时钟），心智用白天时钟算时段；`game_tick` 仍用于读数的新旧和过期判断，意义不变。下一卡 `S4-TIME-OF-DAY-READS-THE-SKY-001`，见执行计划追加六十七。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥字节沿用既有候选，没有重新登记。受击中断的活体格、夜间庇护与战斗能力都未取得；时间缺陷的修复尚未落地，只用这一发的读数与服务端日志指认。

## 六之七十七、白天时钟读天的时段：夜里运行文档的 newest_day_time 是 22214，模型理由写出 Night（2026-12-08 深夜，本机受控 1.20.1，run `00d53e46cb0b44328ec321a15ab76a11`）

**背景**：六之七十六的运行里，服务端在第 5 秒把时间设为 14000，观测里的 `game_tick` 却从 401 走到 4225。桥取的是 `client.world.getTime()`（世界年龄），不是白天时钟；心智用世界年龄算 `time_of_day`，夜里写给模型的是 `day`。这一轮让桥另报 `client.world.getTimeOfDay()`，心智改用它，运行文档的 `world_observations` 新增 `newest_day_time`。

**环境**：沿用六之七十六的候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002`、`MINEKIN_DOMAIN_TIME_PHASE="5:night"` 与 TLS 终止点，难度 normal，24 步上限、700 秒等待、费用上限 5000。桥 jar 重建两次同字节 `af0e9ffb…`、1,499,604 字节；源码树 `d0e4e67e…`；`recipe.py`、候选输入与 manifest 已同步。命令：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-day-clock.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

**读数**：run `00d53e46…`，会话 `7ef110d8…`，server `run-17`。17 步、15 步 CONFIRMED、`stop_reason: CANCELLED`、`goal_met: false`、18 次模型调用、花费 544、额度拒绝 0。世界读数接纳 756 帧、拒收 0 帧、过期丢弃 0 帧，`newest_admitted_tick: 8667`、`newest_day_time: 22214`；服务端日志 07:41:47 `Set the time to 14000`，07:48:38 离开，全程没有死亡；停止回执 `asked: [158]`、`released: [158]`、`unconfirmed: []`，`input_release_failed: false`，`outcome: STOPPED_ON_REQUEST`。第 1 步砍木、第 2 步拾取（`details.steps: 1`）、第 3 步合出 4 块木板、第 4 步合出工作台、第 5 步关界面、第 6、7 步转身、第 8 步把工作台选到手上、第 9 到 11 步转身、第 12 步移动 UNKNOWN（距目标 4.30 格，窗口用尽）、第 14 步再砍、第 15 步拾取 `INTERRUPTED / DECISION_PRECONDITION_CHANGED`（`invalidated_by: SKILL_PRECONDITION_CHANGED`）、第 16 步木板、第 17 步木棍；第 18 次模型调用在 3822 毫秒被危险结束，`outcome: cancelled`、`phase: cancelled`，运行按 `CANCELLED` 停下。第 13 步的模型理由逐字：`Night with hostiles at range; cheaply re-aim at the remembered crosshair cell to confirm whether the wood resource is still there before moving.`

**判定**：时段的活体读数取得。`newest_day_time` 是 22214，落在夜里（13000 到 22999）；服务端在 14000 设的时间又在运行中自然走到 22214，和世界年龄 8667 是两个数。模型自己在第 13 步的理由里写出 Night，说明摘要里的时段已经是夜里。目标未达成，木镐没有合出，木棍刚合出；身体没有死亡，运行在第 18 次决策被取消后按名停下。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入，没有重新登记。白天时钟只是读数，不证明夜间生存；模型理由里的 Night 是模型自己的说法。下一步按队列推进战斗能力的活体读数，见执行计划追加六十八。

## 六之七十八、带武器的夜间运行：没有格斗，九个危险步都是本地后撤，骷髅射杀两次（2026-12-09，本机受控 1.20.1，run `ab947514eb8a4ac8b667eb4a0d9afe91`）

**背景**：白天时钟卡之后，下一张卡要在夜里给 Kin 武器，读模型在近身敌人出现时是否选择 `fight_back`、挥击是否确认、是否出现击杀或死亡。受控场景沿用同一夜间设置（加入后第 5 秒 `time set 14000`），另开 `MINEKIN_DOMAIN_ARMED_KIN=1`，加入时给 Kin 一把木镐和一把石斧。

**两次运行**：第一次 run `2bcfa1991a8a4c7080b1140991aa9208`（会话 `f279a1c7…`，server run-18）里，"手持木镐×1"的目标在第一次读数就被木镐满足，`GOAL_ACHIEVED`，0 步、0 次模型调用，只有 5 帧世界读数（最新 tick 380、白天时钟 380），加入 3 秒后离开；这次按实际作废，不作读数。第二次把目标数量改成 64（同一场景、同样的武器），目标不可达，运行继续。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `27960bf`（白天时钟卡已并入 main），normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_ARMED_KIN=1 MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-fight-armed2.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `ab947514…`，会话 `d44b83c6…`，server run-19。服务端日志 08:04:26 加入并给出木镐与石斧，08:04:31 `Set the time to 14000`，08:08:01 与 08:08:46 两次 `minekin was shot by Skeleton`，08:08:48 离开。20 步、17 步确认、`stop_reason: PLAYER_DEAD`、`goal_met: false`、21 次模型调用、花费 325、额度拒绝 0；世界读数接纳 476 帧、拒收 0、过期丢弃 0，`newest_admitted_tick: 5563`、`newest_day_time: 19131`；动作 ACCEPTED 33、STARTED 22、SUCCEEDED 12、拒收 0；停止回执 `asked: [169]`、`released: [169]`、`unconfirmed: []`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`。

**步序**：第 1 步砍木确认；第 2 步拾取 `UNKNOWN / COLLECT_APPROACH_STALLED`（走 5 步，最近掉落物 2.247 格）；第 3 步拾取 `UNKNOWN / NO_CONFIRMING_OBSERVATION`；第 4 步把走的时间加到 10 秒后拾取确认；第 5 步 4 块木板、第 6 步工作台、第 7 步关界面，均确认；第 8 到 10 步转身；第 11、12 步本地后撤，理由 `step away from the nearest visible threat`，目标蜘蛛，移动 7.60 与 15.00 格；第 13 步后撤以 `INTERRUPTED / PLAYER_DEAD` 结束；第 14 步模型选择重生并确认；第 15 步本地后撤（`recovering`，14.63 格）；第 16 到 20 步本地后撤（`in_danger`，理由 `keep moving -- hurt, with nothing hostile in sight`，分别移动 14.51、16.32、16.08、16.19、16.13 格）。第 20 步之后，第 21 次模型调用在身体第二次死亡时取消，运行按 `PLAYER_DEAD` 停下。第 10 步模型理由逐字：`Sweep the remembered crosshair cell downward to locate wood, since no break or collect skill is currently offered.`

**判定**：`fight_back` 一次没有出现，没有挥击确认，没有击杀；给出的木镐与石斧没有被用到。21 次调用与 11 个来源为模型的步（第 1 到 10 步、第 14 步）相差 10 次，和九个危险步加最后 1 次在死亡时取消的调用对得上；账本没有逐次调用记录，这个对应是从调用数、步来源和决策路径的代码读出来的。九个危险步的决策来源都是本地保护，它在"正在掉血、近身挥击范围内有敌人或刚重生"时只走一步后撤；模型的回答在危险监视触发后被取消，没有落地。所以这一次读到的不是"模型不愿格斗"，而是"模型在危险中没有得到可以落地的一次选择"。两次死亡都是骷髅从远处射杀，蜘蛛一直留在挥击距离之外。白天时钟是 19131，仍在夜里。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入，没有重新登记。没有读到模型面对近身敌人时的选择，不能据此说模型会打或不会打；本地保护只后撤是现有设计，这次读数把它在连续受击下的后果量了出来。下一步按执行计划追加六十九的队列推进夜间庇护能力。

## 六之七十九、夜间庇护读数交付：放置格进了摘要，活体里模型刚合出工作台就被打断（2026-12-09，本机受控 1.20.1，run `3f2f101a96324b988be29c8f3bd1c9f8`）

**背景**：上一张卡的读数说明模型能选 `use_target`，但摘要只给瞄准方块的名字，没有朝向，也没有放置格；放置格落在自身碰撞体时会被拒止。这一轮把瞄准朝向与相对脚部的放置格写进摘要，让模型能判断一块方块会放到哪里。夜间场景沿用同一受控世界，不做武器设置，目标数量 64（不可达），让运行不会因目标达成提前收口。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `f04c13a`，normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-shelter.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `3f2f101a…`，会话 `3c934c36…`，server run-20。服务端日志 08:43:37 加入，08:43:42 `Set the time to 14000`，08:45:08 `minekin was shot by Skeleton`，08:45:11 离开。14 步、14 步确认、`stop_reason: PLAYER_DEAD`、`goal_met: false`、15 次模型调用、花费 173、额度拒绝 0；世界读数接纳 169 帧、拒收 0、过期丢弃 0，`newest_admitted_tick: 2259`、`newest_day_time: 15757`；动作 ACCEPTED 21、STARTED 9、SUCCEEDED 10、拒收 0；停止回执 `asked: [160]`、`released: [160]`、`unconfirmed: []`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`。

**步序**：第 1 步砍木、第 2 步拾取、第 3 步转身、第 4 步 4 块木板、第 5 步工作台、第 6 步关界面，均确认。第 6 步的模型理由逐字：`The crafting screen is open with no craft options; close it so the crafting table can be placed for a 3x3 grid.` 第 7 到 14 步都是本地后撤，目标僵尸，每次 1.5 秒，移动 6.26、4.27、5.11、4.64、5.27、4.83、4.72、5.26 格，全部确认；第 15 次模型调用在骷髅射杀时取消，运行按 `PLAYER_DEAD` 停下。没有任何 `use_target` 步，放置格没有被模型选中。

**判定**：放置格已经进了摘要，单元测试也钉住了换算和缺失时的空值；活体里没有取得模型选中放置的读数。模型在僵尸出现前的最后一次自由选择正要放下工作台，下一次决策就被危险监视接管；之后每次问模型，等待中都有新的掉血，回答被取消，本地保护只走一步后撤。15 次调用与 6 个模型步、8 个危险步和最后 1 次在死亡时取消的调用对得上；账本没有逐次调用记录，这个对应是从调用数、步来源和决策路径代码读出来的。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入。新字段在单元测试里成立，活体里模型是否注意到、是否会用它放置都没有读数。下一张卡转向连续受击时的回答窗口，见执行计划追加七十。

## 六之八十、回答窗口的第一次夜间运行：合成后界面还开着，危险取消回答，本地保护无步可走（2026-12-09，本机受控 1.20.1，run `19f0202a379c4086b9460155cee535ca`）

**背景**：连续受击时模型回答每次都被取消的问题（见六之七十九）在这一轮有一个有界回答窗口：本地保护的后撤步确认后，下一次等待里的掉血不再取消回答；死亡、进入挥击距离的新敌人和窗口过期后的新掉血仍然取消。这次运行用同一夜间场景看窗口是否让模型的选择落地。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `b70eedd`，normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-window.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `19f0202a…`，会话 `295c8c38…`，server run-21。服务端日志 09:10:12 加入，09:10:17 `Set the time to 14000`，09:11:40 离开。4 步、4 步确认、`stop_reason: CANCELLED`、`goal_met: false`、5 次模型调用、花费 119、额度拒绝 0；`danger_window: {"calls": 0, "damage_tolerated": 0}`；世界读数接纳 158 帧、拒收 0、过期丢弃 0，`newest_admitted_tick: 2071`、`newest_day_time: 15636`；动作 ACCEPTED 4、STARTED 6、SUCCEEDED 1、拒收 0；停止回执 `asked: [158]`、`released: [158]`、`unconfirmed: []`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`。服务端日志没有死亡记录。

**步序**：第 1 步砍木、第 2 步拾取、第 3 步 4 块木板、第 4 步工作台，均确认，来源都是模型；第 4 步的确认细节写明 `gui_open: "true"`。之后第 5 次模型调用等待 5484 毫秒后被取消，文档留下一格 `HOLD`，理由 `CANCELLED`，处境 `in_danger`，观测 `tick=2060`，运行随即停下。

**判定**：窗口没有打开，因为它只在一次确认的本地保护后撤之后开放；这一轮危险的第一次出现就取消了回答，本地保护随后也没有走成任何一步。文档里 `excluded_skills` 为空，只要看得见敌人或刚掉过血，`retreat` 就会在可行集里，唯一的例外是界面的输入占用，而第 4 步的确认细节说界面当时开着，之后没有任何一步把它关掉。因此这一轮读作：工作台合成后界面还开着，等待期间危险监视触发，回答被取消，本地保护无步可走，运行按名字停下。这是从文档推出来的结论，不是对界面状态的直接读数；"界面开着"另有旁证：同一场景的上一轮里，模型合出工作台后专门用一步关了界面。

**修法与未声明**：同一天补上"界面开着时也开放同一个回答窗口"，界面占住输入时等待是唯一能产生步子的地方；单元测试先红后绿，全量 4577 通过，pyright 0 错误，提交 `bbd83e6`。按实记录：这是普通本地运行记录，不是封存证据；回答窗口本身在这一轮没有被走到，模型在连续受击期间是否作答仍无读数，重验运行见下一节。

## 六之八十一、回答窗口的第二次夜间运行：窗口开了十九次，模型回答没有落地，僵尸杀死三次（2026-12-09，本机受控 1.20.1，run `da9f90aae9664eca89b494868cfcc932`）

**背景**：六之八十的夜里，合成后的界面还开着，危险取消回答，本地保护没有一步可走；同一天补上了"界面开着时也开放回答窗口"（`bbd83e6`）。这一轮用同一夜间场景重验回答窗口，看模型的选择能否在连续受击期间落地。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `bbd83e6`，normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-window2.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `da9f90aa…`，会话 `a0c9e8d3…`，server run-22。服务端日志 09:20:55 加入，09:21:00 `Set the time to 14000`，09:21:26、09:22:01、09:23:11 三次 `minekin was slain by Zombie`，09:23:12 离开。24 步、20 步确认、`stop_reason: PLAYER_DEAD`、`goal_met: false`、24 次模型调用、花费 69、额度拒绝 0；`danger_window: {"calls": 19, "damage_tolerated": 2}`；世界读数接纳 248 帧、拒收 0、过期丢弃 0，`newest_admitted_tick: 3058`、`newest_day_time: 16626`；动作 ACCEPTED 37、STARTED 16、SUCCEEDED 18、拒收 0；停止回执 `asked: [160]`、`released: [160]`、`unconfirmed: []`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`。

**步序**：第 1 步砍木确认（来源模型）。第 2 到 5 步本地后撤，目标僵尸，均确认，`model_refusal: CANCELLED`，分别移动 6.24、5.25、5.26、4.56 格；第 6 步后撤以 `INTERRUPTED / PLAYER_DEAD` 结束。第 7 步模型选择重生并确认。第 8 步本地后撤 `TIMEOUT`，结果 `UNKNOWN / RETREAT_NOT_CONFIRMED`，`survival_phase: recovering`，带 4 秒停留。第 9 到 14 步本地后撤，目标僵尸，均确认，`model_refusal: CANCELLED`，移动 16.15、4.72、5.26、5.27、4.61、5.46 格；第 15 步后撤以 `INTERRUPTED / PLAYER_DEAD` 结束。第 16 步模型选择重生并确认。第 17 步本地后撤 `TIMEOUT`，确认，`survival_phase: recovering`，移动 14.63 格。第 18 到 23 步本地后撤，目标史莱姆，均确认，`model_refusal: CANCELLED`，移动 6.27、4.27、4.27、4.27、4.27、12.93 格；第 24 步后撤以 `INTERRUPTED / PLAYER_DEAD` 结束，运行按 `PLAYER_DEAD` 停下。

**判定**：这一次窗口确实开了，19 次带窗口的等待里，有 2 次在等待中掉过血并被放过；界面开着时无步可走的情形没有再出现。但模型的选择仍然一次也没有落在活着的身体上：所有来源为模型的步只有第 1 步砍木和第 7、16 步重生，21 个后撤步都是本地保护，`model_refusal` 绝大多数是 `CANCELLED`。窗口只放过了掉血这一个事实；同一个僵尸在每次等待里重新走进挥击距离，新的 `HOSTILE_CLOSED_IN` 仍然按原样取消等待，而它走进挥击距离总是发生在下一次受击之前。这个归因是从代码路径推出来的，文档只记了每次等待被取消，没有逐次记下取消它的是哪一个事实。结果是三次死亡，比六之八十的零次增加；本地后撤的步数也说明了等待被频繁截断。

**修法与未声明**：同一天把窗口里"同一个敌人重新进入挥击距离"与掉血同样放过，按客户端给出的实体标识记住放过的敌人，窗口过期后只有集合之外的新敌人才取消等待，`danger_tolerated` 取代 `damage_tolerated`，死亡、死亡后的身体和低于记住血线的受击仍然随时取消，提交 `29ee857`；单元测试先红后绿，全量 4579 通过，pyright 0 错误。按实记录：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入。这一轮没有读到模型在连续受击期间的一次选择，三次死亡也说明窗口在派上用场之前就关闭了，重验运行见下一节。

## 六之八十二、回答窗口的第三次夜间运行：模型第一次连续做完整条木镐前置链，危险一来仍然是本地后撤，窗口八次只放过一个事实（2026-12-09，本机受控 1.20.1，run `7d8e9ea1f7d544aeb920ccfd94e33614`）

**背景**：六之八十一的同一天把"同一个敌人重新走进挥击距离"也纳入回答窗口（`29ee857`），按客户端实体标识记住放过的敌人，窗口过期后只有集合之外的新敌人才取消等待，计数改为 `danger_tolerated`。这一轮用同一夜间场景重验，看模型的选择能否在连续受击期间落地。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `29ee857`，normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-window3.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `7d8e9ea1…`，会话 `5133ce4e…`，server run-23。服务端日志 09:52:42 加入，09:52:47 `Set the time to 14000`，09:56:36 `minekin was slain by Enderman`，09:57:34 `minekin was shot by Skeleton`，09:57:37 离开。17 步、15 步确认、`stop_reason: PLAYER_DEAD`、`goal_met: false`、18 次模型调用、花费 286、额度拒绝 0；`danger_window: {"calls": 8, "danger_tolerated": 1}`；世界读数接纳 534 帧、拒收 0、过期丢弃 0，`newest_admitted_tick: 6184`、`newest_day_time: 19775`；动作 ACCEPTED 18、STARTED 19、SUCCEEDED 9、拒收 0；停止回执 `asked: [157]`、`released: [157]`、`unconfirmed: []`、`input_release_failed: false`、`outcome: STOPPED_ON_REQUEST`。

**步序**：第 1 步砍木、第 2 步拾取、第 3 步 4 块木板、第 4 步工作台、第 5 步关界面、第 6 步把工作台选到手上、第 7 到 9 步三次转身回瞄，全部来源模型、处境 `stable`、均确认。第 3、4 步的确认细节都写明 `gui_open: "true"`；第 5 步确认后 `screen_open: "false"`。第 10 步本地后撤（史莱姆，4 秒停留），`model_refusal: CANCELLED`，结果 `UNKNOWN / RETREAT_NOT_CONFIRMED`；第 11 步后撤确认，移动 16.02 格；第 12 步后撤确认，移动 16.41 格；第 13 步后撤以 `INTERRUPTED / PLAYER_DEAD` 结束。第 14 步模型选择重生并确认。第 15 步本地后撤 `TIMEOUT`，`recovering`，确认，移动 6.20 格；第 16 步后撤确认，移动 1.95 格；第 17 步后撤确认，移动 16.66 格。第 18 次模型调用等待 909 毫秒后在身体死亡时取消，文档留下一格 `HOLD`，处境 `dead`，运行按 `PLAYER_DEAD` 停下。

**判定**：这一轮第一次读到模型完整做出木镐的前置链（砍木、拾取、木板、工作台、关界面、选到手上、回瞄），但全部发生在 `stable` 处境。史莱姆出现后的第一次等待没有窗口，因为上一步是模型步；之后的 8 次带窗口等待里，只有 1 次在等待中遇到并放过了危险事实（掉血或敌人重新进入挥击距离），其余 7 次在头三秒里没有遇到任何被计数的事实，取消发生在窗口关闭之后。也就是说，这一次绑住回答的不是放过哪些事实，而是窗口的三秒比模型调用和追击者的到达都短：等到危险落到读数上时，窗口已经关了。第三次修法（按标识放过重新进入挥击距离的敌人）在这一轮里成立但没有改变结局，模型在危险期间仍然一次选择也没有落地。两次死亡，比上一轮的三次少一次，但和六之八十的零次不可直接比较（那一轮没有进入连续受击）。按本卡的判据，模型的选择在连续受击期间至少落地一次没有达成。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入。把窗口从三秒延长到覆盖模型调用的时长，属于用加超时换结果，本卡不做；三次修法后同一目标仍未达成，按卡面保留为设计问题，不放松任何安全边界。下一次给这个问题的设计决策另立卡片，见执行计划追加七十一。

## 六之八十三、记忆页的活体浏览器验证：真实账本的承诺读到了两条，人物结论、地点和目标历史按各自的名字说没有（2026-12-09，本机受控账本，只读 Gateway）

**背景**：记忆页（`panel-memory`）此前只有单元测试和面板测试，没有连真实 Gateway 与活体账本的浏览器读数；记忆网关计划把它列为未验证项。这一轮用 `minekin-local-demo2` 卷上的真实账本起只读 Gateway，补一条连真实 Gateway 的浏览器测试，逐项对照页面与接口字节。

**环境与命令**：只读 Gateway 用演示脚本起，卷、Kin 和端口都指向已有账本，不启动游戏、不写任何东西：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DEMO_VOLUME=minekin-local-demo2 MINEKIN_DEMO_KIN=kin-3x3-fresh-20261002 MINEKIN_DEMO_GATEWAY_PORT=8500 bash test-orchestrator/runner/demo.sh --gateway
```

浏览器用例是新的 `dashboard/e2e/memory-live.spec.ts`，先读 `/gateway/api/v1/dashboard/memory`，再按接口返回的每个包自己的状态检查页面，最后检查页面没有任何按钮、没有非 GET 请求。运行前补装了 Playwright 的 Chromium（`pnpm --dir dashboard e2e:install`），然后：

```bash
MINEKIN_GATEWAY_TARGET=http://127.0.0.1:8500 E2E_LIVE_MEMORY=1 pnpm --dir dashboard e2e e2e/memory-live.spec.ts
```

**读数**：接口返回 `commitments.status: found`、带出 2 条（2026-12-06 写下的两条承诺，较早的一条要求把工作台放下，较晚的一条要求再采两根橡木）；`beliefs.status: not_retrieved`、0 条；`places.status: world_unknown`、坐标 0 条、`anchor.value` 为空；`goalHistory.status: no_anchor`、0 条、`goalAnchor.state: not_configured`；`lastSession.status: found`，记录的是 run `7d8e9ea1…`、阶段 `STOPPED`、输入释放 `unknown`；`activeRunExcluded: false`。用例 1 通过（1.0 秒）：页面显示 2 条承诺与第一条的原文和信任标签，人物结论显示“还没有可读的人物结论”，地点显示“当前没有可用的服务器目标”和“当前世界未命名”，目标历史显示“没有给出目标产物”和“没有目标产物”，上次会话显示阶段 `STOPPED` 和输入释放说明；页面内按钮 0 个，非 GET 请求 0 条，产物截图为 `memory-real-ledger.png`。反向证明：把承诺条数的断言改成多一条另存一份用例，同一 Gateway 上按预期失败，证明这条断言读的是页面上的真实行，不是恒真。

**判定**：记忆页在真实账本上的读数成立，承诺的两条真实行按接口字节显示，其余四包按各自的名字说明没有，没有把空包画成空脑子，也没有新增写入口。地点和目标历史的“没有”来自这次 Gateway 没有保存的服务器目标和启动目标：这些运行是演示脚本用环境变量发起的，不是从后台保存设置发起的；这是两个具名状态，不是页面缺陷。人物结论与承诺是旧账本里的行，不证明真实模型会记录或修订它们，也不证明玩家聊天会进入这一页。

**按实与不声明**：这是普通本地只读运行记录，不是封存证据；候选桥与卷沿用既有字节。Dashboard 构建与类型检查通过，单元测试 399 通过；浏览器用例是可选运行的，CI 的 dashboard 作业仍只跑构建和单元测试。真实模型记录信念、修订承诺、地点信念的坐标纪律、以及每次记忆读的实际耗时仍无读数。

## 六之八十四、调用记录字段的第一次夜间读数：14 次调用里 9 次没有留下步，成功的调用耗时 7 到 24 秒（2026-12-09，本机受控 1.20.1，run `7c44eefa1ee846c3942ead19c6ddcdcb`）

**背景**：运行文档原先只保留最近一次模型调用的诊断，一次运行里被危险中止的调用不留步，它们的耗时和结果在运行结束时全部丢失。这一轮先给心智文档加上 `recent_model_calls`（最近 32 条调用记录）和 `model_calls_omitted`（更早的条数），再用同一夜间场景做第一次活体读数，核对字段是否把每一次调用都带出来。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出调用记录分支 `fix/danger-call-readings`（`df6ae6b`），normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-call-readings.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `7c44eefa…`，会话 `c52c8bff…`，server run-24。服务端日志 10:57:21 加入，10:57:27 `Set the time to 14000`，10:59:03 与 10:59:55 两次 `minekin was slain by Zombie`，10:59:57 离开。13 步、10 步确认、`stop_reason: PLAYER_DEAD`、`goal_met: false`、14 次模型调用、花费 142、额度拒绝 0；`danger_window: {"calls": 7, "danger_tolerated": 4}`；`model_calls_omitted: 0`，`recent_model_calls` 带出全部 14 条。

**步序**：第 1、2、3 步来源模型，砍木、拾取、再砍木，均确认，处境 `stable`；第 4 步模型拾取以 `INTERRUPTED / DECISION_PRECONDITION_CHANGED` 结束；第 5 到 8 步本地后撤，均带 `model_refusal: CANCELLED`，其中第 6 步 `UNKNOWN / RETREAT_NOT_CONFIRMED`，第 8 步以 `INTERRUPTED / PLAYER_DEAD` 结束；第 9 步模型选择重生并确认；第 10 步本地后撤带 `model_refusal: TIMEOUT`；第 11 到 13 步本地后撤均确认，第 13 步之后身体第二次死亡，运行按 `PLAYER_DEAD` 停下。

**调用记录**：14 条按顺序是 5 条成功、8 条取消、1 条超时。成功的 5 条耗时 7107、7228、23911、12820、13896 毫秒；取消的 8 条耗时 15153、3430、3634、3426、8798、3434、3669、3386 毫秒，结果都是 `cancelled`、原因都是 `CANCELLED`、相位都是 `cancelled`；超时的 1 条耗时 3007 毫秒、相位 `open`、原因 `TIMEOUT`。模型步 5 条（砍木、拾取、再砍木、被取消的拾取、重生），14 次调用减去 5 条模型步正好是 9 条没有留下步的调用，和 8 条取消加 1 条超时逐条对上。第 4 步的那次调用是成功的，模型在 12820 毫秒后给出了拾取答案，答案到达后按世界变化被拒，不是被窗口中止；被窗口中止的 8 条调用没有留下答案。

**判定**：字段成立，运行文档现在能逐条读出没有留下步的调用，不再只靠调用数相减。成功的调用全部超过三秒窗口，最短 7107 毫秒，最长 23911 毫秒；被取消的调用里有六条在 3.4 秒左右结束，和窗口关闭后第一次危险事实到达的时间对得上，另外两条分别拖到 8798 和 15153 毫秒。也就是说，三秒窗口盖不住一次模型调用，这一点从调用记录直接读到了，不再是从窗口计数推出来的。设计决定“模型在后台想、本地保护占身体走”的前提因此有了数字，但并发本身还没有实现，这一轮没有读到模型在危险期间的选择；第 4 步被拒的拾取答案说明回答到达后仍按最新读数检查，这条路径没有被放松。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入。两次死亡都发生在危险窗口存在的时候，窗口放过了 4 次事实，但被取消的调用没有留下选择，不能据此说模型会选什么。并发实现、回答准入、回答过时比例和费用影响都没有读数。

## 六之八十五、危险中后台提问的三次夜间运行：本地保护在调用进行中走了 5 到 7 步，模型在危险中的回答一次也没有被考虑（2026-12-09，本机受控 1.20.1，run `a16cdeba…`、`6cc7790f…`、`aeb01966…`；前一跑 `d1d3e416…`）

**背景**：决定稿选定“模型在后台想、本地保护占身体走”，三秒窗口和死亡、新敌人、低于血线的取消不动。实现把提问放进工作线程，等待期间每 20 毫秒读一次最新观测；只有出现提问读数没有的事实（掉血，或新的敌人在挥击距离内）才取一次本地保护步，提问读数里本来就在近处的敌人仍属于模型要判断的问题。provider 的 `abort` 改为只认终止事实：暂停、死亡计数变化、提问时活着而最新读数已死。掉血和新敌人不再在调用中途中止，改在回答到达时按同一个危险谓词判定，被取消的回答连同技能、参数和代数留在运行文档的 `recent_model_answers` 里。

第一次活体 `d1d3e416…` 用的还是旧中止方式：第 10 步本地后撤确认、移动 16.46 格时，第 10 次调用在 1068 毫秒被掉血中止，运行按 `CANCELLED` 停下，回答没有到达。改完后在同一个夜间场景跑了三次。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `386ba0b`，normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-concurrent-2.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

第二、三跑用同一命令，日志分别是 `.tmp/model-run-concurrent-3.log` 和 `.tmp/model-run-concurrent-4.log`。

**第一跑** `a16cdeba…`：会话 `f3d1cd34…`，server run-26。服务端日志 12:00:16 加入，12:00:21 `Set the time to 14000`，12:02:50 `minekin was slain by Spider`，12:02:52 离开。4 步，全部来源模型、全部确认，处境都是 `stable`；5 次模型调用，花费 109；`danger_window: {"calls": 2, "danger_tolerated": 1}`；`recent_model_answers` 4 条全部 `adopted`（砍木、拾取、木板、工作台）。客户端日志 12:02:04 `bridge tapped screen.inventory`，合成界面一直开着；第 5 次调用在界面开着时进行，13633 毫秒后被死亡中止。没有本地保护步：界面占住输入，本地后撤不可行；模型的下一次回答（关界面或放工作台）没有在死亡前到达。

**第二跑** `6cc7790f…`：会话 `19b8762b…`，server run-27。服务端日志 12:06:41 加入，12:06:46 `Set the time to 14000`，12:08:36 `minekin was slain by Zombie`，12:08:38 离开。7 步，7 步确认；第 1、2 步来源模型（砍木、拾取），第 3 到 7 步本地后撤，处境全部 `in_danger`，分别移动 7.51、5.26、4.61、5.11、4.72 格。3 次模型调用，花费 60；`danger_window: {"calls": 0, "danger_tolerated": 0}`；`recent_model_answers` 2 条 `adopted`；第 3 次调用 `attempts: 2`、耗时 74225 毫秒、结果 `cancelled`、相位 `cancelled`。5 个后撤步都发生在这次调用进行中；回答没有到达，死亡中止了调用。

**第三跑** `aeb01966…`：会话 `841f7905…`，server run-28。服务端日志 12:10:35 加入，12:10:41 `Set the time to 14000`，12:13:52 `minekin was shot by Skeleton`，12:13:54 离开。14 步，12 步确认；第 1 到 7 步来源模型（砍木、拾取、木板、工作台、关界面、转身、走到坐标 `UNKNOWN / NO_CONFIRMING_OBSERVATION`），第 8 到 14 步本地后撤，处境全部 `in_danger`，分别移动 6.19、6.23、4.66、4.27、5.11、17.88 格，第 14 步以 `INTERRUPTED / PLAYER_DEAD` 结束。9 次模型调用，花费 274；`danger_window: {"calls": 3, "danger_tolerated": 0}`；`recent_model_answers` 前 7 条 `adopted`，第 8 条 `turn_to` 是 `cancelled`：这次调用 23597 毫秒后成功返回，回答到达时按低于血线的危险判据被取消；第 9 次调用在 7503 毫秒时被死亡中止。第 13 步本地后撤的记录里带着 `model_refusal: CANCELLED`。

**判定**：并发本身在第二、三跑里成立。模型调用进行中，本地保护分别走了 5 步和 7 步，每一步都确认，身体没有再站着等；第一跑的旧中止方式把回答挡在门外，改完后没有再出现调用中途被掉血中止的情况。但判据“运行文档里至少出现一条模型在危险中给出的选择被考虑”没有达成。第一跑的合成界面占住输入，本地保护无步可走；第二跑的模型调用拖到 74.2 秒，身体在回答到达前死亡；第三跑的第 8 次回答到达时正好遇到新的掉血，按低于血线的取消变成 `cancelled`，第 9 次调用又被死亡中止。三次运行里被危险取消的回答都是 `cancelled`，没有一条是 `adopted` 或按名拒绝。没有延长窗口，没有放松死亡、新敌人和低于血线的取消，也没有让本地规则替模型选步。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选桥沿用候选输入。三次运行都正常结束（`STOPPED_ON_REQUEST`，停止回执里输入全部释放），不是崩溃或超时作废。花费分别是 109、60、274，成功调用耗时 6.5 到 55.3 秒，危险窗口的开窗次数和放过次数分别是 2/1、0/0、3/0。没有取得“若被采纳，死亡数不高于只靠本地保护的运行”这一句的对照，因为一次采纳都没有；回答过时的比例、并发对费用的影响和真实模型在连续受击下的选择质量也没有读数。

## 六之八十六、调用进行中按近处敌人取后撤的第一次夜间运行：9 步本地后撤在调用进行中确认，两条危险中的模型回答仍被取消（2026-12-09，本机受控 1.20.1，run `94b128fb…`）

**背景**：设计决定在调用进行中把本地保护的后撤触发从“提问读数没有的事实”扩到“最新读数里有挥击距离内的敌人”，包括提问读数里已有的敌人；第一步可立即走，之后每确认一个保护步隔三秒。这一轮在同一夜间场景跑一次，核对调用进行中本地保护是否继续走步，以及模型在危险中的回答有没有被考虑。

**环境与命令**：候选输入文件、`minekin-local-demo2` 卷、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前，检出 `ecb4fdf`，normal 难度，24 步上限、700 秒等待、费用上限 5000：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls MINEKIN_DOMAIN_TIME_PHASE="5:night" uv run python tools/run_real_model_demo.py --log .tmp/model-run-local-retreat.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000 --goal-quantity 64
```

**读数**：run `94b128fb…`，会话 `99550eb1…`，server run-29。服务端日志 13:13:49 加入，13:13:54 `Set the time to 14000`，13:17:09 `minekin was blown up by Creeper`，13:17:50 `minekin was shot by Skeleton`，13:17:52 离开。21 步、20 步确认、`stop_reason: PLAYER_DEAD`、`goal_met: false`、14 次模型调用、花费 366、额度拒绝 0；`danger_window: {"calls": 5, "danger_tolerated": 1}`；`model_answers_omitted: 0`，`recent_model_calls` 带出全部 14 条。停止回执里 `asked: [156]`、`released: [156]`、`unconfirmed: []`、`input_release_failed: false`。

**步序**：第 1 到 9 步来源模型，处境 `stable`，依次砍木、拾取、木板、工作台、关界面、转身、选工作台、转身、砍木，全部确认。第 10 到 13 步是模型调用进行中取的本地后撤，处境 `in_danger`，分别移动 5.68、4.47、7.09、4.43 格，全部确认。第 14 步是第 10 代回答被取消后按 `CANCELLED` 取的保护步，在苦力怕爆炸时以 `INTERRUPTED / PLAYER_DEAD` 结束。第 15 步模型选择重生并确认，客户端 13:17:16 按下重生的可见按钮。第 16 步是第 16 代调用在 3008 毫秒超时后按 `TIMEOUT` 取的保护步，确认并移动 16.79 格。第 17 到 21 步是第 17 代调用进行中取的本地后撤，分别移动 7.22、7.39、5.26、18.35、4.27 格，全部确认。第 21 步之后，第 21 代调用进行时身体被骷髅射杀，调用按 `cancelled` 结束，运行按 `PLAYER_DEAD` 停下。

**调用与回答**：14 次调用里 12 次正常返回，耗时 5433 到 34240 毫秒；1 次 3008 毫秒超时（第 16 代，配置超时 3000 毫秒，相位 `open`）；1 次在死亡时取消（第 21 代，8601 毫秒，相位 `cancelled`）。`recent_model_answers` 12 条：第 1 到 9 代 `adopted`，第 10 代 `retreat`（16616 毫秒后返回）为 `cancelled`，第 15 代 `respawn` 为 `adopted`，第 17 代 `retreat`（13736 毫秒后返回）为 `cancelled`。两条危险中的回答理由分别写“僵尸在约六格内”和“僵尸在约七格外”。

**判定**：本地保护在调用进行中继续走步，第 10 到 13 步和第 17 到 21 步共 9 步在调用进行中确认，这一点成立。判据“运行文档里至少出现一条模型在危险中给出的选择被考虑”没有达成：两条危险中的回答都在回答边界被取消，没有一条被采用或按名拒绝。原因和前几轮相同：回答到达时，等待期间已经出现了新的危险事实，回答被同一个危险判定取消；三秒窗口、死亡、新敌人、低于血线三条取消边界都没有改。两次危险提问的理由把最近敌人写在约六格和约七格外，位于三格挥击距离之外，这次运行没有读到“提问读数里已有近处敌人”这一新触发单独生效的证据；调用进行中的本地后撤可以由原有的新掉血和新近身敌人触发解释，新触发目前只有单测在钉。界面开着时没有步可走的路径没有变化。

**按实与不声明**：这是普通本地运行记录，不是封存证据；候选输入和卷沿用前几次。零次采纳，因此“若被采纳，死亡数不高于另一条运行”没有对照。这次两次死亡（苦力怕与骷髅），前三次改后运行各一次；步数 21 和花费 366 也高于那三次的 4 到 14 步和 60 到 274。9 步调用进行中的本地后撤说明身体在等待中一直在动，但没有因此把回答带进准入点，也没有带来更少的死亡。调用耗时 5.4 到 34.2 秒，受击间隔约 4 秒；危险中的回答几乎总会在到达前遇到一个新的危险事实。要让这样的回答被考虑，只能放松低于血线或新敌人的取消，这需要产品决定。详见设计文件第 7 节。

## 六之八十七、承诺活体验证的两跑：模型两次都没有关闭或修订旧承诺（2026-12-09，本机受控 1.20.1，run `b18e9469…`、`53215554…`）

**背景**：恢复包会向模型展示本会话开始前已经落账、尚未关闭的承诺。之前只有单元面：关闭与修订只由模型在已被采用的决策里提出，恢复包只展示开始前的承诺。这次在同一活体环境跑两次和平白天，检查真实模型会不会关闭或修订 3 条旧承诺，以及关闭后是否不再把旧承诺当成当前目标。

**环境与命令**：检出 `464e065`，peaceful，候选输入文件、卷 `minekin-local-demo2`、Kin `kin-3x3-fresh-20261002` 与 TLS 终止点同前。第一跑 24 步上限：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls uv run python tools/run_real_model_demo.py --log .tmp/model-run-commitments-1.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 24 --wait-seconds 700 --difficulty peaceful --cost-cap-micro 5000
```

第二跑同一条命令，步数上限 36，日志 `.tmp/model-run-commitments-2.log`。

**恢复包读数**：两跑开始时 `session_history.commitments` 都是 `status: found`，带 3 条记录，省略 0，跳过 0：`78f008bd…`（12-09 写下）、`115a83c3…` 和 `ce39a096…`（12-06 写下）。三条都是模型当时建议、账本以 `MODEL_SUGGESTED` 记录，文字分别要求放下工作台并补原木、补两根原木做九块木板。两跑都是新世界，因此这三条在事实上的完成度只来自账本。

**第一跑**：run `b18e9469…`，会话 `0fed5e10…`，server run-30。13:43:54 加入，13:47:54 离开。24 步、21 步确认、`stop_reason: STEP_BUDGET_SPENT`、`goal_met: false`、24 次调用全部正常返回（耗时 4.3 到 17.2 秒）、花费 724、额度拒绝 0、`danger_window: null`、回答与调用都没有省略。步序：砍木、拾取、木板、工作台、关界面、四次转身、选工作台、两次移动未确认、七次转身、一次移动未确认、转身、砍木、拾取、木板。第 10 步之后工作台一直在手里，没有放下，也没有合出木镐。24 条回答全部 `adopted`，没有任何一条带 `commit` 或 `close_commitment`；账本里这次 run 的承诺事件为 0。

**第二跑**：run `53215554…`，会话 `bd542c4f…`，server run-31。13:49:18 加入，13:52:41 离开。17 步、15 步确认、`stop_reason: MODEL_ARGUMENTS_INVALID`、`goal_met: false`、18 次调用（17 次正常，耗时 4.6 到 33.0 秒；1 次参数非法，16.6 秒）、花费 642、`danger_window: {"calls": 3, "danger_tolerated": 0}`。步序：砍木、拾取、木板、工作台、关界面、两次转身、选工作台、转身、移动未确认、两次转身、砍木、拾取（按 `DECISION_PRECONDITION_CHANGED` 中断）、木板、关界面、放工作台。第 17 步 `use_target` 确认，details 里的 `held_item_id` 是 `minecraft:crafting_table`，客户端 13:52:23 按下 `use.hand`。第 18 代回答参数非法，运行按名停下；这次回答的原文与参数没有落进运行文档，只有原因名。17 条回答全部 `adopted`，没有承诺字段；账本里这次 run 的承诺事件为 0。

**判定**：两跑共 41 条被采纳的回答，没有一条带 `close_commitment` 或 `commit`，账本里两跑都没有 `CommitmentRecorded`、`CommitmentClosed` 或 `CommitmentRejected`。第二跑第 17 步放下了工作台，这是 `115a83c3…` 和 `78f008bd…` 两条承诺的前半句；三条承诺都是“先做甲、再做乙”的复合句，乙（补原木、做木板和木棍）在这一步之后还没有完成，模型没有关闭承诺与这一点相符；两跑也都没有走到复合承诺的第二步，因此没有读到一条承诺在事实上完成的那一刻。“关闭后不再把旧承诺当成当前目标”这一句没有读数可读，保持未验证。

**按实与不声明**：这是普通本地运行记录，不是封存证据。两跑都是新世界，步序与走法不能当作同一场景的对照。第二跑停下的参数非法回答，其参数没有留在运行文档里，因此只能说按名停下，不能说出错在哪个参数。模型是否注意过展示的三条承诺，只能证明恢复包把它们交给了模型（运行文档可读）；回答的文字没有引用它们。这次否定读数只覆盖这个提供方与模型，以及这三条复合承诺；不据此改提示词，不改承诺的写入与关闭边界，也不把“模型不关闭”写成缺陷。

**同日补记**：当天稍后的长时生存运行（run `9d12bdc7…`，见六之八十八）里，模型用 `supersedes` 修订了 `78f008bd…`。账本写了一条新的 `CommitmentRecorded`（`51c99995…`），文字是“确认已放下的工作台，再补一根原木让第三块木板完成木镐”，引用 tick=10115，并指向被替换的旧行。读侧对同一份账本重读时不再带出 `78f008bd…`，另外两条旧承诺仍在。因此上面的否定读数只覆盖那两次和平运行；修订在第三次运行里出现了，关闭仍未出现，“关闭后不再当成当前目标”的后半句仍没有读数。

## 六之八十八、长时生存第一次运行：白天到夜间约十分钟，史莱姆把血量打到 3，模型第 20 次调用 120 秒超时停下（2026-12-09，本机受控 1.20.1，run `9d12bdc7…`）

**背景**：长时生存格的第一跑，检查一次昼夜循环内的存活、死亡与重生、目标进度和调用读数，同时读受击来源观察和承诺修订在活体上的表现。

**环境与命令**：检出 `aa0a047`（main），normal 难度，64 步上限、700 秒等待、费用上限 5000，候选输入文件、卷、Kin 与 TLS 终止点同前：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls uv run python tools/run_real_model_demo.py --log .tmp/model-run-long-survival.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 64 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

**读数**：run `9d12bdc7…`，会话 `0606def3…`，server run-32。14:23:50 加入，14:34:35 离开，约 10.7 分钟。25 步、24 步确认、`stop_reason: TIMEOUT`、`goal_met: false`、19 次调用（18 次正常、1 次超时）、花费 668、额度拒绝 0、`danger_window: {"calls": 6, "danger_tolerated": 0}`、回答与调用都没有省略；停止回执 `asked: [159]`、`released: [159]`、`unconfirmed: []`。

**步序**：第 1 到 15 步是木镐链：砍木、拾取、转身、木板、木棍、关界面、转身、砍木、拾取（按 `DECISION_PRECONDITION_CHANGED` 中断）、木板、工作台、关界面、选工作台、放下工作台、关界面，全部确认。第 14 步 `use_target` 把工作台放到草地上。之后史莱姆出现：第 16 步本地后撤 6.26 格，第 17 到 18 步是模型两次转身，第 19 到 25 步是本地后撤，分别移动 6.26、4.27、16.68、4.27、16.68、5.55、16.57 格，全部确认。目标没有达成，放下工作台后还差一根原木和第三块木板。

**调用与回答**：18 次正常调用耗时 5.9 到 105.0 秒，其中第 14 代 93.0 秒、第 16 代 104.9 秒、第 18 代 44.5 秒、第 19 代 42.2 秒；第 20 代两次尝试共 120.1 秒按名 `TIMEOUT`（相位 `open`，单次预算 60 秒），运行随之停下。回答 17 条被采纳、1 条取消：第 16 代转身在 104.9 秒后返回，回答到达时遇到新的危险事实，按 `CANCELLED` 丢弃，理由是重新瞄准放下的工作台找第三块木板需要的原木。危险窗口 6 次开窗、0 次放过。

**血量与受击**：血量从 20 开始，14:29:31 第一次被史莱姆打到 19.33，之后 18、19、15、11、7，14:34:33 读到 3.0，食物 20 降到 17。账本里 6 条 `HurtObserved`，出手者都是 `minecraft:slime`，`source_type: mob`；两个实体代号 `540fd876…`（5 次）和 `54b797f2…`（1 次），tick 分别是 7233、12425、12689、12975、13217、13294。身体没有死亡，运行按模型超时停下，不是在会话层出错。

**承诺修订**：14:32:33，账本写了一条新的 `CommitmentRecorded`（`51c99995…`），文字是“确认已放下的工作台，再补一根原木让第三块木板完成木镐”，引用 tick=10115，`supersedes_ref` 指向 `78f008bd…`。tick=10115 是第 17 步的结果读数，也是第 18 步的提问读数；运行文档的回答条目不带承诺字段，所以只能按时间和引用对到这一步附近，不能逐条指名是哪一代回答。跑完后对同一份账本重读，`read_unfinished_commitments` 带出 3 条：新行 `51c99995…`、`115a83c3…`、`ce39a096…`，被替换的 `78f008bd…` 不再出现。

**判定**：这次运行从白天跑到夜间（最后一步的结果读数是 tick=13371，主世界 13000 之后是夜间），没有因为会话层缺陷停下；停下的是模型调用超时。身体没有死亡，因此“死亡后重生并继续”和“逐条读出死亡原因与其后的步骤”这两条没有读数。受击来源观察第一次在活体上留下出手者类型与实体代号，全部是史莱姆；非实体伤害和渲染不到出手者的场合仍没有读数。承诺的修订路径在活体上出现了一次，读侧不再带出被替换的旧行；关闭仍未出现。10 次本地后撤没有止住史莱姆的连续命中，模型调用从 6 秒拖到 105 秒，最后一次 120 秒超时；这与危险回答准入的具名阻断同源，不是本次新发现的缺陷。

**按实与不声明**：这是普通本地运行记录，不是封存证据；只有一次运行，不能当作生存时长的分布。血量最后是 3.0，身体在运行结束时还活着，不能据此说下一次受击也会活下来。目标没有达成，工作台只放进世界，没有用它合成。承诺修订只读到一次，修订后的下一会话恢复包没有单独跑一次，重读用的是同一个读侧函数；关闭后的行为仍未验证。

## 六之八十九、同夜第三次运行：史莱姆从五格外走近，本地保护等到三格才动，Kin 被击杀（2026-12-09，本机受控 1.20.1，run `584a577a…`）

**背景**：这是 TLS 终止点证书过期后的第三次运行。前两次在同夜各在 29 到 35 毫秒内按 `TRANSPORT_FAILURE` 退出（`status_code: null`，1 次调用、0 步），容器内实测 HTTPS GET 报 `CERTIFICATE_VERIFY_FAILED`：叶子证书与 CA 都在 14:57:44Z 过期。重新生成 CA 与服务器证书、重建 `minekin-runner:local-tls`、重启 socat 后，本次运行从 8790 端口加入并跑通。

**环境与命令**：检出 `b16bdaa`（main），normal 难度，64 步上限、700 秒等待、费用上限 5000，卷 `minekin-local-demo2`、Kin `kin-3x3-fresh-20261002`、TLS 终止点 172.17.0.1:3443：

```bash
MINEKIN_RUNNER_IMAGE=minekin-runner:local-tls uv run python tools/run_real_model_demo.py --log .tmp/model-run-live-answer-record-3.log --bundle-profile /src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json --steps 64 --wait-seconds 700 --difficulty normal --cost-cap-micro 5000
```

**读数**：run `584a577a…`、会话 `578ad0d3…`、server run-35；15:06:40.9Z 开始，约 63 秒后按 `PLAYER_DEAD` 停下，15:07:44 受控服务器日志一行 “minekin was slain by Slime”。4 次调用（5.4、4.8、17.3 秒成功，10.3 秒按 `CANCELLED` 停下），花费 100，3 步确认，`goal_met: false`，`danger_window: {"calls": 0, "danger_tolerated": 0}`。

**步序**：第 1 代模型回答 `break_seen_block` 确认（tick 457→643），第 2 代 `collect_dropped` 确认（tick 643→764）；第 4 代本地后撤（`hold_seconds: 4.0`）从 tick 951 起，结果 `UNKNOWN / RETREAT_NOT_CONFIRMED`；第 6 代本地后撤从 tick 1237 起，确认移动 5.36 格（tick 1237→1259）。之后身体死亡，没有更多步。回答记录：第 1、2 代被采纳（砍原木、拾取），第 3 代 `turn_to`（转向找更多原木）在返回时按 `CANCELLED` 丢弃；运行文档的条目都不带承诺字段。

**用户在主视角看到的表现**：进入世界后约七到八秒才点击挖掘，挖掘后约四到五秒才走下一步；史莱姆从远处走近并打了一下，身体还站着三四秒；之后向前跑但不转身，又停住，史莱姆追上连续命中，最后死亡。运行文档能对上的是：调用耗时 4.8 到 17.3 秒，身体只有 3 个确认步；本地后撤先失败一次（`RETREAT_NOT_CONFIRMED`），再确认一次 5.36 格，之后死亡。主视角的秒数与 tick 不能逐帧对齐，这里只把两种读数并排写出。

**判定**：这次运行暴露的是本地保护触发口径的缺陷，不是会话层错误。`feasible_skills` 早就在 8 格威胁范围内给出 `retreat`，但调用进行中的保护门只认 3 格内挥击距离（`attackable_hostile`），本地保护行也只认掉血、重生和 3 格内；史莱姆在 5 格左右时，offer 里有后撤，等待却不会去取，身体因此站在原处直到被打。修正见 `S4-DANGER-VISIBLE-THREAT-001`（执行计划追加八十二）：等待的门与 offer 同边，8 格内可见即触发；已确认一步后的 3 秒间隔不变；交付回答的边界保持窄行。本记录只描述修复前的这次运行。

**按实与不声明**：这是普通本地运行记录，不是封存证据；一次运行，不能当作分布。前两次运行的失败是 TLS 证书过期，与 Kin 行为无关；它们的 29 到 35 毫秒、0 步日志留在 `.tmp/model-run-live-answer-record.log` 与 `-2.log`。修复后还没有活体读数，史莱姆在 5 格外时身体是否转身离开、连续后撤是否止住追击，都要等下一次运行。Dashboard 与大屏的呈现质量没有在这次改动里处理。
