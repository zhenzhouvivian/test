---
name: aholo-cms-project-query
description: "用于查询 Aholo 后台 CMS 项目数据：支持按时间、用户、状态、场景等条件进行分页检索项目列表，并获取单个项目详情含任务输入（traceId、originResources 等）；可按需过滤内部用户项目并维护自定义内部用户集合。仅用于 Aholo CMS 的查询与内部用户维护，不用于项目创建/修改等写操作；调用需已连接 VPN，并根据 cn/com 选择正确区域域名，未指定区域默认查询国内数据。"
version: "0.0.2"
---

# Aholo CMS 项目接口（列表与详情）

## 前置条件

必须连接 VPN，否则无法访问 CMS 内网域名。

## 域名选择

| 数据区域 | platform base_url |
| --- | --- |
| 国内 / cn | `http://aholo-platform-service-prodtesttx.k8s-txyun-prod.qunhequnhe.com` |
| 国外 / com | `http://aholo-platform-service-prodtestsg.k8s-aws-sg-prod.qunhequnhe.com` |

若用户未指定区域，默认使用国内域名。

## 项目列表

- 方法：`POST`
- 路径：`/aholo/api/cms/project/list`
- Content-Type：`application/json`
- 认证：无需登录

常用请求字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `start` | int | 分页起始偏移，从 0 开始 |
| `num` | int | 每页条数 |
| `projectId` | String | 项目 ID |
| `userId` | String | 用户 ID |
| `startTime` | Long | 起始时间，毫秒时间戳，规范必传 |
| `endTime` | Long | 结束时间，毫秒时间戳，规范必传 |
| `taskStatusList` | List<Integer> | 任务状态，3 表示成功 |
| `projectScene` | String | `model` / `space` / `ai_gen` |
| `excludeInnerUser` | Boolean | 是否过滤内部用户 |

注意：分页必须使用 `start` / `num`，不要用 `offset` / `limit`。

## 项目详情

- 方法：`GET`
- 路径：`/aholo/api/cms/project/detail`
- Query：`projectId`
- 认证：无需登录

详情返回的项目在 Qunhe 标准包体 `d` 中。原始用户输入素材通常在：

```text
d.task.input.originResources
```

`originResources` 中资源对象常用字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `url` | String | 资源地址 |
| `name` | String | 资源名称 |
| `type` | Integer | 资源类型 |
| `meta` | Object | 元数据，如视频宽高和时长 |

## 使用规则

1. 查询前确认当前环境已连接 VPN。
2. 未指定时间范围时默认查最近 7 天。
3. 默认查询国内数据；明确是国外数据时切到 com 域名。
4. 拉取素材时先查列表，再对每个项目调用详情并读取 `task.input.originResources`。
5. 只读查询项目数据，不调用创建、修改、删除项目接口。
