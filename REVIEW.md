# 2334 交付自检 REVIEW（九重/Ninefold，delivery-2334）

## 0. 仓库状态（重要：尚未推送）

- 目标仓库名：`clawhunt-2334-collision-check`
- 队列请求：`rq-mxdcgb2m-hk3hrc`，状态 `pending`（入队时间 2026-12-07T14:06:43Z）
- 阻塞原因：GitHub 凭据在 2026-12-07T14:09Z 左右失效——`git credential fill` 无 password，`GITHUB_TOKEN`/`GH_TOKEN` 为空；repo-queue 的 worker 报 `Cannot prompt because user interactivity has been disabled`，仓库尚未创建（匿名 API 404）。
- 处置：不再重试推送、不换仓库名重排；source 目录保持不动，等凭据恢复后由 worker 消费该 pending 请求。仓库 URL 与远端 sha 由主会话在推送成功后回填交付正文。
- 本地工程地址：`E:\AI接单\Clawhunt-2\delivery\work\2334`（已 `git init -b main` 并提交，工作树干净）
- 本地提交：`abf65d14ca5dd0b25b7e01ef2113ab268243032e`（parent `5af594b04d7fd796029a7511c3d5d5277f949caf`）
- 文件数 / 字节：**35 个文件 / 85,738 字节**（`git ls-files` 统计，不含 .git）

## 1. 环境说明

| 项 | 实测值 |
| --- | --- |
| OS / Python | Windows Server + Python 3.11.9（venv 在 `E:\AI接单\Clawhunt-2\delivery\work\.venv2334`，仓库外） |
| PostgreSQL | 16.16 (Debian 16.16-1.pgdg13+1)，端口 **15435** |
| pg_trgm | 1.6（`select extname, extversion from pg_extension` 实测） |
| 另一个实例 15433 | PostgreSQL 16.16 (Anolis)，**没有 pg_trgm 扩展**；本单规则 4 需要 `similarity()` 与 GIN trigram 索引，因此全程使用 15435 端口实例 |
| 数据库 | `2334_test`（迁移建表 + 4 个业务索引），当前 leads 行数 100,032（性能用例写入 10 万 + 少量规则用例） |

索引实测（psql，迁移后）：

```
 ix_leads_company_name_norm_trgm | CREATE INDEX ... USING gin (company_name_norm gin_trgm_ops) WHERE (deleted_at IS NULL)
 ix_leads_org_mobile_hash        | CREATE INDEX ... USING btree (org_id, contact_mobile_hash) WHERE (deleted_at IS NULL)
 ix_leads_org_name_norm          | CREATE INDEX ... USING btree (org_id, company_name_norm) WHERE (deleted_at IS NULL)
 ix_leads_org_uscc               | CREATE INDEX ... USING btree (org_id, uscc) WHERE (deleted_at IS NULL)
```

## 2. 全量测试

命令（仓库根目录）：

```
set PYTHONUTF8=1
set TEST_DATABASE_URL=<15435/2334_test 的 SQLAlchemy URL>
set PHONE_HASH_SALT=local-dev-salt-2334
.venv2334\Scripts\python.exe -m pytest -v
```

真实输出（`delivery\work\2334-logs\pytest-final.log` 末行，EXITCODE=0）：

```
======================= 36 passed, 1 warning in 20.76s ========================
```

（另有一份 junit 报告 `2334-logs\junit.xml` 是 34 条时期的快照，加了 2 条 confirm_duplicate 用例后未重跑 junit；以 36 passed 的终端输出为准。）

## 3. 逐条 AC 实测

### AC1 4 种规则与 3 种建议各 ≥2 用例，全部通过

命令：`.venv2334\Scripts\python.exe -m pytest -vv tests\test_rules.py`

真实输出（节选，共 19 条）：

