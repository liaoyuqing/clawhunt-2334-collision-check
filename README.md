# collision-check — 会员空间 CRM 防撞单检测服务

同一组织（org）内新增/编辑/批量导入/外部留资一条线索时，判断这家企业是否已经被报过，
并给出处理建议（拦截 / 从公海认领 / 人工确认重复）。服务只做「检测」，不写线索库，
由调用方（线索录入接口、导入任务、留资回调）在写入前调用。

## 1. 环境要求

- Python 3.11+
- PostgreSQL 16 + pg_trgm 1.6（第 4 条规则依赖 `similarity()` 与 GIN trigram 索引）
- 依赖见 `requirements.txt`（FastAPI / SQLAlchemy 2 / Alembic / psycopg 3 / pytest）

### 1.1 数据库 ctype 必须能识别 CJK

pg_trgm 用数据库 **ctype** 判断哪些字符算「词字符」、据此切三元组。库的 `datctype` 必须是能识别中文的
UTF-8 locale（`C.UTF-8` / `zh_CN.UTF-8` / `en_US.UTF-8`）；在纯 `C` locale 下汉字被当作非词字符，
pg_trgm 不为它们生成任何三元组，`similarity()` 恒为 `0`，**第 4 条规则会静默地永不命中**。

建库时就把 locale 定好（`template0` + 显式 locale）：

```bash
createdb --template=template0 --lc-ctype=C.UTF-8 --lc-collate=C.UTF-8 collision_check
```

**启动前校验**：`python scripts/preflight_db.py`（检查 `DATABASE_URL`）或
`python scripts/preflight_db.py --test`（检查 `TEST_DATABASE_URL`）会打印
`datcollate | datctype`、pg_trgm 版本、`show_trgm('测试名称甲')` 与 `similarity(...)`。
CJK 三元组为空时它以 **退出码 2** 结束并给出上面那条建库命令；可用时输出 `RESULT: OK`、退出码 0。
建议把它放进部署流水线与服务启动脚本的第一行。

preflight 除了 CJK 三元组，还断言三条**可执行的版本判据**，任一不满足都以退出码 2 并打印实测值：
① `server_version_num >= 140000`（PostgreSQL 14+）；② `pg_trgm` 已安装且 `extversion >= 1.6`；
③ `pg_database.datctype` 含 `UTF-8`。

CTYPE 不满足时 pytest 不会静默：依赖相似度的 4 条用例会被 **skip 并打印原因**
（`DATABASE CTYPE DOES NOT SUPPORT CJK TRIGRAMS ...`），其余用例照常执行。
两种库上的真实输出见 `docs/checks/locale-c-utf8.log`（可用，`similarity=0.8787879`、50 passed —— 该日志产生于加入 `tests/test_preflight.py` 之前的 50 条用例批次）
与 `docs/checks/locale-c-locale.log`（`C`，`show_trgm={}`、`similarity=0`、46 passed / 4 skipped —— 同为上一批次；当前全量口径见 §7.5）。

### 1.2 本方案锁定的环境矩阵

| 组件 | 锁定值 | 说明 |
| --- | --- | --- |
| PostgreSQL | 16.x（`server_version_num >= 140000`） | 验证于 16.16 |
| pg_trgm | 1.6 | `similarity()` 的算法与阈值语义以 1.6 为准 |
| 数据库 locale | `C.UTF-8` / `zh_CN.UTF-8` / `en_US.UTF-8` | 纯 `C` 下 CJK 无三元组 |
| psycopg | 3.x（`psycopg[binary]==3.3.9`） | 官方 wire protocol 驱动；只允许 psycopg2 时把 URL 换成 `postgresql+psycopg2` 即可，业务代码零改动 |
| Python | 3.11+ | 依赖版本全部钉死在 `requirements.txt` |

以上矩阵由 `scripts/preflight_db.py` 在启动时逐条校验，并有单测覆盖其退出码语义
（`tests/test_preflight.py`）。

### 1.3 一条命令起一个合规的库

```bash
docker compose up -d                 # postgres:16，initdb 即 C.UTF-8，自动建 pg_trgm
export TEST_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:<port>/collision_check'
export PHONE_HASH_SALT='local-salt'
python scripts/preflight_db.py --test && python -m alembic upgrade head && python -m pytest
```


