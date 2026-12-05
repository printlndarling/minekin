# 记忆子系统实施设计（S2-MEMORY-GATEWAY-DESIGN-001）

状态：实施设计（2026-10-06，依据的提交 `6c3f1be`）。上位契约是
[记忆检索、巩固与遗忘契约](memory-retrieval-consolidation-contract.md)；本文不重述契约，
只回答"按什么顺序、以什么形状把它落到本仓库"，并给每个切片标注**消费方**与**判据**。
契约里的设计结论（存着不等于想得起／带出处的证据／遗忘不改写历史／信任标签跨层保留／
本地检索优先／固定上下文预算／LLM 可建议不能权威写入）在没有逐条讨论时**原样成立**。

## 1. 现状（代码核验，2026-10-06）

已有：
- 事件账本（kin sqlite，append-only，带 `source`/`trust_class`/`payload_hash`）；
- 恢复包 `last-session-v1`：上次 run 的相位、`input_release`（nothing_held /
  released_recorded / not_released / unknown，digest+顺序+generation 校验）、
  `server_profile_id` 与 `current_world_applicability`；技能经验 `skill-experiences-v2`
  （按技能聚合的结果/原因模式，带 freshness/applicability 标签）；
- persona（种子可复现 + manifest）与模型 offer 的证据纪律（系统提示明说历史≠现状≠许可）。

没有：按锚点（人物/地点/目标/时间）的情节检索；`MemoryContextPacket`；承诺；信念/关系
存储；网关写路径（模型文本→记忆的任何通道）；上下文预算的显式"省略了什么"。

## 2. 落库形状（决定，先于任何编码）

1. **情节事件＝现有事件账本**，不另起第二本：`SkillStepRecorded`、`InputReleased`、
   `SessionStateTransitioned` 等已经有信任标签与 digest 纪律。新增种类才写新事件类型。
2. **物化信念＝各自的表**（后续切片），行必须携带支持/反对事件引用与版本；
   禁止无证据行。承诺不走新表：它以带 digest 的事件行落在现有账本里（切片 B 补记）。
3. **读路径先行、写路径后到**：读只碰账本/表，永远不产生"故事"；写路径（网关）只在
   切片 B/C 出现，且只接受两类写者——Core 自己（既有）与**经校验的候选记录**
   （模型建议也走后者，`trust_class=MODEL_SUGGESTED`，schema+证据引用+预算校验后才落）。
4. **检索一律确定性键优先**（kin/run/goal/事件类型/位置序），embedding 不在首版。

## 3. 切片排序（含消费方与判据）

### 切片 A（可立即建）：目标域情节召回 `recall_goal_history`

- **先补一格写侧（核验发现）：** 今天的 `SkillStepRecorded` payload 不带产物——
  按产物检索无从谈起。切片 A 先给 payload 加一个有界的 `product_id` 字段：值取
  步骤**自己 outcome.details 里**的产物（craft 类步骤有；没有的写空），
  CORE 来源、单字段、不改既有键（先红后绿钉住 payload 形状）。
- **形状**：`recall_goal_history(database, kin_id, product_id, exclude_run_id, limit)` →
  有界 packet：按位置倒序的最近 N 条**产品相关**结果（`product_id` 命中的步骤，含技能、
  结果与原因），每条带 `run_id`/`position`/`result`/`reason`/`observed_at_utc`/
  `source`/`trust_class`；没有命中 → `status: "not_retrieved"`（**不是空故事**）；
  损坏行跳过并计数（`skipped_unreadable`），不使整包失败；扫描上限沿用
  `skill_history.py` 的 `scan_limit`/`records_omitted_within_scan` 先例。
- **消费方（真实存在）**：心的决策输入——今天的 `skill_experiences` 是**按技能**聚合，
  回答不了"为这个目标我最近试过什么、停在哪"；目标域召回直接进摘要的
  `session_history`，让模型在重复失败路线上改道（首版唯一有现成消费方且不改写者的切片）。
- **判据**：单测（写侧 payload 形状钉；读侧有/无命中、损坏行跳过、跨 run 只认锚点、
  只读不写字节不变）；活体读数等窗口（模型在摘要里引用历史失败并改道的理由逐字）。
- **2026-12-06 补记：旧行现在真的能被读到。** 读侧原本要求每行都有 `product_id`，
  缺少这个键的行被当成不可读而丢掉，于是“旧目标标签”这条路径看不到它本来要服务的行。
  现在缺少该键的行照常解码，按 `goal_product_id` 或 `goal` 关联；每条记录带
  `association`，说明是哪条事实把它连到当前目标。旧标签 `hold_<product>` 写作时没有
  命名空间，因此只用于 `minecraft` 或未带命名空间的产品名；`modded:` 下的同名产品
  不会借用旧行。