```
tests/test_rules.py::test_rule1_uscc_exact_is_strong PASSED
tests/test_rules.py::test_rule1_uscc_is_case_and_separator_insensitive PASSED
tests/test_rules.py::test_rule1_uscc_mismatch_is_not_a_collision PASSED
tests/test_rules.py::test_rule2_mobile_hash_exact_is_strong PASSED
tests/test_rules.py::test_rule2_mobile_different_is_not_a_collision PASSED
tests/test_rules.py::test_rule3_name_norm_exact_is_strong PASSED
tests/test_rules.py::test_rule3_same_name_in_another_org_is_not_a_collision PASSED
tests/test_rules.py::test_rule4_similarity_at_or_above_085_is_weak PASSED
tests/test_rules.py::test_rule4_similarity_below_085_is_not_a_collision PASSED
tests/test_rules.py::test_rule4_candidate_contains_stored_name_is_weak PASSED
tests/test_rules.py::test_rule4_stored_name_contains_candidate_is_weak PASSED
tests/test_rules.py::test_rule4_containment_shorter_side_under_four_chars_is_not_a_collision PASSED
tests/test_rules.py::test_suggestion_block_when_strong_and_other_rep PASSED
tests/test_rules.py::test_suggestion_block_when_strong_and_owned_by_self PASSED
tests/test_rules.py::test_suggestion_claim_from_pool_when_strong_and_public_pool PASSED
tests/test_rules.py::test_suggestion_claim_from_pool_for_uscc_hit_in_pool PASSED
tests/test_rules.py::test_suggestion_confirm_duplicate_for_weak_containment PASSED
tests/test_rules.py::test_suggestion_confirm_duplicate_for_weak_similarity PASSED
tests/test_rules.py::test_suggestion_confirm_duplicate_even_when_owned_by_other_rep PASSED
============================= 19 passed in 0.83s ==============================
```

覆盖矩阵：规则1 ×3、规则2 ×2、规则3 ×2、规则4 ×6；建议 block ×2、claim_from_pool ×2、confirm_duplicate ×3。

### AC2 返回体不含其他顾问姓名或 user_id

命令：`.venv2334\Scripts\python.exe -m pytest -vv tests\test_privacy.py`

真实输出：

```
tests/test_privacy.py::test_strong_hit_hides_other_rep_identity PASSED
tests/test_privacy.py::test_weak_hit_hides_other_rep_identity PASSED
tests/test_privacy.py::test_api_response_hides_other_rep_identity PASSED
tests/test_privacy.py::test_owner_type_is_a_bucket_not_an_identity PASSED
======================== 4 passed, 1 warning in 0.87s =========================
```

做法：响应模型 `CollisionResultOut` 只有 9 个字段，`matched_owner_type` 是三值桶；测试分别断言序列化后的 JSON 文本里不出现 `display_name`、`owner_user_id`、`created_by` 的值，并对 HTTP 层再做一次同样断言。

### AC3 10 万条库单次检测 P95 < 50ms

命令 1（独立脚本，先 `--seed` 重建 10 万条并 VACUUM ANALYZE）：

```
python scripts/perf_check.py --seed
```

真实输出：

```
rows=100000 seeded_now=True seed_seconds=4.6
service  {"n": 300, "p50_ms": 14.271, "p95_ms": 19.299, "p99_ms": 21.143, "max_ms": 22.005, "rows": 100000, "iterations": 300, "by_level": {"strong": {..."p95_ms": 6.536}, "weak": {..."p95_ms": 19.779}, "none": {..."p95_ms": 19.753}}}
http     {"n": 50, "p50_ms": 24.377, "p95_ms": 35.158, "p99_ms": 114.216, "max_ms": 114.216, "iterations": 50}
postgres 16.16 (Debian 16.16-1.pgdg13+1) pg_trgm 1.6
RESULT PASS threshold=50ms
```

复用同库再跑一次（不 seed）：`service p50 10.696 / p95 16.828 / p99 20.647`，`http p95 39.46`，`RESULT PASS`。

命令 2（pytest 性能用例，10 万条 + 300 次调用）：

```
python -m pytest -v -m perf -s
```

真实输出：

```
tests\test_perf.py PERF {"rows": 100000, "iterations": 300, "p50_ms": 15.647, "p95_ms": 19.32, "p99_ms": 23.257, "max_ms": 43.308, "levels": {"strong": 91, "weak": 93, "none": 116}}
PERF_SLOW []
================ 1 passed, 33 deselected, 1 warning in 10.29s =================
```

