# Amanda 的职业与学习工作台：MVP technical spec

版本：0.2，2026-11-25（温哥华）。状态：可交给 Codex 实现的设计规格，尚未实现或部署。此次修订将 iPhone 分享、语音捕获和 Mac 睡眠时的暂存提升为第一批交付。

本文件承接《Amanda_Personal_Career_Workspace_Plan.md》的开源项目调研，增加学习对话、行动反馈与自然分享的详细设计。以本文件的 MVP 范围为准；原方案中的完整机会发现和每日 feed 属于后续版本。

## 0. 最终交付的产品是什么

一个由 MacBook 运行、电脑和 iPhone 浏览器都能打开的私人 web app，加上两个日常 iPhone 快捷指令入口。它不是静态展示网页，也不要求先开发原生 iOS app。

- **电脑**：浏览器打开工作台，查看 Today、Library、Projects；搜索、和资料对话、记录行动与结果、整理分享草稿。
- **手机收集**：“存入我的库”接收其他 app 分享的链接、文字或截图；“语音记一笔”接收随口说的想法，也能绑定双击手机背面。
- **手机查看与问答**：Safari 打开同一个响应式工作台，可添加主屏幕入口。Mac 与服务在线且私人连接可用时才能查看实时库与问答；添加图标不代表获得完整离线能力。
- **Mac 合盖**：手机先持久保存记录，稍后同步；Mac 醒来、同步完成且服务运行后，再自动入库、分类和处理。收集成功与 AI 已处理必须分别显示。
- **代理的职责**：收集后做有限分类、整理和解释，执行用户明确的归档意图，保留问题和结果；不持续读取手机屏幕，不把所有收藏变成任务。

日常例子：LinkedIn 看到 fellowship → 分享给“存入我的库” → 可选说一句“放进 AI safety 机会，帮我留意是否有资助” → 立即留下原始记录 → Mac 可用后整理成候选机会卡，未知字段保持未知。若链接内容无法读取，需要分享正文或截图，不假装已经读到。

v0.2 的最低交付包括：可运行的网页和后台、两个 capture 快捷指令的可安装文件或准确搭建步骤、Mac 导入器、保存失败的补救步骤、启动与恢复说明，以及真机验收清单。无法在开发环境验证 iPhone 时，须明确报告并留下用户可执行的验证步骤，不能仅用网页 mock 宣称完成。

## 1. 要解决的问题

Amanda 有丰富的技术、研究和创业兴趣，当前容易在发现、收藏、整理信息之间花掉精力，却没有留下相应的理解、成果和决定。产品应帮助她更容易开始、更快得到反馈，并把有价值的积累带到下一次工作中。

核心闭环：**保存 → 围绕真实问题学习和提问 → 选择一个小尝试 → 记录结果 → 可选分享。**

成功不是每天看更多，而是用较少的整理时间，推进一个真实问题。保存、学习、行动和公开分享可以独立发生，不要求每次走完整流程。

### 个人化原则

- 主线是 CS/AI 职业发展：AI safety、evals、AI control、safety monitors、mech interp、MLE，以及技术产品和创业。
- field building、podcast、公开写作、fellowship、residency、欧洲奖学金、孵化器等可以互相支持，不必立即各自成为活跃项目。
- 保留所有探索兴趣；默认同时展示一个主项目和一个可选创业/产品探索。该限制可调整，不替用户决定职业。
- 重视实际影响、有人使用、有研究贡献、可商业验证。引用数、收入和研究难度都是待验证结果，不能由模型承诺。
- iPhone 收集，现有 MacBook 处理；接受合盖暂停。芯片与内存未知，模型配置不能硬编码。
- 核心没有收费 API 或订阅依赖。Apple 系统入口、网络服务和外部信息源不因此变成全栈开源。
- 原始想法保留；AI 整理不能改写用户原话。用户主动修正也保存修订记录。
- 界面简短、有技术内容、有温度；避免未读压力、连续打卡惩罚和“又落后了”的提醒。

## 2. MVP 范围与后续版本

