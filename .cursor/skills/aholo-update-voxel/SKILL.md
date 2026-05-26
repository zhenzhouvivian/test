---
name: aholo-update-voxel
description: "触发 Aholo 项目体素文件生成。国内/国外项目均使用同一 GET updateVoxel 接口（holo-service-prodtest），query 参数 projectDataId（long）。当用户提到体素、voxel、updateVoxel、生成体素文件或触发 aholo 体素时使用。"
---

# Aholo 体素文件生成（updateVoxel）

**GET** 触发体素文件生成/更新。**国内、国外项目共用同一接口**，不区分 region，无需切换 URL。

## 接口（国内 / 国外相同）

```
GET http://holo-service-prodtest.k8s-txyun-prod.qunhequnhe.com/holo-test/updateVoxel?projectDataId={long}
```

| 参数 | 类型 | 说明 |
|------|------|------|
| projectDataId | long | 数据库 project_data 主键 ID（**非** obs 加密串） |

**成功：** 响应 `c == "0"`。

## 与项目 region 的关系

| 步骤 | 是否区分国内/国外 |
|------|-------------------|
| 解析 projectDataId（`aholo-obs-project-data-id`） | **是**（cn / sg 不同 platform 域名） |
| 触发体素 `updateVoxel` | **否**（统一走上表 URL） |

## Script

```bash
python scripts/update_voxel.py '<JSON>'
```

| Param | Required | Description |
|-------|----------|-------------|
| project_data_id | yes | long 型 projectDataId |
| project_data_ids | no | 批量 long 列表 |

```bash
python scripts/update_voxel.py '{"project_data_id":11789}'
```

## 仅有 projectId / obsProjectDataId 时

1. 用 **`aholo-obs-project-data-id`** 按 **cn/sg** 查出 long 型 **projectDataId**
2. 再调用本接口（**同一 URL**，与 cn/sg 无关）

## Agent 行为

1. `project_data_id` 必须为 **long**；加密串先经 `aholo-obs-project-data-id` 换算。
2. **不要**因国内/国外而选择不同 updateVoxel 地址。
3. 执行 GET 后汇报 `projectDataId`、完整 URL、HTTP 状态、`c`/`m`。