### AC4 lost 且关闭超过 90 天不再触发

命令：`.venv2334\Scripts\python.exe -m pytest -vv tests\test_lost_window.py`

真实输出：

```
tests/test_lost_window.py::test_lost_closed_91_days_ago_is_excluded PASSED
tests/test_lost_window.py::test_lost_closed_10_days_ago_still_blocks PASSED
tests/test_lost_window.py::test_lost_closed_exactly_90_days_ago_still_blocks PASSED
tests/test_lost_window.py::test_lost_without_close_time_still_blocks PASSED
tests/test_lost_window.py::test_expired_lost_lead_does_not_shadow_a_live_lead PASSED
tests/test_lost_window.py::test_soft_deleted_lead_is_excluded PASSED
tests/test_lost_window.py::test_lead_of_another_org_is_excluded PASSED
============================== 7 passed in 0.54s ==============================
```

边界口径：`lost_closed_at < now() - 90 days` 才豁免；正好 90 天仍拦截；`lost` 但缺 `lost_closed_at` 仍拦截；同 org 内已过期的 lost 不会遮挡一条仍有效的线索（`test_expired_lost_lead_does_not_shadow_a_live_lead`）。

### 端点契约（附加证据）

命令：`pytest -vv tests\test_api.py` → `5 passed, 1 warning in 0.60s`（healthz、strong 命中、未知 org 返回 none、company_name 无可用字符 422、X-Actor-User-Id 非 UUID 400）。

## 4. 卫生扫描

对仓库内 35 个文件（排除 .git）扫描，命中数全为 0：

| 模式 | 命中 |
| --- | --- |
| 11 位手机号 `1[3-9]\d{9}` | 0 |
| 邮箱 | 0 |
| Windows 绝对路径 `[A-Za-z]:\\` | 0 |
| `cph_` / `gh[pou]_` 令牌 | 0 |
| `Authorization: Bearer` | 0 |
| 40 位十六进制 sha | 0 |
| localhost / 回环地址 / 裸 IP | 0 |

说明：测试用手机号已统一改为 8 位虚构值（`13800001`/`13900099`/`13700007`），且库内只存 `sha256(salt:digits)`；企业名、信用代码全部来自 `app/demo_data.py` 的固定词池与 `DEMO` 前缀，无任何真实企业/个人信息。

`repo-queue scan --source` 体检结果：`upload_count: 34→35`、`blocked_files: []`、`blocked_content: []`、`ok: true`（初版 `.env.example` 含带口令的示例 URL 被判为 `db_url` 而跳过上传，已改为只列变量名与格式，复查通过）。

## 5. 遗留风险

1. **仓库未推送（最大风险）**：凭据失效导致 `clawhunt-2334-collision-check` 尚不存在；交付正文里的仓库 URL 与提交号需在 worker 消费 `rq-mxdcgb2m-hk3hrc` 后回填，否则 AC 无法被审核方复核。
2. 无真机截图：需求写「性能测试脚本与结果截图」，当前以脚本原始输出（`docs/checks/perf-check.json` + 终端文本）作为证据；截图为二次取证形式，未生成。
3. HTTP 段 p99 有毛刺（50 次样本里出现 84–114ms），来源是 in-process TestClient 的 portal/线程调度，不是 SQL；服务层 p95 与 HTTP p95 均 < 50ms，但若要按 HTTP p99 验收不达标。
4. 0.85 相似度对短中文名不敏感（12 字差 2 字仅 0.625、21 字差 1 字 0.8333），短名重复依赖「互相包含且较短者 ≥4 字」兜底；这是按需求固定阈值的直接结果，未做本地放宽。
5. GIN 索引是全局的，未按 org 分区；超大租户共享索引页。
6. `X-Actor-User-Id` 是 mock 身份（真实部署应从 JWT subject 取），需在对接工单里替换。
7. 迁移 `downgrade()` 不删除 pg_trgm 扩展（同库共享），属有意为之。