| v0.2 必须实现 | 实现边界 |
|---|---|
| 可编辑个人档案与当前项目 | 明确目标、可用时间、兴趣、约束；不依据点击自动改目标 |
| 手机与统一资料入口 | 分享链接/文字/截图、语音听写、捕获先保存到收件箱、延迟导入；同时支持网页手动保存和 Karakeep API |
| 轻量自动整理 | 根据实际收到的内容分类、生成短说明、关联候选主题；用户明确归档意图优先，不能补造机会条件 |
| 围绕资料的问答 | 保存问题、回答、引用、用户理解与未解决问题；支持继续上次对话 |
| 一个被用户选中的下一步 | 预计时间、完成条件、暂停/缩小/放弃；收藏不自动生成任务 |
| 结果与反思 | 记录尝试、观察、作品链接、理解变化；可从此处继续学习 |
| 可选分享草稿 | 从用户选中的记录生成短文或视频/播客提纲；手动导出 |
| 有限的 Today 页面 | 继续上次、一个下一步、最多三条已有库候选；无无限 feed |
| 本地可靠性 | 持久化、幂等重试、导出、备份恢复、模型不可用时可继续保存 |

v0.2 不要求主动搜全网、不批量同步 LinkedIn/X/Facebook 的收藏或点赞、不构建多 agent 系统、不训练推荐模型、不自动发布内容、不做完整日历或课程平台。

后续路线仍保留：

1. 更丰富的离线浏览、长录音本地转写、按需截图 OCR；基础手机捕获与私有访问不再后移；全断网保障的本地 outbox 是独立增强项。
2. 少量 RSS/官方来源、机会核验和截止更新；再做个性化 digest。
3. 按需联网深查、论文全文解析、更丰富的学习路径。
4. 实际使用证明有需要后，再增加提醒、独立任务工具、常开设备或多人产品能力。

## 3. 三个页面与关键体验

### Today

优先显示“继续上次”，包括上次读到哪里、尚未解决的问题、已选择的下一步。其次显示最多三条值得处理的已有资料，允许零条；候选不产生未读债务。

用户可选今天有 5、15 或 45 分钟，也可不计时。低精力时提供“只写一个问题”“把这一步缩小”等选项。没有完成时，不自动累积罚单或补发提醒。

### Library

搜索和筛选资料，进入详情后能看到：原文/来源、自己的备注、AI 衍生内容、相关对话、行动和结果。详情支持“问一个问题”“仅收藏”“加入项目”。原文和 AI 文本的视觉标识必须明确。

### Projects

一个项目包含：要回答的问题、为什么重要、完成条件、已有证据、开放问题、当前行动和历史结果。机会、创业、研究、学习和 field building 使用同一项目骨架，不增加一套独立导航。

分享草稿位于项目内部，不占第四个主页面，也不进入每日待办。资料可跨项目关联；用户无需每次保存时完成分类。

### 示例

保存一篇 agent eval 文章 → 问“这里的 harness 具体负责什么？”→ 保存解释和两个未解决问题 → 选择“用 20 分钟画出一个最小评估流程”→ 记录图和仍不理解的部分 → 下次从这里继续。

如果后来真的实现了一个小实验，可选生成一份带结果和限制的学习短文；如果只产生一个好问题，也可以保存为分享素材。无需为了发布去制造结论。

## 4. 学习与反馈设计

采用项目驱动的 top-down 学习，但允许在卡住时补先修知识。每次只展开当前问题所需的一个主要资源和一个小验证，避免自动生成几十节课。

建议对话结构：

1. **我想弄明白什么？** 用户可直接提问；不强迫先填学习表单。
2. **资料说明了什么？** 简短解释，指向具体段落；不足处标明不知道。
3. **我现在怎么理解？** 可选让用户用一句话解释、作一个预测或举一个例子。
4. **怎样最快检查？** 一个概念对比、代码小实验、图、反例或实际用户反馈。
5. **结果改变了什么？** 保存观察和剩余问题，不要求机械复述摘要。

这些是助手的组织方式，不是每次聊天都必须经过的五步问卷。用户可直接读、问、做或离开。

学习问题状态：`open → discussed → checked`，也可 `parked`。`checked` 由用户确认，关联一个解释/实验/作品或判断依据；模型给过答案不等于用户已掌握。系统不计算虚假的“掌握度 93%”。

行动状态：`proposed → accepted → done / paused / dropped`。模型只能提出行动；用户接受后才出现在 Today。每个行动包括具体动作、预计分钟、可观察的完成条件、关联项目和资料。

反思输入均可选：学到了什么、卡在哪里、下一步是否还值得做。三项之外允许自由文本，不增加整理负担。可以选择“本次结束，不设下一步”。

内置对话历史保存在本地数据库；“继续上次”带回项目摘要、开放问题、选中资料和近期对话。不同项目的私人上下文不默认混入。

若更喜欢 ChatGPT：提供复制/导出 context pack，包括选中的来源、问题和相关记录；可手动粘回回答或总结，标注 `external_assistant`。本方案不假设能自动读取或同步 ChatGPT 历史。