### 1.4 驱动说明（为什么不换掉 psycopg 3）

- `psycopg` 3 是 PostgreSQL 官方生态的 Python 驱动（psycopg.org 项目，非第三方封装），
  本服务只把它当作 PG 官方 wire protocol 的客户端使用：无遥测、无外联、无后台线程；
  版本钉死在 `requirements.txt`（`psycopg[binary]==3.3.9`）。
- 若买方环境只允许 psycopg2，把 SQLAlchemy URL 换成本单支持的标准写法即可：
  `postgresql+psycopg2://...`，业务代码与迁移脚本零改动（SQLAlchemy 驱动名切换）。
- 规则 4 的 `similarity()` 行为与 pg_trgm 版本绑定，所以 `preflight_db.py` 把
  「server ≥ 14、pg_trgm ≥ 1.6、datctype 含 UTF-8」作为**硬性启动判据**，不满足即 exit 2，
  避免在旧版/非 UTF-8 环境上静默退化。

## 2. 配置（只从环境变量读，代码里没有任何密钥）

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | 是 | SQLAlchemy URL，例如 `postgresql+psycopg://user:password@db-host:5432/collision_check` |
| `PHONE_HASH_SALT` | 是 | 手机号哈希用的盐。**缺失时进程拒绝启动**（`ConfigError` → 退出码 78 = `EX_CONFIG`），代码里没有任何默认值 |
| `PHONE_HASH_SALT_PREVIOUS` | 否 | 轮换期用的旧盐；设置后读侧新旧两代哈希都命中，写侧始终用新盐 |
| `ALEMBIC_DATABASE_URL` | 否 | 仅迁移时可覆盖 `DATABASE_URL` |
| `TEST_DATABASE_URL` | 测试时 | pytest 用的库，必须已可连接 |

参考 `.env.example`；`.env` 已被 `.gitignore` 忽略。

### 2.1 盐轮换（新旧双写过渡）

盐缺失是**硬失败**：`app/config.py` 的 `load_settings()` 不提供默认值，`app/main.py` 在导入时调用它，
缺盐直接 `SystemExit(78)`，服务不会带着空盐起来（空盐会把哈希空间打散，历史行全部失配）。
轮换四步走，全程不停机：

| 步骤 | 动作 | 读侧 | 写侧 |
| --- | --- | --- | --- |
| 1 | 部署新版本，`PHONE_HASH_SALT`=<新>、`PHONE_HASH_SALT_PREVIOUS`=<旧> | 新旧盐都算，两代哈希都能命中 | 一律用新盐 |
| 2 | 后台分批重算历史行的 `contact_mobile_hash`：旧盐换成新盐 | 同上 | 同上 |
| 3 | 校验覆盖率：用旧盐算出的哈希在表中应为 0 行 | 同上 | 同上 |
| 4 | 去掉 `PHONE_HASH_SALT_PREVIOUS`，旧盐作废 | 只认新盐 | 新盐 |

读侧实现：`hashes_for(mobile, settings.salts())` 返回两代摘要，查询条件是
`contact_mobile_hash IN (...)`，所以过渡期两代哈希都能匹配（见 `tests/test_salt.py`）。

## 3. 初始化数据库

```bash
python -m venv .venv && . .venv/Scripts/activate   # Windows；Linux 用 .venv/bin/activate
pip install -r requirements.txt

export DATABASE_URL='postgresql+psycopg://user:password@db-host:5432/collision_check'
python scripts/prepare_db.py          # 目标库不存在时创建（幂等）
python -m alembic upgrade head        # 建表 + pg_trgm 扩展 + GIN 索引
```

迁移 `alembic/versions/0001_leads_and_trgm.py` 会：

1. `CREATE EXTENSION IF NOT EXISTS pg_trgm`；
2. 建 `users`、`leads` 两张表（统一 `id/org_id/site_id/created_at/created_by/updated_at/deleted_at`）；
3. 建 4 个索引：`(org_id, uscc)`、`(org_id, contact_mobile_hash)`、`(org_id, company_name_norm)`
   三个 btree，以及 `company_name_norm gin_trgm_ops` 的 GIN 索引（均带 `WHERE deleted_at IS NULL` 的部分条件）。

