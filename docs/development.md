# P0 开发环境与检查命令

## 固定版本

| 组件 | W00 版本 |
| --- | --- |
| Python | `>=3.12,<3.14`，由 uv 管理单项目锁文件 |
| Python runtime 依赖 | Protobuf；并发、SQLite、CLI 与 socket 使用标准库 |
| Python dev 依赖 | Ruff、Pyright、pytest |
| Java | 21 toolchain |
| Minecraft | 1.21.4 |
| Fabric | Loader 0.16.9、API 0.119.4+1.21.4、Yarn 1.21.4+build.8 |
| Bridge build | Gradle Wrapper、Fabric Loom、JUnit 5、依赖锁 |
| Node.js | 产品不需要；构建不前置；**但 Pyright 检查需要 Node 运行时**，见下文 |

Web、Node、FastAPI、Pydantic、ORM/Alembic、Agent 框架、Baritone、媒体和容器均不属于 P0 core 依赖。Fabric/Minecraft 版本目前是候选执行版本，不代表已完成真实客户端验证。

`uv run pyright` 是本仓库唯一需要 Node 的步骤，而它并不自带运行时：Pyright 先找 `PATH` 上的 `node`（默认 `PYRIGHT_PYTHON_GLOBAL_NODE=1`），找不到就用 `nodeenv` 从网络安装一个到 `%USERPROFILE%\.cache\pyright-python\nodeenv`。实测：本机 `PATH` 上的 node 是 v22.22.3，把 node 移出 `PATH` 后 Pyright 下载了 26.9.0。因此**同一份代码在不同主机上会跑在不同 Node 版本下**，且完全离线的环境跑不了这项检查。

现在这项检查**已经固定**：开发依赖写成 `pyright[nodejs]`，锁文件里因此多了一个逐平台记摘要的 `nodejs-wheel-binaries`（当前 24.19.0），Pyright 只使用它。两条实测证据：把 `PATH` 上的 node 全部去掉（只留 `System32`），`pyright --version` 照常返回；先在最前面放一个必然失败的假 `node`，Pyright 仍然正常通过——两次都说明它根本没看 `PATH`。

注意**没有**按另一条路去设 `PYRIGHT_PYTHON_GLOBAL_NODE=0`：装上 `nodejs` extra 之后那个变量不改变结果，而留一个不控制任何东西的设置正是本仓库一路在清理的那类问题（参见 W10 关于 `isPreserveFileTimestamps` 的结论）。

## 本地初始化

```text
uv sync --locked --dev
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
uv run python tools/check_boundaries.py
uv run python tools/check_case_assertions.py
uv run python tools/verify_fixture_digests.py
uv run python tools/check_workflow_pins.py
```

### Windows 的 shell 契约测试

先用 `Get-Command bash -All` 核对实际解释器。Windows 原生 Python 驱动本仓库 shell 测试时，需要 Git Bash 与其 `cygpath`；若 `C:\Windows\System32\bash.exe`（WSL 启动器）抢在前面，`D:/…` 临时脚本路径会被交给 Linux，报 `No such file or directory`。这是执行环境错配，不应通过跳过 shell 测试或降低断言来解决。

例如本机 Git 安装在 `D:\env\Git`，仅在当前 PowerShell/测试进程调整路径（其他安装位置须替换；不修改系统设置）：

```powershell
$env:PATH = 'D:\env\Git\bin;D:\env\Git\usr\bin;' + $env:PATH
Get-Command bash, cygpath
uv run --frozen pytest -q tests/contract/test_runner_scripts.py
```

2026-10-05 同树定位：首个失败实际执行 `System32\bash.exe`，退出 127；只改变上述解释器选择后，runner 契约 168 项通过。此读数仅证明该测试环境修复，不代表真实客户端验收或全项目完成。CI/Linux 的原生 bash 不适用 Windows 路径调整。

Python 侧的协议生成物是**提交进仓库**的（它们要进 wheel），所以改 `.proto` 之后必须重跑生成器；CI 会重跑一遍并 `git diff --exit-code`，用提交的字节与冻结的 schema 对账：