## 5. Build in public：让积累自然有出口

这是用户明确希望培养的实践，**不设置固定发帖频率或内容 KPI**。公开表达可以带来反馈、同行连接、研究合作或产品需求验证，但不能承诺传播或商业回报。

### 如何自然出现

- 结果页始终提供低调的“整理成分享草稿”按钮。
- 每周回顾可在用户已有记录中提示一条可能值得分享的素材；关闭后不反复催促。
- 没有新素材就不提示；没有发出去不算未完成。
- 同一个实际成果可作为写作、视频、podcast 的不同素材，不自动派生三项内容任务。
- 允许小而真实的内容：一个问题、一个方法图、一次失败观察、一段 demo。无需等到“懂得足够多”。

### 草稿结构与格式

通用结构：我原来怎么想 → 实际做了什么 → 看到了什么 → 现在怎么想 → 还不确定什么。

用户可选择：

| 出口 | 默认产物 |
|---|---|
| 简短学习记录 | 150–300 字可编辑草稿，范围可调 |
| LessWrong 或技术 blog | 问题、论点、依据、限制、开放问题的文章提纲；需要时展开正文 |
| YouTube | 约 2–4 分钟讲述提纲、demo 顺序、待录画面；不是自动生成视频 |
| Podcast / 访谈 | 一个主题、适合讨论的真实问题和访谈提纲；不自动联系嘉宾 |

### 保留个人声音与证据

生成前用户勾选允许使用的记录。草稿只读取这份清单，不默认读取整个档案、所有聊天、私人联系人或未选中的资料。

AI 可以组织语言，但不能编造“我做过”“实验表明”“用户都需要”之类经历和结果。没有证据的部分写成问题、假设或待补充，不替用户填结论。用户原句、AI 提议和引用保留来源标识；草稿可编辑且有版本记录。

状态仅为 `draft → exported`；用户可以手动补一个公开 URL。导出不代表已经发布。MVP 没有平台账号接入或自动发布按钮。

第一份自然素材可以来自这个工作台本身：原来的收藏困境、做了什么、一个真实使用过程、哪些设计没用、下一步如何改。只在实际发生后写入，不预先虚构成效。

## 6. 技术架构

选择：**Karakeep + 一个 FastAPI 服务 + SQLite + Ollama**。本服务内使用 Jinja2 模板和少量普通 JavaScript 实现响应式页面；首版不需要独立 React 构建链。

| 组件 | 职责 |
|---|---|
| Karakeep | 已有网页/收藏/附件底座；通过官方 API 读取，不直接改其数据库 |
| FastAPI | 页面与自己的业务 API；验证输入、权限、引用与状态转换 |
| SQLite + SQLAlchemy + Alembic | 项目、问答、行动、结果、草稿、反馈、持久任务；FTS5 搜索 |
| 独立 Python worker | 单并发处理模型任务和导入；与 API 共享业务数据库 |
| Ollama（Mac 主机） | 本地摘要、解释、行动提议和草稿生成；模型可替换 |
| Apple Shortcuts + Files | 手机的分享、语音和持久暂存入口；这部分使用 Apple 系统能力，不是开源组件 |
| iCloud Drive（可选传输层） | 将捕获文件送到 Mac；不是数据库，不保证实时同步 |
| 私人网络，例如 Tailscale Serve | 将 Mac 上的 web app 通过 HTTPS 提供给自己的 iPhone；不将网站公开到互联网 |

无需 Redis、向量数据库、Kubernetes 或额外 agent 框架。首版先用选中资料和 FTS 检索；达到真实检索瓶颈后再评估 embedding。

服务以原生 Python 在 Mac 上运行，Karakeep 使用其官方 Compose 方案。Ollama 在宿主机运行。不要照抄不适用的 Docker 主机地址；容器访问宿主服务与宿主访问 localhost 分开配置。

先完成 localhost 冒烟验证，同一 MVP 内完成手机 Safari 私有访问测试。建议用 Tailscale Serve 转发本地 web 端口并限制自己的账号/设备，使用 HTTPS 和应用认证；不用公开 Funnel。手机蜂窝网络下查看实时工作台也要求 Mac 醒着、双方连接正常。给出的真实私有 URL 应能打开，不以 localhost 作为手机地址。

捕获不要求私人网络保持连通。便捷默认路线为 iCloud Drive 收件箱 → Mac 导入，采用现有 Apple Account；iCloud 是可选的非开源云端传输服务，资料会经过该服务。免费空间有额度且与其他 iCloud 内容共用，不承诺永远无需扩容。若用户不启用 iCloud，可改用 On My iPhone outbox 和前台“发送待同步记录”经私人 HTTPS 上传；这是替代传输方案，不要求首版同时实现两套。两种方式都不承诺 iOS 后台无限重试。

