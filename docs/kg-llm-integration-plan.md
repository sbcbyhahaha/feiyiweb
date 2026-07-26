# 华夏非遗 · 知识图谱 × LLM 深度融合 — 代码审查与实施规划

> 审查对象：`feiyiweb_django`（Django 5.x）中的知识图谱与菲菲助手（chat 模块）  
> 目标：用知识图谱结构化知识约束大模型输出、降低幻觉，并在 Web 端提供基于语义的相似实体搜索  
> 审查日期：2026-07-26

---

## 进度追踪（截至 2026-07-26）

| 阶段                       | 内容                                                                                                       | 状态          |
| ------------------------ | -------------------------------------------------------------------------------------------------------- | ----------- |
| 版本控制                     | 基于 develop 建 `push01` 分支；补强 `.gitignore`（`.workbuddy/`、`static/uploads/`）                                | ✅ 完成        |
| Phase 0 数据资产化            | 新建 `knowledge` 应用+模型；ETL 灌入 **11 类别 / 1842 地区 / 2632 保护单位 / 3027 项目 / 3588 关系边**                         | ✅ 完成        |
| Phase 1 检索 API           | `search` / `link` / `related` / `subgraph` 四端点已验证返回 200                                                  | ✅ 完成        |
| 云端 embedding（火山方舟）   | **已弃用**：Doubao 文本嵌入模型全部 `Retiring`；视觉嵌入模型需控制台建推理接入点且绑定模型不提供 `/api/v3/embeddings` 服务。连踩 3 坑后放弃云端路线。 | ❌ 弃用        |
| 本地 embedding（ModelScope bge-zh） | `EmbeddingService` 新增 `local` provider：BGE(bge-large-zh-v1.5) 从 ModelScope 镜像下载到本地、零密钥离线、中文检索最优；`embed(is_query)` 查询加 BGE 指令前缀；`embed_many` 批量编码；`.env` 设 `EMBEDDING_PROVIDER=local`。已批量向量化 **3027 实体**入库并通过语义检索验证。 | ✅ 完成        |
| Phase 2 GraphRAG 改造菲菲    | ✅ 完成（commit `a26db17`）：`chat/views.py` 新增 `retrieve_kg_context` 在回答前从图谱检索 top-3 实体，注入系统提示并强制「依据资料/诚实未知/末尾📚引用」；前端 `chat.js`+`chat.css` 新增知识图谱引用芯片。实测：皮影戏/昆曲 诚实未知带引用、自然语言「用竹子编的工艺品」语义跨词命中竹编并点名真实项目。顺带修复潜伏 bug——DeepSeek 旧模型名 `deepseek-chat` 已废弃(现仅支持 v4-pro/flash)，改 `DEEPSEEK_MODEL` 可配置(默认 `deepseek-v4-flash`)，菲菲恢复应答。 | ✅ 完成        |
| Phase 3 Web 语义搜索 + 对话式图谱 | ✅ 完成（commit `046c08b`）：新增 `/api/kg/item` 详情端点（地区/批次/保护单位/简介+related+subgraph）；图谱页新增语义搜索栏（结果卡片含类别徽标·地区·语义匹配度·可展开相近项目·问菲菲联动）；滑出式详情抽屉 `kgDrawer`；D3 item 节点点击 → 打开抽屉并高亮该项目及子图邻居；菲菲引用芯片 `kg-chip` 可点击跳转详情（图谱页内联打开，其他页 `?focus=` 深链）；支持 `?focus=<id>` URL 直达。 | ✅ 完成        |
| Phase 4 增强（向量优化 + 简介 enrichment + name_en 重译） | 🔄 进行中：① 向量检索 numpy 矩阵化 + 进程内缓存，消除 N+1 查询，检索延迟大幅下降；② 新增 `enrich_heritage` 命令，用 DeepSeek 批量生成 `description`(中文简介) 与标准 `name_en`，支持并发/断点续传/容错，已验证 30 条质量优良；③ 详情抽屉与搜索卡片展示简介并标注「🤖 由 AI 整理，仅供参考」，菲菲 KG 上下文已注入简介，能讲出"怎么表演/代表作"等事实；④ 图谱节点点击/引用芯片跳转联动保持不变。全量 3027 条 enrichment 后台运行中。 | 🔄 进行中      |

> 当前分支：`push01`（commit `046c08b`）。