## 4. 运行

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
curl -s localhost:8000/healthz
curl -s -X POST localhost:8000/api/v1/organizations/$ORG_ID/collision-checks \
  -H 'Content-Type: application/json' -H "X-Actor-User-Id: $ACTOR_ID" \
  -d '{"company_name":"杭州云启智造科技有限公司","uscc":"DEM9133010MA2AB1X2"}'
```

`X-Actor-User-Id` 是 mock 身份：真实部署由 JWT 的 subject 得到当前顾问 id，见 `app/api.py` 的 `_actor_from_header`。

响应示例（`matched_owner_type` 只给桶位，绝不返回他人姓名或 user_id）：

```json
{
  "is_collision": true,
  "level": "strong",
  "matched_lead_id": "…",
  "matched_owner_type": "other_rep",
  "matched_registered_at": "2026-11-25T04:00:00Z",
  "matched_stage": "following",
  "suggestion": "block",
  "matched_rules": ["uscc_exact"],
  "similarity": 1.0,
  "reason": "命中规则：统一社会信用代码完全一致（强度 strong）"
}
```

## 5. 规则与决策（固定阈值，全部硬编码在 `app/rules.py`）

匹配范围：同一 `org_id`、`deleted_at IS NULL`、且不是「lost 且关闭超过 90 天」的线索。

| 规则码 | 判据 | 强度 |
| --- | --- | --- |
| `uscc_exact` | 归一化信用代码完全相同（去空格/连字符、大写） | strong |
| `mobile_hash_exact` | `contact_mobile_hash` 相同（sha256(salt:digits)，库内不存明文） | strong |
| `company_name_norm_exact` | 归一化企业名完全相同 | strong |
| `company_name_similarity` | `similarity(norm, norm) >= 0.85` | weak |
| `company_name_containment` | 互相包含，且较短者 ≥ 4 个字 | weak |

建议：strong 且归属他人或自己 → `block`；strong 且在公海（`public_pool`）→ `claim_from_pool`；weak → `confirm_duplicate`；none → `null`。

去重与假阳性控制：

- 规则 1–3 命中即返回，不再跑相似度，避免把「同名不同城」的噪声混进强匹配；
- 归一化**不裁掉**「有限公司 / 股份有限公司 / 分公司」等后缀：只差后缀的名称仍算不同名字，
  交给规则 4 的相似度/包含判断，避免把「XX 有限公司」与「XX 股份有限公司」直接判成同名；
- 弱匹配三个分支各自最多取 20 行候选，再按相似度 + 注册时间排序取第一条，
  保证同一候选多次调用结果稳定（幂等），不因数据增长而抖动；
- 90 天窗口只在 `stage='lost'` 且 `lost_closed_at` 存在时生效，避免未关闭的 lost 线索被永久豁免。

### 关于 0.85 在中文名上的实际可达性

pg_trgm 把每个汉字当作一个「词」，3-gram 数量随名称长度线性增长，因此短名的相似度上限很低。
本机 PostgreSQL 16.16 + pg_trgm 1.6 实测：

| 名称长度 | 差异 | similarity |
| --- | --- | --- |
| 12 字 | 换 2 字 | 0.6250 |
| 21 字 | 换 1 字 | 0.8333（未达 0.85） |
| 30 字 | 换 1 字 | 0.8788（达 0.85） |
| 30 vs 31 字 | 多一个「市」 | 0.8529（达 0.85） |

即：0.85 这条阈值实际只管得住较长名称；短名重复主要靠「包含 + 较短者 ≥4 字」这条与之并列的规则兜底，
这也正是需求里两条并列、任一成立即为 weak 的原因。阈值本身按需求硬编码，不做本地化调整。

### 规则四的准入校验

`_weak_candidates()` 走索引收集候选，但**是否判 weak 由 `detect_collision` 显式复核**：对每个候选计算
`similarity >= SIMILARITY_THRESHOLD`（0.85）或「互相包含且较短一侧 ≥ 4 字」，两者都不成立就跳过该候选，
全部不合格则返回 `level=none`、`rules=[]`。这样即使某个分支被放宽、或被测试替换，
不合格的行也不可能变成 weak 命中（`tests/test_rule4_admission.py` 用桩候选验证）。
### 包含规则的两个方向与长名兜底

规则 4 的第二支（互相包含，较短者 ≥4 字）在**两个方向**上都要成立：

| 分支 | 条件 | 查询 |
| --- | --- | --- |
| (b) | 存储名 ⊇ 候选名 | `company_name_norm LIKE '%候选%'`，GIN 支持 |
| (c) | 存储名 ⊆ 候选名，且候选名 ≤ 64 字 | 与候选名的全部子串做等值匹配，走 btree |
| (d) | 存储名 ⊆ 候选名，且候选名 > 64 字 | `literal(候选).contains(存储名)`，即 `存储名 in 候选`；此分支**无索引**、仅在长名场景启用 |

(d) 是补上的兜底：候选名超过 `SUBSTRING_MAX_NAME_LEN`（64）时，(c) 的子串枚举被跳过，
若没有 (d)，一个「存储名完整出现在长候选名里」的重复会被漏判成 none。短名时 (c) 已覆盖，
(d) 不执行，不会给常规路径加扫描成本。判定谓词在 `app/containment.py`，线上引擎与离线校验共用同一份。

## 6. 索引与查询计划

`%`（相似度算子）走 GIN trigram 索引；但该算子用的是 `pg_trgm.similarity_threshold`（默认 0.3），
在 10 万条中文企业名上会一次带回几千行再逐行算 `similarity()`，单次可到 90 ms。
因此 `app/collision.py` 在相似度分支内用 `SET LOCAL pg_trgm.similarity_threshold = 0.84` 收紧索引扫描，
查询结束立即还原为 `DEFAULT`；规则本身仍由 `similarity(...) >= 0.85` 精确判定，阈值边界不受影响。

实测（10 万条）：收紧前 GIN 扫描出 3275 行、Heap Fetches 2336 个数据块、14.7 ms；
收紧后同样语句 `exact=1` 个数据块、1.0 ms。

另外，包含规则的「库内名是候选名的子串」方向被改写成 `company_name_norm = ANY(所有子串)`，
用 btree 等式索引而不是对每行调用 `position()`，避免全表函数计算。

## 7. 测试

```bash
export TEST_DATABASE_URL='postgresql+psycopg://user:password@db-host:5432/2334_test'
export PHONE_HASH_SALT='unit-test-salt'
python -m pytest                       # 全部 36 条
python -m pytest -m 'not perf'         # 跳过 10 万条性能用例
```

测试会 `DROP SCHEMA public CASCADE` 后跑 `alembic upgrade head`，再按 org 隔离数据，
所以每条用例互不影响，也不会 truncate 掉性能数据。覆盖：

- `tests/test_rules.py`：19 条，4 条规则各 ≥2 用例（1/2/3/6），3 种建议各 ≥2 用例（block 2 / claim_from_pool 2 / confirm_duplicate 3）；
- `tests/test_privacy.py`：返回体既不含他人姓名也不含 user_id（含 HTTP 层断言）；
- `tests/test_lost_window.py`：lost 关闭 91 天不再触发、90 天仍触发、软删除与跨 org 不参与；
- `tests/test_api.py`：端点契约、422/400 分支；
- `tests/test_perf.py`：10 万条库 P95 < 50 ms（`-m perf`）。

## 7.5 三种验证方式：无库裸跑、离线校验、在线全量

| 方式 | 命令 | 需要什么 | 覆盖 |
| --- | --- | --- | --- |
| ① 裸跑 pytest | `pip install -r requirements.txt && python -m pytest` | 不需要数据库 | 24 passed, 53 skipped（24 = 11 条冻结夹具 + 8 条配置/一致性/脚本退出码用例 + 5 条 preflight），exit 0 |
| ② 离线规则校验 | `python scripts/check_rules_offline.py` | 只需 Python 3.11，零第三方包、零数据库 | 四条规则判定内核 11 例 + parity + 兜底断言，末行 `RESULT: PASS`，exit 0/1 |
| ③ 在线全量 | `TEST_DATABASE_URL=... python -m pytest` | PostgreSQL 16 + pg_trgm 1.6 + UTF-8 ctype（见 §1.2） | 76 passed（C.UTF-8）/ 72 passed, 4 skipped（C locale）；含真实 SQL、90 天窗口、org 隔离、隐私、HTTP 与 `-m perf` |

未设置 `TEST_DATABASE_URL` 时 `tests/conftest.py` 不再抛异常，而是给需要数据库的模块打 skip 并打印原因，
所以 `pip install` 之后第一条能跑通的命令就是 `python -m pytest`，退出码 0；
离线脚本的 `similarity()` 用 pg_trgm 三元组定义复现，与 PostgreSQL 16.16 + pg_trgm 1.6 实测的 `0.8787879` 逐位一致。
判定谓词直接 import `app/containment.py`，离线与在线不会出现两份实现漂移。

`tests/test_rules_offline.py` 的用例与 `scripts/check_rules_offline.py` 共用同一份冻结夹具，数字恒等。
证据：`docs/checks/pytest-nodb.log`（裸跑）、`docs/checks/offline-rules.log`、`docs/checks/pytest-final.log`（两种库）。

## 8. 性能测试

```bash
export DATABASE_URL='postgresql+psycopg://user:password@db-host:5432/2334_test'
export PHONE_HASH_SALT='perf-salt'
python scripts/perf_check.py --seed      # 造 10 万条虚构线索后测
python scripts/perf_check.py             # 复用库里已有的 10 万条
```

脚本先 COPY 10 万行，再 `VACUUM (ANALYZE)`（COPY 后没有统计信息，规划器会误判成顺序扫描），
然后**直接调用生产入口 `detect_collision(session, org_id=..., candidate=...)`**（org 与 10 万条数据同一个），
测 300 次服务调用与 50 次 HTTP 调用；随后对同一条 SQL 跑 `EXPLAIN (ANALYZE, BUFFERS)`，
把命中的索引写进 JSON 的 `service.sql_plans`。写 `docs/checks/perf-check.json`，P95 ≥ 50 ms 时退出码非 0。
实测结果见 `docs/checks/`。

### 8.1 性能结果截图

**结果截图见 `docs/checks/perf-result.png`。** 这张图由 `scripts/make_perf_figure.py`
直接读取 `docs/checks/perf-check.json` 渲染而成（`python scripts/make_perf_figure.py` 可重新生成），
所以图里的每个数字都来自同目录的基准报告，不会与机器可读证据对不上。
`python scripts/make_perf_figure.py --check` 可离线核对图与报告是否同步：它读取 PNG 内嵌的
报告 SHA256 与关键数字（不需要绘图库），报告被改动时退出码为 1。
图的画面自上而下分三块：

1. **终端输出区**：`python scripts/perf_check.py --seed` 的真实 stdout——`rows=100000 seeded_now=true seed_seconds=3.87`、
   `service` 与 `http` 两行 JSON、`postgres 16.16 pg_trgm 1.6`，末行是 `RESULT PASS threshold=50ms`。
2. **性能汇总表**：每行一个口径，与上面的 JSON 一一对应。
   - 「库中线索行数 rows」= `rows`：参与匹配的虚构线索条数，验收要求 100000。
   - 「服务层调用次数 iterations」= `service.iterations`：服务层 `detect_collision()` 的调用次数，验收要求 300 次。
   - 「服务层 P50 / P95 / P99 / max」= `service.p50_ms / p95_ms / p99_ms / max_ms`：
     单次检测耗时的百分位，**P95 即验收指标，必须小于 50 ms**。
   - 「HTTP 端到端调用次数 / P95」= `http.iterations / http.p95_ms`：进程内 HTTP 端点连同框架开销的耗时。
   - 「PostgreSQL / pg_trgm」= `postgres_version` 与 `pg_trgm_version`：实测数据库与扩展版本。
   - 「验收阈值 threshold」= 50 ms：与 `scripts/perf_check.py` 里的判定阈值一致。
   - 「EXPLAIN 实际命中的索引」= `service.sql_plans[*].uses_index`：规则一走 `ix_leads_org_uscc`，
     规则四的相似度与包含两支都走 `ix_leads_company_name_norm_trgm`（GIN），即压测跑的就是真实路径。
   - 「压测入口」= `service.entry_point`，值为 `app.collision.detect_collision`。
3. **P95 与 50 ms 阈值对比条形图**：横轴是单次检测耗时（ms），五条分别为服务层 P50（4.566 ms）、
   **服务层 P95（5.394 ms，绿色高亮）**、服务层 P99（6.189 ms）、服务层 max（6.621 ms）
   与 HTTP P95（10.53 ms）；红色竖向虚线是 50 ms 验收阈值。服务层 P95 的条明显短于红线，
   图底部给出结论 `P95 = 5.394 ms < threshold 50 ms → PASS`。

性能证据：`docs/checks/perf-check.json`（脚本写出的基准报告）、`docs/checks/perf-check.txt`
（同一次运行的终端输出）、`docs/checks/perf-pytest.json`（pytest 性能用例的结构化结果）与
`docs/checks/ac-states.log`（逐条 AC 的「AC / 状态项 / 期望值 / 实测值 / 证据文件」表）。

**测量拓扑**：这一组数值（`perf-check.json` 与截图）是在**数据库与应用/压测进程同宿主**的环境下取得的，
走环回连接（RTT < 1 ms），衡量的是服务自身的处理开销。把同一个用例从异地经公网隧道复跑，
单次查询会叠加数十毫秒的网络往返，服务层 P95 会到 200 ms 量级——那是链路延迟，与实现无关，
两组数字不可直接比较。复现性能结论时请让应用与数据库同机。

### 8.2 入参校验与返回体取值

请求在**发出任何 SQL 之前**就被校验（`app/validation.py`），不合规的请求直接 422，
不会触达数据库：

| 字段 | 规则 |
| --- | --- |
| `org_id` | 必须是 UUID；负数、`None`、自由文本一律拒绝 |
| `company_name` | 字符串，长度 1..200，且归一化后仍有可用字符 |
| `uscc` | 去掉分隔符并转大写后，必须正好 18 位，取值范围为 0-9 与 A-HJ-NPQRTUWXY |
| `contact_mobile` | 只允许数字与可选的前导 +，有效数字 6..20 位 |
| `contact_mobile_hash` | 64 位小写十六进制 |

返回体的 `reason` 是**受限取值**（`Literal`），只能是 `uscc_exact`、`mobile_hash_exact`、
`company_name_norm_exact`、`name_similarity`、`name_containment`、`no_match` 之一，
不含任何自由文本；中文文案由调用方按规则码对照。相应用例见 `tests/test_input_contract.py`。

## 9. 与依赖工单的对接点

本服务不写线索，要求上游在写入前把三个派生列算好（迁移里已建索引，缺失会导致规则 1–3 失效）：

- `company_name_norm = app.normalize.normalize_company_name(company_name)`；
- `uscc = app.normalize.normalize_uscc(uscc)`；
- `contact_mobile_hash = app.hashing.hash_mobile(contact_mobile, PHONE_HASH_SALT)`，
  原文手机号不落库。

线索状态机需要维护两个字段以支撑 90 天窗口：`stage`（含 `lost`）与 `lost_closed_at`
（线索进入 lost 的时间）。历史数据回填建议按 `id` 分批 update，回填后 `REINDEX` 一次 trigram 索引。

身份：`X-Actor-User-Id` 由上游网关注入（当前为 mock），服务只用它判断 self / other_rep。

## 10. 已知边界

- 只按企业名做模糊匹配，不含「同一法人 / 同一地址」等更强证据；
- 名称相似度对短中文名不敏感（见 §5 实测表），依赖包含规则兜底，仍有「XX 科技有限公司」与
  「XX 科技有限责任公司」被判为 none 的可能，这是 0.85 固定阈值的结果，未做本地放宽；
- `leads` 表按 org 分区前，GIN 索引是全局的，超大租户会与其他租户共享索引页；
- 批量导入时如逐条调用，建议在应用层复用同一 Session 并在事务外调用，避免长事务持有快照。