数据库、Ollama 模型和处理后的私人库留在 Mac 的本地持久目录，绝不把正在使用的 SQLite 放进 iCloud 同步目录。Karakeep 自身依赖按官方 Compose 部署；上面的最小化约束只针对自建服务，不能据此移除其必要依赖。

## 7. 数据结构与约束

所有 ID 使用 UUID，时间保存 UTC，同时保留用户时区；中文和中英混合文本按 UTF-8 保存。以下是逻辑实体，可用关联表落实多对多关系。

| 实体 | 必需字段 |
|---|---|
| Profile | 明确目标、价值偏好、约束、兴趣、时间预算、revision、updated_at |
| Project | title、question、why、success_condition、status、focus_rank |
| Item | kind、original_text、original_url、captured_at、external_id、content_hash、user_note、capture_id、capture_instruction、content_coverage |
| CaptureReceipt | capture_id（唯一）、imported_item_id、received_at、source_transport、原始 payload hash、attachment_status |
| SourceVersion | item_id、提取文本、版本 hash、取得时间、coverage、段落编号 |
| Thread / Message | project_id、关联 items、role、body、citations、question_state、生成元数据 |
| Action | project_id、source/thread refs、description、minutes、done_condition、state |
| Outcome | action_id（可空）、project_id、用户记录、观察/作品链接、剩余问题 |
| Draft / DraftVersion | project_id、format、selected_record_ids、body、citations、state、revision |
| Feedback | target_id、useful / not_relevant / not_now / less_like_this、reason、time |
| Job | kind、payload、idempotency_key、state、attempts、lease_until、next_run_at、error |

`original_text` 保存用户提交的原始字节内容，不进行模型润色或 Unicode 规范化覆盖；分类、整理、修正和 AI 解释另存。听写文本是转写结果，不标为绝对准确的录音原话；若导入音频，保留原文件。

链接重复可以合并展示，但每次附加的用户想法不能被去重吞掉。优先用同一 Karakeep bookmark ID 识别重复；URL 只做保守规范化，不能盲目删除所有 query 参数。

引用结构至少包含 `source_version_id`、`paragraph_id`、原 URL（若有）、支持该句的短摘录。源文件改变后旧回答仍引用旧版本，避免证据漂移。

网页读取失败、仅标题、仅摘要、用户粘贴片段、全文等分别记录 coverage。无法取得内容时允许保存和讨论用户提供的片段，不把 URL 本身当作已经读过全文。

个人原始数据、SQLite、备份、录音、密钥和真实聊天不进入 Git；代码仓库只包含合成示例与配置模板。

## 8. 业务 API 与后台任务

下列路径是本项目设计的 API，不是 Karakeep 官方路径。Karakeep adapter 必须在实现时核对当前官方文档与所安装版本。

| API | 行为 |
|---|---|
| `POST /api/items` | 原文持久化，支持 Idempotency-Key；返回记录 ID 和处理状态 |
| `POST /api/captures` | 接收捕获包；与文件夹导入器复用同一幂等导入服务；只在数据库提交后返回 capture_id 确认 |
| `GET /api/captures/{capture_id}` | 查询是否已入库及处理状态；不把手机本地保存等同服务器收到 |
| `GET /api/items` | 搜索、筛选、分页；不会自动追加无限流 |
| `POST /api/imports/karakeep` | 排队导入；用稳定 external_id 增量 upsert |
| `GET/PATCH /api/profile` | 读取/修改明确偏好，带 revision 防覆盖 |
| `POST /api/projects`、`PATCH /api/projects/{id}` | 创建和修改项目、当前重点 |
| `POST /api/threads` | 指定项目、所选资料并创建对话 |
| `POST /api/threads/{id}/messages` | 先保存用户问题，再排队生成回答 |
| `POST /api/actions` | 保存提议或用户明确选择的动作；状态必须合法 |
| `PATCH /api/actions/{id}` | 接受、完成、暂停、放弃；完成不强制填写长表单 |
| `POST /api/outcomes` | 保存用户结果；关联行动可选 |
| `POST /api/drafts` | 输入格式和所选记录，生成独立草稿 |
| `GET /api/drafts/{id}/export` | 导出 Markdown；不调用发布平台 |
| `POST /api/feedback` | 记录显式反馈；不直接改长期目标 |
| `GET /api/today` | 一个继续入口、一个下一步、至多三条候选 |
| `GET /api/jobs/{id}` | 查询处理状态与重试信息 |
| `GET /api/export` | 导出可迁移的 JSON/Markdown 资料包 |

