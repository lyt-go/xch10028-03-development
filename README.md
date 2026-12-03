# 考古发掘资料管理系统

考古学家、发掘技师和文物修复师共同管理考古发掘探方，记录出土遗物遗存，鉴定修复后按发掘规程编制报告归档。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 遗址登记 | `site_register` | 遗址档案 | 遗址编号、遗址名称、所属年代 |
| 探方布设 | `trench_layout` | 探方档案 | 探方编号、所属遗址、边长尺寸 |
| 地层记录 | `stratum_record` | 地层档案 | 所属探方、层位编号、土层描述 |
| 遗物登记 | `artifact_register` | 遗物档案 | 遗物编号、出土地点、出土层位 |
| 遗迹记录 | `feature_record` | 遗迹档案 | 遗迹编号、所属探方、遗迹类型 |
| 摄影记录 | `photography_log` | 照片档案 | 拍摄对象、拍摄类型、拍摄角度 |
| 绘图档案 | `drawing_archive` | 绘图记录 | 绘图编号、绘图对象、绘图类型 |
| 土样采集 | `soil_sample_tag` | 土样档案 | 样品编号、取样探方、取样层位 |
| 测年鉴定 | `dating_test` | 测年记录 | 送检样品、测年方法、测年结果 |
| 文物修复 | `restoration_record` | 修复档案 | 修复对象、病害类型、修复方法 |
| 保存环境 | `conservation_env` | 环境记录 | 保存空间、温度读数、湿度读数 |
| 陶器类型学 | `ceramic_typology` | 类型记录 | 器物编号、器型类型、纹饰描述 |
| 发掘日志 | `daily_journal` | 日志档案 | 发掘日期、所属探方、工作内容 |
| 测绘记录 | `survey_mapping` | 测绘数据 | 测绘对象、测绘方法、控制点数量 |
| 田野报告 | `field_report` | 报告档案 | 报告编号、所属遗址、报告章节 |
| 学术论文 | `academic_paper` | 论文档案 | 论文标题、研究遗址、作者团队 |
| 合作团队 | `cooperation_team` | 团队档案 | 团队名称、所属机构、参与人员 |
| 公众传播 | `public_outreach` | 传播资料 | 资料名称、传播主题、目标受众 |

## 年代比对视图（地层年代解释单）

两个实验室对同一样袋的测年结果按「样袋编号 + 取样层位」比对，入口为左侧导航
「年代比对」（前端路由 `/dating-comparison`，视图 `frontend/src/views/DatingCompareView.vue`）。

内置核验场景（见 `backend/app/seed.py`）：

- 地层 `STRA-0061`（探方 `TREN-0061`）的勘图组待发说明
  `PN-DRAFT-STRA-0061-01` 已录入第一实验室 `LAB-612` 的 **3950-4050 BP**（`DT-LAB612-A`，95%）；
- 第二实验室对**同一样袋**补报 **4250-4350 BP**（`DT-LAB612-B`，95%，可信级别相同）；
- 相邻层 `STRA-0060` 存在同编号样袋 `LAB-612` 及实验 `DT-LAB612-ADJ`（3600-3700 BP），
  比对时按原样袋归属排除，不得参与本层区间比对；
- 另含一条已被引用的旧剖面说明 `CITE-STRA-0003-2025-006`，用于按原引用编号回读当时出处。

业务规则（`backend/app/services/dating_comparison.py`）：

1. 比对键是 `(样袋编号, 取样层位)`；相邻层同编号样袋、层位无法核清的重号实验一律进 `excluded`。
2. 两个可比区间不相交时，解释单与剖面说明**保留各自区间和实验来源**，
   `determined_age` 恒为 `null`，结论标注「不定年代·双区间并存」，不生成确定的单个年代。
3. 地层剖面发布接口以解释单为依据：`POST /api/dating-comparison/publish`
   （或统一动作 `POST /api/stratum_record/{id}/actions`，`{"action":"发布年代解释单"}`），
   生成 `JSD-STRA-xxxx-日期-序号` 解释单与 `CITE-STRA-xxxx-年份-版本` 引用编号，
   引用快照关联参与比对的两份实验；重复发布幂等。
4. 按解释单开出复测单：`POST /api/dating-comparison/sheets/{sheet_id}/retest`
   （或 `POST /api/dating_sheet/{id}/actions`，`{"action":"触发复测"}`）；
   复测单保存原样袋来历（层位、取样人、日期、封袋备注），测年组可接手
   （`/retest-orders/{id}/accept`）。
5. 复测结论经 `POST /api/dating-comparison/retest-orders/{order_id}/conclude` 记录，
   **另记一条「复测实验」`dating_test` 记录及其所用实验室/方法/区间**，不覆盖两家原始实验、
   不改写已发布引用；结论闭合前 `GET /api/dating-comparison/interpretation-map/{stratum}`
   返回 409 `INTERPRETATION_MAP_PENDING`（读者只能取注明不定年代的双区间说明），
   闭合后返回含原始双轨 + 复测结论轨的解释图数据。
6. 旧剖面说明按原引用编号回查：`GET /api/dating-comparison/citations/{citation_code}`
   返回发布当时冻结的正文与来源快照；`GET /api/dating-comparison/reader/{stratum}`
   汇总读者可见的双区间说明与解释图门禁状态。

接口同时挂载在 `/api/dating-comparison/...` 与 `/api/dating_comparison/...` 两个前缀；
解释单、复测单、剖面说明分别持久化在仓库的 `dating_sheet`、`retest_order`、`profile_note`
三个 JSON 模块中（随 `Store` 统一读写）。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
