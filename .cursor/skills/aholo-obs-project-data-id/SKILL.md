---
name: aholo-obs-project-data-id
description: "Aholo 项目信息双向解析：当用户需要在 Aholo 内进行 projectId（加密字符串）与 projectDataId（long）/obsProjectDataId 的互查、互转或解密对齐时，调用同一接口 POST /aholo/api/backend/ai/project/info（支持 cn/sg），返回标准三元组：projectId、obsProjectDataId、projectDataId（基于 LongCryptUtil 解密）。适用于 Aholo 项目 ID 查询/校验/对齐，不适用于非 Aholo 系统或格式不符的 ID、创意类需求，需具备接口与脚本可用环境。"
---

# Aholo 项目 ID 解析

同一接口 **`POST /aholo/api/backend/ai/project/info`**，按入参方向不同：

| 入参 | 请求体 | 响应取值 |
|------|--------|----------|
| **projectId** | `{"projectId":"<加密 projectId>"}` | `d.dataId` → obsProjectDataId；decrypt → projectDataId |
| **projectDataId** | `{"projectDataId":<long>}` | `d.id` → **projectId**；`d.dataId` → obsProjectDataId |

成功：`c == "0"`。

## 最终输出（两种方向均输出完整三元组）

| 字段 | 含义 |
|------|------|
| **projectId** | `d.id` |
| **obsProjectDataId** | `d.dataId`（加密字符串） |
| **projectDataId** | `LongCryptUtil.decrypt(d.dataId)`（long） |

## 环境

| region | 说明 | Base URL |
|--------|------|----------|
| `cn` | 国内 | `https://aholo-platform-service-prodtesttx.qunhequnhe.com` |
| `sg` | 国外 | `https://aholo-platform-service-prodtestsg.qunhequnhe.com` |

## Script

```bash
python scripts/get_obs_project_data_id.py '<JSON>'
```

| Param | Required | Description |
|-------|----------|-------------|
| project_id | 二选一 | 加密 projectId → 查 data |
| project_data_id | 二选一 | long 型 projectDataId → 查 projectId |
| region | no | `cn`（默认）或 `sg` |

```bash
# projectId → obs + long
python scripts/get_obs_project_data_id.py '{"project_id":"3FO4K4W97EN3","region":"sg"}'

# projectDataId(long) → projectId + obs
python scripts/get_obs_project_data_id.py '{"project_data_id":11789,"region":"sg"}'
```

## LongCryptUtil

`com.qunhe.kate.holo.service.web.utils.LongCryptUtil`：`KEY=71284230948672`，`RADIX=35`。`projectDataId = decrypt(obsProjectDataId)`。

## Agent 行为

1. 根据用户给的是 **projectId 字符串** 还是 **projectDataId 数字** 选择请求体字段。
2. **必须**跑脚本；成功后汇报 **projectId、obsProjectDataId、projectDataId** 三项。
3. 确认 `cn` / `sg`；失败可换 region 重试。