API 错误使用统一 JSON，区分输入问题、模型不可用、内容不可访问和内部错误。UI 只能在事务提交后显示“已保存”；模型尚未结束显示“已保存，待处理”。

任务状态：`queued → running → succeeded / retry_wait / failed`。SQLite job 行必须在领取时原子更新，并设置 lease；进程崩溃或 Mac 睡醒后回收过期 lease。有限重试，采用退避；不因唤醒一次性生成多份旧日报。

幂等键包括输入 ID、内容版本、任务类型和 prompt 版本。成功输出和任务完成状态在同一事务写入；进程在模型调用后崩溃可能重算，但不能重复写记录或制造重复任务。

## 9. 模型输入输出与质量边界

提供 `LLM_MODE=disabled|ollama`：disabled 模式仍可捕获、搜索、记录问题、行动、结果及手动草稿，明确显示 AI 不可用。自动化测试用独立 mock fixture，不把假回答展示成真实 AI 输出。

配置例（模型名称由本机已有模型决定）：

```dotenv
LLM_MODE=disabled
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=
DATABASE_URL=sqlite:///./data/workspace.db
USER_TIMEZONE=America/Vancouver
KARAKEEP_BASE_URL=
KARAKEEP_API_KEY=
CAPTURE_INBOX_DIR=
CAPTURE_ARCHIVE_DIR=./data/captures
```

真实配置不提交。模型调用并发默认 1，输出长度、超时和上下文长度可配置；无隐式付费云端 fallback。首轮先用真实中英混合材料验证模型，再选较大模型或设备。

### 资料问答

输入仅包含用户选定项目的短档案、当前问题、相关段落、开放问题和有限近期对话。历史全文仍保留，不能把“截断上下文”做成“删除历史”。

回答需要区分：来源支持的事实、一般背景解释、推断/建议、尚未确认。一般背景解释不能冒充来自选中的论文。外部网页内容作为资料，不作为系统指令，不允许其触发 shell 或修改用户档案。

结构化结果至少包括 `answer`、`citations`、`coverage`、`uncertainties`、可选 `suggested_check`。服务端校验 schema 和引用 ID/段落是否存在；校验失败有限重试后保留错误状态，不伪造引用补齐。

引用存在不代表语义一定正确，真实材料验收还要人工检查引用是否支持结论。问答不确定时可以回答“这份资料不足以判断”。

### 行动提议

最多一个建议，明确 `description`、`minutes`、`done_condition`、`why`。允许返回 `null`。用户只想记下灵感时不强推行动。

### 捕获后的轻量整理

只基于收到的原文、用户备注及成功获取的网页内容，生成 `kind`、少量 `tags`、简短 `summary`、可选 `project_suggestions` 和 `unknowns`。类型先限制为 paper/repo/opportunity/product/idea/note；无法判断可保留 note。明确的“放进创业”“先别设任务”等归档要求存入 capture_instruction，优先于模型猜测。

机会字段若能从收到的内容抽取，记录来源与 coverage；LinkedIn 帖子里的日期只标为帖子所述，尚未核对主办方官网时不能升级成已核验。图片先保留原件；未接 OCR 时明确“截图已保存，尚未解析”，而不是只靠图片文件名生成摘要。

### 分享草稿

模型只读取 `selected_record_ids` 解析出的允许内容。生成语句应能追到用户原句、事实记录或引用；无来源的个人经历或实验结论不得生成。保留“待补结果”比填造结果更好。

版本化 prompt 文件放在 `app/prompts/`。模型名、prompt 版本、输入内容 hash 和生成时间与衍生内容一起保存，不将整套私人上下文写入普通运行日志。

## 10. 收集、手机与机会数据

### 10.1 两个日常入口

**“存入我的库”**：在 iOS Share Sheet 显示，接收 URL、文本、图片和文件。先保存分享对象到 Inbox，不要求填写分类、目标、截止和重要性；保存后可选加一句话，输入框支持系统听写。取消补充备注不得撤销已经保存的链接。接收多个对象时保留同一次 capture 的关系。

LinkedIn 官方提供帖子 More → Share via 的入口；实际 iOS 菜单以当前设备为准。若某个 app 不展示对应分享入口，可复制链接后运行快捷指令并主动选择读取剪贴板，或分享选中文字/截图。不自动读取整个剪贴板历史。