### 已知待补强（Phase 4 已解决 / 收尾中）
- ~~**KG 缺简介文本**~~：Phase 4 已新增 `enrich_heritage` 命令，用 DeepSeek 基于公开常识批量生成 `description` 中文简介（已在详情抽屉/搜索卡片展示并标注"AI 整理"），菲菲 KG 上下文已注入简介，能回答"怎么表演/代表作"类问题。全量 3027 条 enrichment 后台运行中。
- ~~**`name_en` 机翻垃圾**~~：随 enrichment 一并重译为标准英文译名（如 `Miao Ancient Songs`、`Legend of White Snake`）。
- ~~**向量全量加载**~~：Phase 4 已将 `search_entities` 改为 numpy 矩阵化 + 进程内缓存，消除 N+1 查询，检索性能大幅提升。

---

## 0. 代码审查发现（现状盘点）

### 0.1 知识图谱现状

- **数据形态**：`static/data/intangible_heritage_data.json`（~1.8MB）结构为 `分类 → 项目 → records` 的**层级树**，**不是真正的"图"**（没有实体之间的关系边）。
- **渲染**：`templates/knowledge-graph.html` 用 D3 渲染该树，**无关系边、无实体检索、无语义搜索**。
- **历史痕迹**：早期版本存在 `json_to_csv_for_neo4j.py`，说明曾有导入 Neo4j 的意图，但**从未落地**。
- **隐含关系未显式化**：同分类、同申报地区、同保护单位、同批次等"边"其实散落在 `records` 字段中，但没有建模成 graph edges —— 这是"图谱"目前只是数据外壳的根本原因。

### 0.2 菲菲助手现状（`chat/views.py`）

- 纯 `system prompt`（"10 岁小女孩"人设）+ DeepSeek 调用，**零检索、零溯源**，是幻觉的直接来源。
- `keywordsMap` 仅 13 个硬编码关键词，且**只用于选择配图**，不参与检索或约束。
- 无对话记忆（每次请求独立），无引用/出处，无法溯源。
- 敏感词过滤是朴素字符串替换，脆弱且易被绕过。
- DB 中 `api_heritageitem` / `commerce_heritageitem` 均为 **0 行** —— 真实非遗知识只活在静态 JSON，**未进库**。

### 0.3 数据资产问题（关键地基缺失）

- 知识底座未"资产化"：语义搜索 / 图谱检索都要求数据可被程序化查询，当前只有前端静态 JSON。
- 英文字段存在机翻垃圾（如 `"Guizhou Province台江 County"`），会污染双语 embedding 检索质量。
- 重复 schema：`api_*` 与 `commerce_*` 两套相同表，徒增维护成本（见 `docs/project-structure-analysis.md`）。

---

## 1. 对您想法的意见（技术判断）

**总体：方向完全正确，精准命中当前菲菲"纯参数化回答、零溯源、易幻觉"的核心短板。** 但落地时有几点必须想清楚，避免踩坑：

### 1.1 "图谱约束输出"的本质是 RAG + 校验，不是开关

图谱无法直接"限制" LLM 生成，而是通过两条路径发挥作用：

- **生成前检索（Retrieval / GraphRAG）**：回答前先从图谱召回相关实体/子图，作为 context 注入 prompt（最常用、最有效的软约束）。
- **生成后校验（Verification）**：LLM 输出后，用图谱校验其声称的实体/关系是否真实存在；编造的实体打标 `[未经图谱确认]` 或拦截（硬护栏）。

> 建议两者结合，先落地检索，再补校验。

### 1.2 当前"图谱"是树，要先升级成"图"

不显式化关系边，"多跳推理""相似实体发现"都无从谈起。Phase 0 必须把隐含关系物化为 edges。

### 1.3 不要过度工程

非遗实体量级（几千项）用 Neo4j 集群是杀鸡用牛刀。先用 **SQLite + NetworkX（内存图）/ 邻接表** 即可，零额外基础设施，跑在 Django 进程内。

### 1.4 数据必须先"资产化"

`heritageitem` 表为空、知识在 JSON 里 —— 不做 ETL，语义搜索无从谈起。Phase 0 的 ETL 是整个方案的绝对地基。

---

## 2. 创新点建议（超越原想法）

1. **可溯源的菲菲 + 置信度标签**：每条事实标注出自图谱哪个节点/字段，答案末尾给"图谱支撑度"。幻觉从"看不见"变"可见可控"。
2. **多维度语义相似实体搜索**（原需求升级版）：
   - 语义相似（embedding，如"皮影" ↔ "木偶戏"都是影偶表演）
   - 地域相似 / 类别相似 / 批次相似
   - 跨模态：以图搜非遗（CLIP）
   - 前端做成"图谱探索器"：点节点 → 展示"你可能也喜欢"（多跳邻居 + 语义）。