```text
uv run python tools/generate_protos.py --buf <buf 可执行文件>
```

两个实测细节。**（一）`--buf` 要给绝对路径**：Windows 上 `subprocess` 的 `CreateProcess` 不认相对路径，传一个仓库内的相对路径会报 `FileNotFoundError`——一个与原因毫无关系的错误（与 `MSYS_NO_PATHCONV` 那条同一类：错的样子指着别的地方）。**（二）要用仓库钉住的那个 buf 版本**（CI 的 `protocol` job 里写着，含该 release 的 sha256）。本机没有它时，从那个 release 取本平台的二进制，并**先核 release 自己的 `sha256.txt`**：清单里的 Linux 条目必须与仓库 pin 的摘要逐位相同——对得上，才说明这份清单确实是那个 release 的，同一份清单里其它平台的条目也才可信，再用它核你下载到的那一个。生成物本身由 CI 复核，所以本机的 buf 是一次工具使用，不是一个新的 pin。

`.github/workflows/` 里的每个 action 都钉在**它那个 release 指向的 commit** 上，release 号写在旁边当注释（`uses: actions/checkout@fbc6f399… # v5`）。tag 是它的所有者能移动的名字，而这个仓库对其它一切取来的东西都做摘要核验（Gradle wrapper、服务端 jar、Bridge jar、buf CLI、测试数据、用例判据），action 是同一类东西——外部代码，带着本仓库的凭据运行。`check_workflow_pins.py` 拒绝没钉的，也拒绝**钉了却不说出自哪个 release 的**：一个没人能追溯回 release 的裸 SHA 是没人能复核的钉。换 pin 与换其它 pin 一样是一次评审动作——读 release 的 diff、解析 tag、一次提交里同时改 SHA 和注释。

## 复核一份封存好的证据

`minekin evidence verify <run-id>` 回答的是「字节还是那些字节」。它**不**回答「这些字节是否真的支持写在它们上面的那个判决」——判据（断言）属于测试域，产品代码不该 import `tools/`，所以那件事由测试域里的一个工具来做，对着同一个 bundle：

```text
uv run --no-project python tools/rejudge_evidence.py <bundle 目录>
```

它要求三件事各查各的：bundle 自己站得住、它点名的用例仍是**封存时那一版**、以及从封存字节重判出来的判决（result / expected / observed / failures 逐项）与记录一致。退出码 0 一致、1 不一致、2 判不了（字节站不住、用例版本搬了家、或 bundle 里没有判官当时的输入）。一份被改写过的 manifest——清空 `failures`、把 `observed` 填成 `expected`、`result` 改成 `PASS`，再重新生成 `bundle.sha256`——**能**通过 `evidence verify`，这一条能拒它。

把一份事件流重新过一遍会话状态机、再与它自称应当产生的投影比对。产品入口是冻结的那条命令，测试域另有一个工具；两条路读同一份封存 bundle 用的是**同一个深模块**（`adapters/evidence/trace.py`）：

```text
uv run minekin replay <evidence-dir>
uv run --no-project python tools/replay_evidence.py <bundle 目录>
uv run --no-project python tools/replay_evidence.py --fixture tests/fixtures/replay/session-preparing.v1.json
```

`--fixture` 是完整的检查：事件逐个核对 `payload_hash`、状态按 `domain/session_state.py` 那张冻结的迁移表折叠、结果与 fixture 自己的 `expected_projection` 相比。