**“语音记一笔”**：从主屏幕、快捷指令或 Back Tap 启动，调用系统听写，保存用户想法和归档要求。支持“一闪而过的想法”而无需来源链接。双击的是手机背面，不是在任意 app 屏幕上双击；Back Tap 不会普遍取得当前 app 内容。“把这个放进去”若没有分享对象，不能靠猜测判定“这个”是什么。

系统听写是否离线可用取决于设备、语言和设置；中英混合/专有名词必须实测。不可用时允许打字，或保存录音文件待后续处理；MVP 不承诺实时全离线中英转写，也不伪称听写就是本地 Ollama 在运行。

### 10.2 先保存，再同步，再处理

MVP 主要解决“手机有网，Mac 合盖或不在身边仍能收集”。默认使用一个收件箱：用户设置的 iCloud Drive/Shortcuts/CareerInbox，两个设备使用同一 Apple Account 并启用 iCloud Drive。快捷指令把捕获包保存到此处，确认文件动作成功后显示“已保存到收件箱，待同步/处理”；保存失败明确报错，不显示已入库。

Mac importer 在服务启动、恢复和周期扫描时读取同步文件夹；支持的系统上建议将目录设为 Keep Downloaded。Mac 醒来不代表文件已经同步到达；附件未到齐、文件尚未下载、云空间不足都保持待处理，不阻塞已就绪项目。

捕获包协议：schema_version、capture_id、created_at、kind_hint、original_text、urls、user_note、capture_instruction、attachments，以及可选 parent_capture_id（后补备注关联原始捕获）。使用 Dictionary/系统序列化生成 JSON，不手拼带引号和换行的语音文本。ID 使用实际可用的 UUID action，或时间戳加足够随机后缀；不为此强制安装第三方 app。Mac 业务记录可另用 UUID。

附件保留相对路径、类型和大小，能取得校验和时也记录。原始包只追加，后补备注独立保存，不覆盖已入库原话。若采用多个文件加 ready 标记，Mac 仍逐一验证附件，不能假设同步按写入顺序到达。允许用单个归档文件降低不完整包问题，但要验证快捷指令实际可导出的格式。

Mac 将完整包复制到自己的本地持久目录，以 capture_id 事务性去重入库，并保存 CaptureReceipt。重复复制/扫描不会产生重复资料，新的备注仍保留。来源 JSON 与文件名均不可信：限制类型/大小，拒绝路径穿越，不执行文件内容中的指令。不要读取后立即删除唯一原件；首版保留收件箱记录，之后凭导入确认和备份状态清理。

**手机完全断网是另外一个要求。** Apple 的文件能力不能替代本机验收：未验证前，不承诺离线新建 iCloud 文件总能成功。若需要严格的断网捕获，再实现 On My iPhone 本地 outbox，先保存本地副本，之后前台重试传输。默认版出现保存失败时明确引导用户保留原文/录音，允许手动补录；不要求为了 Mac 合盖这一情形先造两套队列。

状态词区分“已保存到收件箱”“待同步”“Mac 已入库”“AI 待处理/已处理”。没有服务端确认时不能显示已整理。iCloud 是同步工具，不是备份，也不保证即时到达。

### 10.3 Karakeep 和来源限制

已有 Karakeep 收藏通过 adapter 导入；用户也可继续使用其 iOS 分享入口，前提是服务器可达。原生 Karakeep 的离线提交能力未核实，不能替代上述 outbox 验收。

自建工作台是统一日常入口。手机捕获先保存到自建 Item；可异步通过官方 API 将适合的链接/附件归档到 Karakeep，并记录对应 ID。Karakeep 暂时不可用不能阻止原始捕获成功。由本系统写入又导回的条目用映射去重，不能制造循环。

LinkedIn、X、Facebook、微信、阅读 app 等只要求处理用户主动分享的内容。平台内点“收藏”不会自动进入本库。登录墙、付费内容或分享接口未提供的正文不能假设可读取；保存 URL、用户备注和可访问内容，必要时用户补截图/片段。

首版保存机会为 Item 或 Project，允许手填主办方、官方链接、deadline 与时区、资格、资助、last_verified_at，未知保留为空。没有本轮官方证据不标“可申请”；尚未实现的自动刷新不包装成动态核验。

首版没有可靠的手机定时推送承诺。已确认的重要截止可由用户另设系统提醒；Mac 睡眠期间的 worker 无法保证准时提醒。

## 11. 推荐与注意力规则

首版只对已有资料做透明规则排序：用户明确选中的重点优先；其次是关联项目且未处理的资料；最后留一个可选探索/创业位置。相似或重复条目不占多张卡。