3. **对话式图谱导航（Conversational Graph Traversal）**：自然语言"带我看看江南水乡戏曲" → 菲菲在图谱上做子图检索并高亮 → 对话与可视化联动。这是把现有 `knowledge-graph.html` 与 chat 真正融合的杀手锏。
4. **菲菲的"诚实不知道"能力**：实体无法链接或检索不到支撑事实时，明确说"图谱里没记录"，而非编造 —— 本身就是降幻觉的体验创新。
5. **幻觉反馈闭环**：用户 👍/👎 → 错误答案回流 → 定期发现图谱缺口并补全。
6. **多语言 KG 对齐**：已具备 `name_en`，做中英双语语义检索与跨语言实体对齐，契合"走向世界"定位。

---

## 3. 技术选型建议（轻量、离线优先）

| 能力   | 推荐方案                                                                                      | 理由                                       |
| ---- | ----------------------------------------------------------------------------------------- | ---------------------------------------- |
| 图谱存储 | SQLite 邻接表 + NetworkX（进程内）                                                                | 零运维、量级匹配，暂不引 Neo4j                       |
| 语义向量 | 本地 `sentence-transformers`（`bge-small-zh-v1.5` / `paraphrase-multilingual-MiniLM`）+ FAISS | 零 API 成本、可离线、中文垂直域友好                     |
| LLM  | 保留 DeepSeek，改造为"检索增强"调用                                                                   | 最小改动、可控                                  |
| 架构   | `chat/` 重构成 services：`retrieval` / `entity_linking` / `llm` / `grounding`                 | 按 `project-structure-analysis.md` 的服务层建议 |

> 备选：embedding 用腾讯/OpenAI API（需成本与网络）；图谱在关系复杂后再考虑 Neo4j。

---

## 4. 实施 Plan（分阶段）

### Phase 0 — 数据资产化（地基）

- [ ] management command：解析 JSON → `HeritageItem` / `Category` / `Region` / `ProtectionUnit` / `Batch` 入库
- [ ] 关系表物化：同分类 / 同地区 / 同源流 / 同批次 edges
- [ ] 数据清洗：修复机翻英文垃圾字段
- [ ] 生成 embedding 入库（向量表）
- [ ] **产出**：可查询、可检索的结构化知识底座

### Phase 1 — 图谱底座 + 语义检索 API

- [ ] 图模型 + 关系边（显式化）
- [ ] `GET /api/kg/search?q=`：query → embedding → top-K 相似实体（多维度）
- [ ] `GET /api/kg/link?q=`：实体链接 / 消歧 API
- [ ] `GET /api/kg/subgraph?entity=`：子图召回（供 Phase 3 联动）

### Phase 2 — GraphRAG 改造菲菲

- [ ] chat service 重构：检索（语义召回 + 子图）→ 拼 context → DeepSeek → 带引用输出
- [ ] 事实校验 + 置信度标签 + "不知道"能力
- [ ] 对话记忆（session 级，可选）

### Phase 3 — Web 端：语义搜索 + 对话式图谱联动

- [ ] 新组件：语义搜索框 + 结果卡片 + "相似实体"推荐
- [ ] `knowledge-graph.html` 升级：点节点 → 高亮邻居 → 可发起对话
- [ ] 菲菲回答内联引用图谱节点（可点击跳转）

### Phase 4 — 创新增强 + 收尾（可选）

- [ ] CLIP 跨模态检索（以图搜非遗）
- [ ] 幻觉反馈闭环、多语言对齐
- [ ] 安全/性能收尾：修 CORS / CSRF / SECRET_KEY（按结构分析）

---

## 5. 最小验证切片（MVP，建议先做）

不一定要按 Phase 顺序全做。最快验证价值的方式：

1. Phase 0 ETL 入库 + embedding
2. 一个 `/api/kg/search` 语义搜索接口
3. 改 chat：先检索 top-3 实体塞进 prompt，对比"有/无检索"的回答质量

**这一步约 1 周可出 demo，直接证明降幻觉效果。**

---

## 6. 风险与注意

- **数据质量**：机翻英文/字段缺失会直接影响检索质量 → Phase 0 必须清洗
- **embedding 选型**：中文非遗垂直域，优先中文/多语模型，避免纯英文模型
- **过度依赖图谱**：图谱覆盖不到的常识问题（"什么是非遗"）仍需 LLM 兜底，检索不到时优雅降级
- **安全**：上线前按结构分析修 CORS / CSRF / SECRET_KEY，避免新增接口引入新漏洞
