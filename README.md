# 桥梁健康监测智能分析系统

桥梁工程师、检测技师和结构分析师共同监测桥梁健康状态，采集传感器数据，AI模型分析结构损伤趋势后按规范生成评估报告。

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
| 桥梁档案 | `bridge_register` | 桥梁档案 | 桥梁编号、桥梁名称、结构类型 |
| 传感器部署 | `sensor_deploy` | 传感器档案 | 传感器编号、传感器类型、安装位置 |
| 应变数据 | `strain_data` | 应变记录 | 记录编号、传感器编号、应变值 |
| 振动数据 | `vibration_data` | 振动记录 | 记录编号、传感器编号、振动频率 |
| 位移监测 | `displacement_data` | 位移记录 | 记录编号、传感器编号、水平位移 |
| 巡检任务 | `inspection_task` | 巡检任务 | 任务编号、对应桥梁、巡检类型 |
| 病害记录 | `defect_record` | 病害记录 | 病害编号、对应桥梁、病害类型 |
| 维修方案 | `repair_plan` | 维修方案 | 方案编号、对应病害、维修工艺 |
| 荷载试验 | `load_test` | 试验记录 | 试验编号、对应桥梁、试验类型 |
| 腐蚀监测 | `corrosion_monitor` | 腐蚀记录 | 记录编号、对应桥梁、检测部位 |
| 索力监测 | `cable_force` | 索力记录 | 记录编号、对应桥梁、拉索编号 |
| 温度监测 | `temperature_monitor` | 温度记录 | 记录编号、对应桥梁、测点位置 |
| 预应力监测 | `tendon_monitor` | 预应力记录 | 记录编号、对应桥梁、钢束编号 |
| 损伤预测 | `damage_predict` | 预测结果 | 预测编号、对应桥梁、预测模型 |
| 支座监测 | `bearing_monitor` | 支座记录 | 记录编号、对应桥梁、支座编号 |
| 风振监测 | `wind_monitor` | 风振记录 | 记录编号、对应桥梁、风速值 |
| 伸缩缝监测 | `expansion_joint` | 伸缩缝记录 | 记录编号、对应桥梁、缝编号 |
| 裂缝监测 | `crack_monitor` | 裂缝记录 | 记录编号、对应桥梁、裂缝位置 |
| AI模型配置 | `ai_model_config` | 模型配置 | 模型编号、模型名称、预测目标 |
| 报告生成 | `report_generate` | 评估报告 | 报告编号、对应桥梁、报告类型 |
| 外协审批委托 | `approval_delegation` | 审批委托 | 委托编号、管养单位、方案编号、审批工序、外协审批人、授权开始/截止 |
| 维修批准回执 | `repair_approval` | 批准回执 | 批准编号、委托编号、方案编号、病害编号、审批工序、审批人、批准来源 |

## 外协审批交接

维修方案的审批权可以在有限期限内委托给指定管养单位名下的外协审批人，
解决「维修方案缺少外协审批交接授权记录」的问题。

- **审批委托（`approval_delegation`）**：面向「指定管养单位 + 指定维修方案 +
  指定工序 + 授权期限」登记，期限内外协审批人只能领取授权工序；本桥未委托的
  另一方案、他桥同号病害都不会命中这张委托。委托可「到期关闭」或被管养单位
  「接回撤销」。
- **批准回执（`repair_approval`）**：回执不接受手工登记，只能由外协受理或
  管养单位内部批准生成。同一「方案 + 工序」无论受理、接续、断线重试多少次，
  对外只有一份「已生效」回执，冲突的后到回执判定为「已失效」并留痕原因。
- **病害办理核对**：病害「制定方案」前调用核对接口，只采用身份（批准人/委托/
  管养单位）和范围（桥梁、病害、方案、工序）都核对通过的生效回执；欠签字时
  返回下一步该找的审批人。

专用接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/approval/accept` | 外协审批人在授权期限内受理批准请求，生成「受理中」回执 |
| GET | `/api/approval/defect/{病害编号}/check` | 制定方案前核对：是否有可执行批准、欠签找谁 |
| GET | `/api/approval/receipt/{批准编号}` | 断线重试前确认原批准是否已成为实际生效凭据 |

回执的状态动作 `审批接续` 与 `断线重试` 共用同一条幂等判定路径；维修方案
`批准方案` 在授权窗口内会被拦截并引导走外协受理，无有效委托时才走内部批准。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