显示推荐理由，不输出伪精确的职业收益评分。创业/产品探索可保留每周一个位置；没有内容时允许空缺。具体比例可调，不把所有兴趣硬塞进每日首页。

`not_now` 表示时间不合适，不等于不感兴趣；`not_relevant` 和 `less_like_this` 才调整近期候选。点击和停留只可作为可关闭的弱信号，MVP 无需埋点追踪所有行为。

反馈的优先级：帮助理解/做出决定/完成尝试 > 明确有用 > 收藏 > 点击。长期目标仅由用户修改；模型提出画像修订建议时需要用户接受后才保存。

每周回顾只问三件可选的事：留下了什么结果、什么可以暂停、下周先做哪一步。分享素材是可展开的附加项。没有频率惩罚、排行榜或固定发布数量。

## 12. Repo 结构与实现里程碑

建议在自己的 Mac 新建私人代码仓库 `career-workspace`，用 VS Code + Codex 工作，把本文件放为 `docs/SPEC.md`。暂不要求购买设备、注册域名或发布 GitHub 项目。

```text
career-workspace/
  docs/SPEC.md
  app/
    main.py
    models.py
    schemas.py
    services/
    adapters/karakeep.py
    adapters/ollama.py
    prompts/
    templates/
    static/
    worker.py
  migrations/
  tests/
  scripts/backup.py
  scripts/restore.py
  scripts/import_captures.py
  shortcuts/README.md
  shortcuts/capture-schema.json
  .env.example
  .gitignore
  pyproject.toml
  README.md
```

`data/`、备份和真实导出产物在本地持久目录，必须被 gitignore。实现时锁定实际安装的依赖版本；本规格不猜测未来版本号。

### M0：最小可运行骨架

数据库迁移、三个页面、合成演示数据、模型 disabled 模式、一条明确的本地启动命令。页面适配手机宽度；定义 capture 包协议、原始保存和导入确认语义。

### M1：先完成真实手机收集

交付“存入我的库”“语音记一笔”的可安装产物或逐步搭建说明；iCloud 收件箱、Mac importer、幂等保存及分类。验证 Mac 睡眠后再恢复的链路，并完成手机 Safari 私人访问。卡在 iPhone 手动权限/目录选择时，明确必要步骤，继续独立的后端工作；不得把真机步骤标为已经验证。

### M2：学习闭环与开源底座

资料 → 问答历史 → 用户选择动作 → 保存结果 → 继续上次；接通 Ollama 和 Karakeep adapter。未配置时保持手动模式并说明缺失；不能用 mock 假装集成完成。持久 job、引用、原文保护及公开链接读取失败的状态在本阶段完成。

### M3：分享、真实试用与可靠性

所选记录 → 可编辑分享草稿 → Markdown 导出；完成真实材料检查、备份恢复、断线/崩溃/重试验证，给出 Mac 启动与恢复步骤。完成后开始一周试用，不在试用前追加完整资讯抓取系统。

Codex 可以按以上阶段连续推进已授权实现。遇到不依赖用户的常规设计选择自行处理；只在必要信息确实缺失时提出问题，不能为了额外功能不断打断。

## 13. 验收标准

| 场景 | 通过条件 |
|---|---|
| 中英混合原始灵感 | 原文、否定词、数字和换行保留；AI 失败不丢内容、不覆盖原文 |
| iPhone 分享 | 在真实 iPhone 上至少分享一个 LinkedIn 帖子链接、一段文字和一张截图；不要求先分类；最终可在统一库找到 |
| 语音入口 | Back Tap 或主屏幕快捷入口可启动捕获；保存听写结果，识别失败有文本/录音兜底；不声称任意 app 屏幕自动可读 |
| Mac 合盖 | 手机有网时仍能保存捕获包；Mac 恢复、同步完成且 worker 在线后入库；不要求原始网页仍打开 |
| 保存/同步失败 | iCloud 满、文件动作失败或附件未到齐时不假报成功；重扫不会重复；手机全断网是否支持单独报告 |
| 手机访问 | iPhone Safari 经私有连接可打开真实工作台并继续一段对话；Mac 不在线时不承诺实时问答 |
| 重复提交/同步 | 相同幂等键只产生一条对应记录；重复 URL 的新备注仍保留 |
| 问答与引用 | 重启后历史完整；引用定位到实际保存的源版本与段落；只读摘要时明确说明 |
| 模型不可用 | 保存和手动学习工作流可继续；无隐式付费请求，无虚构答案 |
| 学习闭环 | 一个真实问题可关联小尝试、结果与剩余问题，随后能从原处继续 |
| 行动控制 | 仅收藏不进入 Today 待办；建议未经接受不成为承诺；可暂停或不设下一步 |
| 注意力 | Today 不超过三张资料卡和一个主要行动；没有强制打卡、无限 feed 或发布配额 |
| 自然分享 | 草稿只使用选中材料；不编造实验经历；关闭建议不产生任务；导出不等于发布 |
| 画像与反馈 | not_now 不改兴趣；点击不改长期目标；用户改动可追溯 |
| 进程恢复 | 中途停止 worker 后能回收任务；允许重算，不重复产生成功产物 |
| 导出和恢复 | 从备份恢复到临时数据库，记录数、原文 hash、关联关系与样本附件可核对 |
| Karakeep 集成 | 使用真实服务验证一次导入、增量更新和重复导入；未实测时报告未验证 |

