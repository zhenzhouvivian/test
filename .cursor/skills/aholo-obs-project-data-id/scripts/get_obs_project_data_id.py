#!/usr/bin/env python3
"""
Aholo 项目 ID 双向解析脚本
用法：
  # projectId → obsProjectDataId + projectDataId
  python get_obs_project_data_id.py '{"project_id":"3FO4K4W97EN3","region":"sg"}'

  # projectDataId(long) → projectId + obsProjectDataId
  python get_obs_project_data_id.py '{"project_data_id":11789,"region":"cn"}'
"""

import sys
import json
import requests

# LongCryptUtil 参数：KEY=71284230948672, RADIX=35
# Java Long.toString(n, 35) 使用字符集 0-9, a-y
_LONG_CRYPT_KEY = 71284230948672
_RADIX = 35
_DIGITS = "0123456789abcdefghijklmnopqrstuvwxy"  # 35 个字符（Java forDigit 规则）

BASE_URLS = {
    "cn": "https://aholo-platform-service-prodtesttx.qunhequnhe.com",
    "sg": "https://aholo-platform-service-prodtestsg.qunhequnhe.com",
}
PATH = "/aholo/api/backend/ai/project/info"


def long_decrypt(obs_id: str) -> int:
    """obsProjectDataId（base-35 字符串）→ long 型 projectDataId"""
    encoded = int(obs_id.lower(), _RADIX)
    return encoded ^ _LONG_CRYPT_KEY


def long_encrypt(project_data_id: int) -> str:
    """long 型 projectDataId → obsProjectDataId（base-35 字符串）"""
    n = project_data_id ^ _LONG_CRYPT_KEY
    if n == 0:
        return "0"
    result = []
    while n:
        result.append(_DIGITS[n % _RADIX])
        n //= _RADIX
    return "".join(reversed(result))


def query(body: dict, region: str) -> dict:
    base_url = BASE_URLS.get(region)
    if not base_url:
        raise ValueError(f"不支持的 region: {region}，可选 cn / sg")
    url = base_url + PATH
    resp = requests.post(url, json=body, timeout=30)
    resp.raise_for_status()
    return resp.json()


def resolve(params: dict) -> dict:
    region = params.get("region", "cn").lower()

    if "project_id" in params:
        # projectId → obsProjectDataId + projectDataId
        body = {"projectId": params["project_id"]}
        data = query(body, region)
        if str(data.get("c")) != "0":
            raise RuntimeError(f"接口失败: c={data.get('c')} m={data.get('m')}")
        d = data["d"]
        obs_id = d["dataId"]
        project_id = d["id"]
        project_data_id = long_decrypt(obs_id)

    elif "project_data_id" in params:
        # projectDataId(long) → projectId + obsProjectDataId
        body = {"projectDataId": int(params["project_data_id"])}
        data = query(body, region)
        if str(data.get("c")) != "0":
            raise RuntimeError(f"接口失败: c={data.get('c')} m={data.get('m')}")
        d = data["d"]
        obs_id = d["dataId"]
        project_id = d["id"]
        project_data_id = int(params["project_data_id"])

    else:
        raise ValueError("需要 project_id 或 project_data_id 参数")

    result = {
        "projectId": project_id,
        "obsProjectDataId": obs_id,
        "projectDataId": project_data_id,
        "region": region,
    }
    return result


def main():
    if len(sys.argv) < 2:
        print("用法: python get_obs_project_data_id.py '<JSON>'")
        sys.exit(1)

    params = json.loads(sys.argv[1])
    region = params.get("region", "cn")

    try:
        result = resolve(params)
    except Exception as e:
        # 失败时尝试切换 region 重试
        alt_region = "sg" if region == "cn" else "cn"
        print(f"[警告] {region} 失败：{e}，自动切换 {alt_region} 重试…")
        params["region"] = alt_region
        result = resolve(params)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