- **2026-12-06 补记：读取按锚点取行。** 三条按锚点的检索原先都取某类事件最新的固定
  行数，再在 Python 里丢掉不相符的行。安静的账号、没有坐标的步骤、与目标无关的步骤
  会占满窗口，更早的事实永远读不到，扫描上限名义上属于这个锚点，实际属于整张事件表。
  现在查询先用 `json_valid` 判断文本能否解析，再用 `json_extract`/`json_type` 只返回
  带该锚点的行，扫描上限才按锚点计数。旧目标标签的规则收在一个函数里，查询与解码
  共用同一份判断。`records_omitted_within_scan` 因此只数已匹配但没有放进包的行。
  事件表没有在 payload 字段上建索引，数据库仍按 `event_kin_position` 从新到旧找够
  匹配行，代价取决于锚点行离现在多远；在这类字段上建索引会改动共享表结构，本轮
  不做，等真实读数再定。
- **不做**：不写任何表；不改模型 offer 的系统提示（现有纪律已覆盖"历史≠现状"）。

### 切片 B（需要写者治理）：承诺

- 写者＝模型建议经网关校验（候选 schema：`commitment`/`evidence_ref`/`due?`），
  Core 侧建表 + resume 装载"未完成承诺及期限"；触发"记得但要重验"的阅读规则。
- 消费方：下一会话的目标/计划与恢复包。判据：候选拒绝矩阵（无证据/越权/超预算），
  重启后承诺仍在、且不作为动作许可。
- **2026-12-06 补记：系统提示开始指向恢复包的真实字段。** 提示原本写
  `session_history.unfinished_commitments`，而恢复包写入的键是 `commitments`，
  模型被指向一个不存在的字段。提示已改为 `session_history.commitments`；新增一条
  测试从提示里取出所有 `session_history.<name>`，逐个核对恢复包实际有的键，下一次
  改名会先让测试失败。
- **2026-12-06 补记：承诺可以关闭和修订。** 承诺原先只增不减：账本里只有
  `CommitmentRecorded`，读侧把每一条都当成未完成。现在模型在决策里可以带
  `close_commitment`，写清要结束的承诺（恢复包 `commitments.records` 里的
  `event_id`）、结果（`fulfilled` 或 `abandoned`）和依据（本次请求展示过的引用）。
  修订用 `commit` 里的 `supersedes`，写被替换的 `event_id`。两个引用都必须是
  恢复包真正展示过的行，凭空写出的编号会被拒绝；拒绝照常落账，用与创建相同的
  `CommitmentRejected` 事件，原因分类名单独说明是哪一种。接受的结果是
  `CommitmentClosed` 事件；修订是一条新的 `CommitmentRecorded`，payload 带
  `supersedes_ref`。读侧升到 `commitments-v2`：同时读两种事件，减掉有有效关闭事件
  的行和被更新行替换的行，其余仍按位置倒序带出，原行不改写。关闭和修订只由模型在
  已被采用的决策里提出，Core 不自行判断承诺是否完成，也不解析期限。恢复包只展示
  本次会话开始前已经落账的承诺，因此同一次运行里新提出的承诺不能在这一次运行里被
  关闭或修订。新增 19 条测试；全量测试 4370 通过、6 跳过、0 失败。未验证：真实模型是否会关闭或修订
  承诺，以及关闭后它是否停止把旧承诺当成当前目标，两者都需要活体窗口。

### 切片 C（等社交/地标面）：人物与地点的信念

- 依赖玩家聊天身份面与地标观察（S3-SOCIAL / 世界上下文契约）；先有观察才谈巩固。
- 遗忘策略（降优先级、标记陈旧）在此切片随信念版本一起落。
- **地点面已交付（2026-10-16，`recall_place_history`，`place-history-v1`）**：步骤行带
  `place`，世界作用域取该 run 自己的 `AuthPolicyFrozen` profile；只携带同 profile 的坐标，
  当前世界未命名即 `world_unknown`。人物/地点的**信念物化**仍待本切片后续。

## 4. 明确不做与仍未知

- 不做 embedding/向量召回（契约首版不依赖；保持纯确定性）。
- 不做模型文本的原文持久化；建议永远只有"候选+引用"。
- 跨世界命名空间的记忆作用域：现有账本只记录服务器档案，没有能区分“同档案不同存档”
  的事实。要建立可比键，必须由获授权的写者记录世界身份，这属于新增事实源，本轮不做。
  读侧因此把 `world_identity` 报为 `unconfirmed`，并写明原因
  `profile_is_not_a_save_key`，不再让 `same_profile` 暗示同一存档。2026-12-06 已在
  地点召回和上次会话记录落地，系统提示同步说明这个限制。
- 情节保留期限与预算数值等到真实读数再定，不预填。

## 5. 与现行纪律的接口

- 模型 offer：任何新字段进 offer 前过 `BEHAVIOR_PARAMETERS`-式的声明与系统提示纪律；
- 审计：切片 A 的 packet 只出现在摘要/文档，不写账本；切片 B 的每次接受/拒绝写
  事件（`source=CORE`，`payload` 带候选引用）；
- 所有权：本文件不改变任何 `current_next`；切片 A 的画卡时先核 `skill_history.py`
  是否有可复用的扫描纪律（`scan_limit`/`records_omitted_within_scan` 已有先例）。