bundle 那条路读的是**声明过的那一份**时间线，顺序是设计的一部分：先按 manifest 与 `bundle.sha256` 校验整个 bundle；再按 manifest 为 `bridge-trace.jsonl` 声明的**大小与摘要**读它，被校验的字节就是被解析的字节；然后才严格解析——UTF-8、一行一个 JSON 对象、空行、重复 key、未配对 surrogate、`NaN`/`Infinity`/`1e400` 这类非有限数一律拒绝。时间线封的是 SQLite 行，所以再严格读取每行的 `payload_json`，并以事件存储的同一条 canonical JSON 规则复核 `payload_hash`；最后才由 domain 把认证后的 payload 里的迁移折叠过状态机。分类只有两种，也必须是两种：字节不是封存时的字节、有没有声明的文件、或行内 payload 摘要自相矛盾，是 `STORAGE`；字节与内部摘要都站得住而它不是一段会话历史，是 `SESSION`。**哪一类由 domain 判**（`domain/replay.py` 那张表），adapter 只负责读文件、严格解析，然后把 domain 的规则串起来——它不定义会话语义。声明的大小只有这条路查：整包那一趟认为摘要已经蕴含长度，所以一个长度写错的 manifest 只有这里会拒，而且拒在解析之前。

**今天真实运行落到的正是后者那个稳定答案**：Core 的账本记的是「发生了什么」（`PlayableEstablished`、`JoinObserved`……），也**不记**「会话从哪个状态走到哪个状态」，所以一次真实运行的时间线里没有可折叠的东西，`minekin replay` 会稳定返回 `semantic_incomplete` / `NO_STATE_TRANSITIONS`。

一次迁移只从真实账本行的**认证 payload 里显式写出的 `from`/`to`** 读出来：两个字段都要有（只写一半是拒绝，不是补全），`from` 要与状态机当前状态一致（不一致说明记录与机器对不上，按 `TIMELINE_JUMPED` 拒，而不是照单全收），再按冻结表走到 `to`。普通事件行**不会**因为没有状态被拒——它不是一次迁移，只是一次没有迁移可折的记录。**不从事件名猜状态，也不把 W00 fixture 的 `payload.state` 方言当成账本格式**：那个方言只属于 `--fixture` 那条测试域的路，同一批行封进 bundle 就是普通事件，答案是稳定的 `NO_STATE_TRANSITIONS`。等账本开始记迁移（`CORE-STATE-TRANSITION-001`），这条路自己就会开始投影。

`tools/replay_evidence.py` 保留它自己的退出码 0/1/2；上面那两种分类在报告里的 `category` 字段，而 `minekin replay` 的退出码就是分类本身（`STORAGE` 12、`SESSION` 16）。

Bridge 协议与适配器可在无 Gradle、无 Minecraft 的情况下验证。第一条只编译协议内核；第二条从 Maven Central 按 SHA-1 校验下载固定 protoc 与 javalite，再编译 W20 适配器并跑自测。两条都只要求本机 JDK：

```text
uv run --no-project python tools/check_bridge_scaffold.py
uv run --no-project python tools/check_bridge_host_boundary.py
uv run --no-project python tools/check_bridge_protocol.py
uv run --no-project python tools/check_bridge_proto_java.py
```

`check_bridge_host_boundary.py` 与 `check_bridge_artifacts.py` 是**同一条边的两项检查**，词汇表在 `tools/bridge_host_rules.py` 里只声明一次：前者读源码（谁被允许写这些名字），后者读构建产物（编出来的 class 常量池、mixin JSON、access widener、entrypoint 与打包依赖里有没有这些引用）。产物门禁**需要产物**，因此它跟着构建走——已接进 Gradle 的 `check`（`./gradlew check` 会因违规而失败，这正是契约要的「构建必须失败」），要单独跑一次：

```text
uv run --no-project python tools/check_bridge_artifacts.py --artifact bridge/build/libs/minekin-bridge-0.0.0.jar
```

两种产物都认：Gradle remap 过的 jar（intermediary 名字）与 `check_bridge_proto_java.py` 桩编译出的 classes 目录（Yarn 名字）。名字表 `bridge/host-boundary-names.json` 由固定 Yarn 构建推导而来，所以两种拼写都能认；Yarn 版本升级时必须重推：

```text
uv run --no-project python tools/check_bridge_artifacts.py --derive-names \
  --mappings <loom cache>/1.21.4/net.fabricmc.yarn.<version>-v2/mappings.tiny
```

Bridge 必须用 Java 21。仓库中的 wrapper 配置不会在检出时下载 Minecraft 或 Gradle 工件；首次执行下列命令才会解析候选依赖：