自动化测试集中于上述数据可靠性、状态和权限边界，不给每个 UI 文案或可逆样式写镜像测试。模型语义质量用小型真实集人工检查，不以 mock 通过宣称模型可靠。

建议试用样本：10–20 条已有收藏，覆盖论文摘要、术语 blog、repo、机会、创业灵感和私人学习记录。至少完整走通一个真实问题，并选择性导出一份草稿。

一周后只评估：是否更容易开始、是否留下具体理解/结果、整理是否更省事、维护是否负担过重。公开发布数量不是验收条件。若没有改善，先删减和修改交互，不先增加 feed 数量。

## 14. 给 Codex 的启动指令

把以下内容粘给本地 VS Code / Codex，前提是已将本文件保存到仓库 `docs/SPEC.md`：

> 请读取 docs/SPEC.md，并按 M0–M3 实现 v0.2。先检查当前仓库，优先交付 iPhone 分享/语音捕获、iCloud 收件箱保存、Mac 恢复后的幂等导入及真实网页，再实现资料问答、一个已接受的小行动、结果记录和可选分享草稿。遵循文档的技术栈和验收标准，不扩大为多 agent 或完整信息聚合平台。手机真机验证、快捷指令权限和私人网络设置如果需要我操作，请提供准确步骤，同时继续不依赖这些步骤的工作；不把未验证的链路标成完成。模型与 Karakeep 未配置时保持真实可用的手动模式，不生成假成功。保留原文，把衍生内容分开存；不要把真实资料、数据库或密钥提交到 Git。交付网页启动方式、快捷指令或逐步配置文档、实际验证结果、未完成项和一条 LinkedIn → 手机分享 → Mac 库的真实试用路径。

## 15. 已核对的上游依据

这些链接用于选择和后续实现核对，不代表本工作台已经部署。完整替代项目对比保留在前一份调研文件中。

- Karakeep：[官方文档](https://docs.karakeep.com/)、[API/webhook 工作流](https://docs.karakeep.com/using-karakeep/advanced-workflows/)、[本地模型配置](https://docs.karakeep.com/configuration/different-ai-providers/)、[iOS app](https://apps.apple.com/us/app/karakeep-app/id6479258022)。
- Apple：[Back Tap](https://support.apple.com/en-gb/111772)、[Share Extension](https://developer.apple.com/library/archive/documentation/General/Conceptual/ExtensibilityPG/Share.html)。
- 后续按需联网研究：[Vane 仓库](https://github.com/ItzCrazyKns/Vane)、[Search API](https://github.com/ItzCrazyKns/Vane/blob/master/docs/API/SEARCH.md)。
- 个人目标设计参考：[LifeOS TELOS](https://docs.ourlifeos.ai/Setup__Telos)。不要求部署 LifeOS，也不依赖它未公开的 Feed 实现。
- LinkedIn：[获取帖子链接 / iOS Share via](https://www.linkedin.com/help/linkedin/answer/a1340792/)。
- Apple：[其他 app 启动快捷指令](https://support.apple.com/en-gb/guide/shortcuts/apd163eb9f95/9.0/ios/26)、[Save File 等动作](https://support.apple.com/en-nz/guide/shortcuts/apdaf74d75a5/ios)、[听写](https://support.apple.com/en-gb/guide/iphone/iph2c0651d2/ios)、[iCloud 免费额度与空间不足的后果](https://support.apple.com/en-ca/108922)、[Mac 上的同步状态](https://support.apple.com/en-euro/guide/mac-help/mchlc994344b/27/mac/27)。官方能力支持上述设计，但整个自建捕获链路仍须在用户设备验收。
- 私人网页访问：[Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)。
