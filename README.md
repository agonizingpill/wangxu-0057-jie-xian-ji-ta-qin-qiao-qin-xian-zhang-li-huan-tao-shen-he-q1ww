# 借弦 · 吉他琴桥琴弦张力换套审核

近禾社区吉他教室有三架用于借还的练习琴。检查员以前用单列弦长查表预估张力，很难同时判断弦距；未开封的弦套常被多个工单预留，归还库的人也会漏附原台实测。此后端用同桥型工作台历史训练双输出回归，核对实物套装编号并记录调音，核签人确认琴可归借用架。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18636/health
docker compose down -v --remove-orphans
```

网关 18636，API 19636，PostgreSQL 18136。Python 3.11、FastAPI、SQL 工作队列、Redis 心跳、Nginx。契约 `/openapi.json`。在 `backend` 安装 requirements，设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 后本地启动 Uvicorn 和 `python -m core.queue_worker`。默认 `SEED_DEMO=true`。admin、operator、viewer 口令分别为 admin-wangxu-demo、operator-wangxu-demo、viewer-wangxu-demo。管理员维护台架参照和归架，操作员领套、作业和调音，三角色可查询。

1. 08:30 核对 `GT-101` 固定琴桥和 `KIT-16` 同类弦套。
2. 08:40 根据封套 `PKG-016` 开换套单，桥型不兼容时退回。
3. 09:00 历史 48 次工作台预估弦组总张力与弦距。
4. 09:40 安装时同时扫描原封套和本单工作表。
5. 10:00 首次调音 `TUNE-WRONG` 出现偏差，归架被阻止。
6. 10:15 录第二次实际调音 `TUNE-FINAL`，另一人出 `LOAN-016` 并归架。

偏最小二乘 PLS 用带内部缩放的三成分模型，输入弦长与弦套规格附件，输出张力和弦距。每类至少 20 次同桥台数据，所有输入须落在实际训练范围内。归架用最后一次现场测量，保留失败的先前测量。演示数值为仿真量测。状态在迁移 010/020/030/040、`orders.py`、`installation.py`、`clearance.py` 和 `calibration.py`。

## 同桥型基线与单琴归架实测校准

同桥同款的两把练习琴在 PLS 下输入相同、弦距估值相同，但单琴几何偏差会让一把总偏高、另一把很准。估算接口（`POST /orders/{code}/predict`，经工作队列落 `fit_predictions`）因此在同桥型 PLS 基线之上，按**该琴已签归架凭证**（`loan_clearances` 关联的 `instrument_tunes`）叠加一个加性弦距修正：

- 只有签过归架凭证的实测才算证据；仅录入调音、未签凭证的读数（含被容差拦下的失败测量）一律不计，凭证与下一张估算并发提交时由 `instruments` 行锁串行化，未签读数不会进入依据。
- 每次残差 = 凭证实测弦距 − 该凭证估算单当时快照里的同桥 PLS 基线弦距（`prediction.baseline_action`），历史语料增长或旧单重算都不改写当时依据。
- 至少 **2 次**已签实测才应用单琴偏移（均值，并夹在 ±0.24 归架容差带内）；只有一次、且常贴着容差边的新读数时，弦距仍取同桥型基线，`calibration.applied=false`。
- 每张估算单的 `prediction.calibration` 持久化完整回读依据：用了哪几次凭证/实测（`clearance_order`、`certificate`、`tune_id`、`tuning_tag`、实测值、当时基线、残差、签署人/时间）、计数、偏移与算出的弦距；`GET /predictions/{id}` 与 `GET /orders/{code}/predictions` 可回读，`GET /instruments/{code}/calibration` 给出该琴当前依据汇总。
- 已出估算单与已签凭证只增不改；同一单重试（HTTP 重发或队列任务重复）回放原估算单，`fit_predictions(order_code)` 唯一索引保证不重复出单。许可证见 LICENSE。

## 目录结构

```text
├── backend/                 FastAPI 应用、业务处理和后台任务
│   ├── main.py              应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile           构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt     Python 依赖清单
│   ├── core/                运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py        读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py   登录和身份查询接口
│   │   ├── jobs.py          后台任务入队与状态查询
│   │   └── queue_worker.py  从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/              练习琴库存、换弦工单、张力弦距估计和调音验收
│   │   ├── routes.py        业务 API 的路由入口
│   │   ├── bridge_book.py   登记练习琴及琴桥规格
│   │   ├── calibration.py   按已签归架实测做单琴弦距校准与依据回读
│   │   ├── pls_model.py     用偏最小二乘估计张力和弦距
│   │   ├── orders.py        登记换弦工单和物理弦套预留
│   │   ├── clearance.py     复核实际调音记录并确认归架
│   │   ├── tasks.py         为 worker 注册本项目的异步任务
│   │   └── seed.py          准备业务演示数据
│   ├── migrations/          按编号执行的 PostgreSQL 迁移，覆盖琴桥库存、换弦工单和台架见证
│   │   └── 001_core.sql     创建账号、审计事件和任务队列表
│   └── scripts/             演示环境初始化命令
│       └── seed_demo.py     初始化演示账号并导入业务样例
├── gateway/                 Nginx 网关配置
│   └── default.conf         转发 HTTP 请求到 API，并限制登录频率
├── .env.example             本地启动所需的环境变量示例
└── docker-compose.yml       编排网关、API、worker、PostgreSQL 与 Redis
```