```text
cd bridge
./gradlew --version
./gradlew check
```

`./gradlew check` **需要 PATH 上有 Python 解释器**：`checkHostBoundaryArtifacts` 把产物检查接进了 `check`，而那道检查是一个 Python 脚本。它按 `python3` 再 `python` 的顺序找（裸 Ubuntu 只有前者、Windows 通常只有后者），也认 `-PgatePython=<命令>` 这个属性。找不到时它会**先打一行 warning 说明原因和补救办法，再失败**——不是静默跳过：一道跳过的门禁与没有门禁是同一件事，而这个契约要的正是「构建必须失败」。**这也是为什么容器里那条构建命令要装 `python3`、并且要把 `tools/` 一起拷进去**（门禁与被守卫的模块分居两处，见开发 TODO 里那条实测）。

当前锁定工作流分两步：版本目录固定直接依赖，Gradle dependency locking 固定解析图。Java 21 环境第一次解析依赖后须生成并评审 lockfile 与 verification metadata，禁止把未评审的自动更新与功能变更混在同一提交：

```text
./gradlew dependencies --write-locks
./gradlew help --write-verification-metadata sha256
```

`verification-metadata.xml` 要**同时**记下每个平台会解析到的那一套摘要，而不是「生成它的那台机器」的那一套。按平台分类的依赖今天有九个：`jtracy-1.0.29-natives-*.jar` 与八个 `lwjgl-3.3.3-natives-*.jar`，Windows 与 Linux 两套都在里面（八个 lwjgl 的摘要对着 Maven Central 公布的 SHA-1 核过，jtracy 对着 Mojang 的 1.21.4 version manifest 核过）。补录的方法是在容器里按上面第二条生成、把文件取出来比对：Gradle 是**合并**而不是重写，所以 diff 应当只有新增行——第一次补 Linux 那九条时是 +27 行、−0 行。macOS 仍缺条目：没有人在那个平台上构建过，不凭猜测补。

Loom 给 remap 出来的依赖 jar 的每个 zip 条目盖上那次 remap 的时间戳，所以本地工件记下来的摘要**任何一次新构建都满足不了**——包括记下它的那台机器。这两类工件因此进了 `<trusted-artifacts>`（`net_fabricmc_yarn_.*` 与 `minecraft-merged-.*`，都是 Loom 自己合成的命名空间，没有人能在真实仓库里发布它们），而**被抓取的东西一条都没放宽**：映射、Minecraft 的 jar、Fabric API 与 loader、每个 native 照旧逐条核验，`verify-metadata` 仍是 `true`。豁免名单由 `check_bridge_scaffold.py` **逐字钉住**，加宽必须是一次有意的改动。实测：把 `bridge/.gradle` 与 `bridge/build` 挪走之后冷构建 `BUILD SUCCESSFUL`（此前同样条件下是 50 条 `failed verification`）。两个陷阱值得记住，因为都属于「看着配好了、其实什么都没验」：`<trusted-artifacts>` **必须在 `<configuration>` 里面**（放成兄弟节点时 Gradle 拒绝整个文件），而模式**默认按字面量匹配**，要当正则用必须写 `regex="true"`。想一次看全未核验项时仍然可以用 `--dependency-verification=lenient`（只报不拦）。

普通 CI 不下载 Minecraft 资产或启动图形客户端；真实 Fabric/Minecraft 矩阵只在受控 runner 执行并产出 evidence。

## 包边界

- `domain` 只包含纯值和规则，不导入 application、adapter 或基础设施模块。
- `application` 只依赖 domain 与 ports；SQLite、socket 和 subprocess 必须经 port。
- `adapters` 实现 ports，不决定 session 状态或生成高层结论。
- `entrypoints`/`cli` 只负责参数解析、装配、信号与退出码映射。
- `generated` 只放协议生成物，不手写领域默认值。
- `test-orchestrator` 与 oracle 属于测试域，不能被打进 `minekin-core` wheel 或 Bridge JAR。
