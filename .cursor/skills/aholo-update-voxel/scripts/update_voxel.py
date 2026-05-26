#!/usr/bin/env python3
"""
Aholo 体素文件生成触发脚本
用法：
  python update_voxel.py '{"project_data_id": 11789}'
  python update_voxel.py '{"project_data_ids": [11789, 11790]}'
"""

import sys
import json
import requests

UPDATE_VOXEL_URL = (
    "http://holo-service-prodtest.k8s-txyun-prod.qunhequnhe.com"
    "/holo-test/updateVoxel"
)


def trigger(project_data_id: int) -> dict:
    url = f"{UPDATE_VOXEL_URL}?projectDataId={project_data_id}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    success = str(data.get("c")) == "0"
    print(
        f"projectDataId={project_data_id} | URL={url} "
        f"| HTTP={resp.status_code} | c={data.get('c')} | m={data.get('m')} "
        f"| {'成功' if success else '失败'}"
    )
    return {"projectDataId": project_data_id, "url": url, "status": resp.status_code, **data}


def main():
    if len(sys.argv) < 2:
        print("用法: python update_voxel.py '<JSON>'")
        sys.exit(1)

    params = json.loads(sys.argv[1])

    ids = []
    if "project_data_ids" in params:
        ids = params["project_data_ids"]
    elif "project_data_id" in params:
        ids = [params["project_data_id"]]
    else:
        print("错误: 需要 project_data_id 或 project_data_ids")
        sys.exit(1)

    results = [trigger(pid) for pid in ids]
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
