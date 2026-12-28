# OpenParkCAD

**车辆运动学约束下的停车场自动布局优化系统设计与实现**

OpenParkCAD is a Python research tool for parking layout design. It optimizes roads and parking bays together and verifies a complete entry-to-exit journey for each bay with all other bays occupied.

OpenParkCAD 根据地块边界、障碍物、出入口和设计车辆生成停车场平面方案。道路图规划器同时调整道路连接、道路位置和车位排列，优先保留**能完成进场、倒车入位、驶出车位和离场的车位**。可导出 DXF 图纸、SVG 预览、JSON 报告和离线行程回放。

[离线演示](docs/proposal.zh-CN.html) · [算法架构与实验](docs/planning_architecture.zh-CN.md) · [最小输入](examples/road_graph/entry_court.json) · [English guide](docs/verified_capacity.md)

![双翼凹口地块对比。左图有 73 个有效车位，右图移除橙色连接段后，两排共增加 4 个车位，合计 77 个。](docs/images/rear-notch.svg)

上图根据[双翼凹口地块](tests/fixtures/generation_quality/rear_notch.json)第 2、3 轮的求解结果绘制。车辆可以从两侧通行，移除左图橙色路段后，两排各多出两个车位，有效车位从 **73 个增至 77 个**。第 4 轮平移道路后，初排达到 78 个，只有 76 个通过整程复验，系统保留了右图方案。

> 这是面向方案比选的研究原型。验证范围从入口内侧到出口内侧，假定其他车位均已占用，每次模拟一辆车。实际场地仍需独立核查场外接驳、会车、消防、无障碍和当地规范。

## 快速开始 · Quick start

**直接看效果**　下载仓库中的 [proposal.zh-CN.html](docs/proposal.zh-CN.html)，用浏览器打开本地文件即可查看候选方案、空地分布和车辆轨迹。演示内含数据，无需启动服务。

**复现上图**　在仓库根目录运行以下命令。需要 Python 3.10 或更新版本。示例使用 OR-Tools 的 CP-SAT 选择相互兼容的车位，因此安装 `optimizer` 扩展。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[optimizer]"
```

```powershell
.\.venv\Scripts\python.exe -m openparkcad solve tests/fixtures/generation_quality/rear_notch.json `
  --joint-search --compact-report `
  --out output/graph/layout.dxf --preview output/graph/layout.svg `
  --report output/graph/report.json --review-bundle output/graph/review.json `
  --diagnostics output/graph/rejected.json --delivery-manifest output/graph/delivery.json

.\.venv\Scripts\python.exe -m openparkcad view output/graph/review.json --out output/graph/explore.html
```

打开 `output/graph/explore.html` 查看方案，移动文件时请一起保留同目录的 `review.js` 和 `review.css`。若求解未找到通过验证的方案，请先看 `rejected.json`。此时不会生成新的正式图纸、报告或回放包。

在 Linux 或 macOS 上，将解释器路径换成 `.venv/bin/python`，多行命令改用反斜杠续行。

**试跑小型场地**　[最小示例](examples/road_graph/entry_court.json)使用贪心算法，无需 OR-Tools。在已激活的虚拟环境中运行以下命令，即可在 `output/` 下查看 `layout.dxf`、`layout.svg` 和 `report.json`。

```sh
python -m pip install -e .
python -m openparkcad solve examples/road_graph/entry_court.json --compact-report
```

## 规划器怎样决定改哪条路

1. **生成道路图。** 在出入口确定的局部坐标系中，根据边界、障碍物和道路宽度计算可通行区间。把交点切分成路口，生成多张连通的候选道路图。路口数、回路数和主路位置由场地几何决定。
2. **沿路布置车位。** 分别计算每条道路两侧的可用长度，扣除交叉口、障碍和退界。用冲突图记录不能同时保留的车位，再用贪心算法或 CP-SAT 选出兼容子集。
3. **逐位复验行程。** 道路图描述路段连接关系，车辆姿态图还记录后轴位置和车头方向。系统用低速自行车模型检查转弯、倒车距离、车身扫掠和其他车位的占用。移除冲突车位后，重新验证剩余车位。
4. **根据结果改路和重排。** 根据逐路、逐侧的有效车位数，尝试增删连接、平移道路、绕行重连或调整排位起点。每次修改都要重新验证。在时间和评估次数上限内，优先比较有效车位数，数量相同时再比较综合评分。

当前道路图规划器支持平面地块、刚性设计车辆、等宽双向车道和 90° 垂直车位。地块可以整体旋转，参与规划的出入口方向须相互平行或正交。搜索有计算上限，无法保证全局最优。

[道路图生成与编辑](openparkcad/planning/graph/) · [联合搜索](openparkcad/planning/joint.py) · [整程校验](openparkcad/road_traversal.py) · [算法详解](docs/planning_architecture.zh-CN.md)

## 在自己的场地上运行

复制 [entry_court.json](examples/road_graph/entry_court.json)，替换地块、障碍、出入口、车型、车位和车道参数。长度单位为米。需要明确车辆最小转弯半径的参考点，外前轮半径与后轴中心轨迹半径不同。

| 运行方式 | 行为 |
| --- | --- |
| `solve site.json --joint-search` | 生成初始道路图，利用验证结果继续修改道路和车位 |
| `solve site.json --maximize-parking` | 使用同样的道路图生成器和行程校验，只比较初始图及其车位排列 |
| `solve site.json` | 按输入配置执行。开启路网且未指定家族时，默认使用 `road_graph` 并启用反馈 |

两个命令行开关只覆盖本次运行的规划策略，原始文件保持不变。要把联合搜索设为项目默认策略，可将以下片段合并到场地 JSON 中，保留已有的其他参数。

```json
{
  "optimization": {
    "road_network": { "enabled": true }
  }
}
```

默认最多尝试 8 次完整评估，搜索时间预算为 120 秒。输入中的 `max_full_evaluations` 和 `refinement_budget_seconds` 可覆盖这两项设置。上图示例将评估次数限定为 4 次。

未开启路网的输入沿用原有求解流程。旧项目可以在 `families` 中显式指定 `["legacy"]` 或 `["parallel_ladder"]`。道路图搜索独立运行，强制校验整段行程，失败时不会退回模板生成器。

[路网参数与预算](docs/road_network_input.md) · [输入模型](docs/input_model.md) · [JSON Schema](schema/openparkcad-input.schema.json) · [旧版能力与限制](docs/current_status.md)

<details>
<summary>从已有 DXF 提取场地</summary>

按[图层映射与导入约定](docs/cad_import_contract.md)准备映射和项目默认值。以下示例使用仓库内的毫米制图纸，保留源文件，并将输出 DXF 恢复到源坐标与单位。求解采用导入后的项目配置。

```powershell
.\.venv\Scripts\python.exe -m openparkcad import-dxf tests/fixtures/cad/rectangle_mm.dxf `
  --mapping tests/fixtures/cad/rectangle_mm.mapping.json `
  --defaults tests/fixtures/cad/project_defaults.json `
  --out site.json --diagnostics import.json
.\.venv\Scripts\python.exe -m openparkcad solve site.json `
  --out layout.dxf --preview layout.svg --report report.json --source-coordinates
```

</details>

## 如何核对结果

使用道路图规划器时，先在 `report.json` 中找到 `road_traversal_validation.journeys`，按车位 ID 核对完整行程。以下字段均位于 `layout_search.road_network_search` 下。

| 字段 | 可以回答的问题 |
| --- | --- |
| `official_mapping.road_graph` | 最终方案有哪些路口、路段和允许的转向？ |
| `joint_search.trace` | 每轮修改了哪个方案，为什么保留或放弃？ |
| `skeletons` | 初排与复验相差多少，哪些候选失败或未评估？ |
| `space_use` | 许可停车区内，车位、路面和未分配区域各占多少面积？ |
| `budget` | 搜索是否用完了评估次数或时间？ |

空白区域可能是车位间隙、零散边角、车辆无法到达的区域，也可能还有利用潜力。判断能否增设车位，需要同时核对连续尺寸、道路接入和车辆扫掠空间。

`--compact-report` 只去掉 JSON 缩进。交付清单 `delivery.json` 记录输入与输出文件的校验信息。通过 Python API 调用规划器时，先用 `openparkcad.publication.official_layout_valid(result)` 检查结果能否发布。

## 初步对照实验

在 **27 个合成开发场地**上，对比仅评估初始图和允许反馈改路两种策略。两组使用相同的初始图来源、车型、车位标准、检查规则和逐场地预算，各执行 112 次完整评估。场地过窄和横向障碍截断通路的两个反例，两组均未找到可发布方案。下表统计双方均有解的 **25 个场地**。

| 指标 | 仅初始图 | 联合优化 | 变化 |
| --- | ---: | ---: | ---: |
| 有效车位总数 | 2,305 | 2,401 | +96（+4.16%） |
| 车位总面积 ÷ 许可停车总面积 | 31.56% | 32.90% | +1.34 个百分点 |

其中 15 个场地增加，8 个持平，2 个各减少 1 位。后两例中，联合搜索把有限的评估机会用于局部调整，错过了更好的初始排列。这里的增幅是合计值，不能直接推算真实项目的收益。

[逐场地记录](docs/verification/road_graph_comparison.jsonl) · [输入清单与复现步骤](benchmarks/graph_sites/README.md) · [对照脚本](tools/compare_planners.py)

## 开发与文档

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,optimizer]"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest --cov=openparkcad --cov-report=term-missing
.\.venv\Scripts\python.exe -m build
```

- [文档索引](docs/README.md) · [示例目录](docs/examples_catalog.md) · [更新记录](CHANGELOG.md)
- [车辆与约束](docs/v0.3_vehicle_and_constraints.md) · [整程校验规则](docs/road_traversal_contract.md) · [交付范围](docs/supported_delivery_scope.md)
- [开题讲稿与问答](docs/proposal_talk.zh-CN.md) · [真实场地验证方案](docs/real_site_case_protocol.md)

[MIT License](LICENSE)
