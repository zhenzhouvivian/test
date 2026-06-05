#!/usr/bin/env python3
"""Fetch Aholo CMS media, prepare 500px images, run a workflow, and write HTML.

The script intentionally keeps API keys out of source control. Provide the
workflow key through QUNHE_AGENT_API_KEY or --workflow-api-key.
"""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests


CN_CMS_BASE_URL = "http://aholo-platform-service-prodtesttx.k8s-txyun-prod.qunhequnhe.com"
COM_CMS_BASE_URL = "http://aholo-platform-service-prodtestsg.k8s-aws-sg-prod.qunhequnhe.com"
DEFAULT_WORKFLOW_BASE_URL = "https://agent.qunhequnhe.com"
DEFAULT_MAX_SIZE = 500
DEFAULT_SAMPLE_COUNT = 10
REQUEST_TIMEOUT = 45

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".heif"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mpeg", ".mpg"}


@dataclass
class Resource:
    url: str
    name: str = ""
    type: Any = None
    meta: dict[str, Any] | None = None


@dataclass
class PreparedProject:
    project_id: str
    images: list[Path] = field(default_factory=list)
    first_image: Path | None = None
    workflow_result: Any = None
    workflow_error: str | None = None
    media_error: str | None = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch Aholo CMS originResources, sample media to <=500px images, run workflow, and write results.html."
    )
    parser.add_argument("--region", choices=["cn", "com"], default="cn", help="CMS data region. Default: cn.")
    parser.add_argument("--project-id", action="append", dest="project_ids", help="Specific project ID. Repeatable.")
    parser.add_argument("--user-id", help="Filter CMS list by user ID.")
    parser.add_argument("--start-time", type=int, help="CMS start time in milliseconds. Default: now - 7 days.")
    parser.add_argument("--end-time", type=int, help="CMS end time in milliseconds. Default: now.")
    parser.add_argument("--start", type=int, default=0, help="CMS pagination start offset.")
    parser.add_argument("--num", type=int, default=20, help="CMS page size when project IDs are not provided.")
    parser.add_argument("--task-status", type=int, action="append", dest="task_statuses", help="CMS task status filter.")
    parser.add_argument("--project-scene", choices=["model", "space", "ai_gen"], help="CMS project scene filter.")
    parser.add_argument("--exclude-inner-user", action="store_true", help="Ask CMS to filter known internal users.")
    parser.add_argument("--sample-count", type=int, default=DEFAULT_SAMPLE_COUNT, help="Uniform sample count. Default: 10.")
    parser.add_argument("--max-size", type=int, default=DEFAULT_MAX_SIZE, help="Max output image width/height. Default: 500.")
    parser.add_argument("--output-dir", default="outputs/aholo_cms_workflow", help="Directory for downloads and results.")
    parser.add_argument("--workflow-base-url", default=DEFAULT_WORKFLOW_BASE_URL, help="Workflow API base URL.")
    parser.add_argument("--workflow-api-key", default=os.environ.get("QUNHE_AGENT_API_KEY"), help="Workflow API key.")
    parser.add_argument("--workflow-input-field", help="Workflow file input variable name. Auto-detected when omitted.")
    parser.add_argument("--workflow-user", default="aholo-cms-workflow-runner", help="Workflow API user identifier.")
    parser.add_argument(
        "--workflow-extra-inputs",
        default="{}",
        help="JSON object merged into workflow inputs, e.g. '{\"scene\":\"model\"}'.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Prepare media and HTML without calling workflow.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    require_command("ffmpeg")
    require_command("ffprobe")

    output_dir = Path(args.output_dir) / time.strftime("%Y%m%d_%H%M%S")
    raw_dir = output_dir / "raw"
    frame_dir = output_dir / "frames"
    raw_dir.mkdir(parents=True, exist_ok=True)
    frame_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    cms_base_url = CN_CMS_BASE_URL if args.region == "cn" else COM_CMS_BASE_URL

    project_ids = args.project_ids or fetch_project_ids(session, cms_base_url, args)
    print(f"Found {len(project_ids)} project(s).")

    extra_inputs = parse_json_object(args.workflow_extra_inputs, "--workflow-extra-inputs")
    workflow_input_field = args.workflow_input_field
    if not args.dry_run:
        if not args.workflow_api_key:
            raise SystemExit("Missing workflow API key. Set QUNHE_AGENT_API_KEY or pass --workflow-api-key.")
        workflow_input_field = workflow_input_field or discover_workflow_input_field(
            session,
            args.workflow_base_url,
            args.workflow_api_key,
        )
        print(f"Using workflow input field: {workflow_input_field}")

    prepared_projects: list[PreparedProject] = []
    for project_id in project_ids:
        prepared = PreparedProject(project_id=project_id)
        prepared_projects.append(prepared)
        print(f"Processing project {project_id}...")

        try:
            detail = fetch_project_detail(session, cms_base_url, project_id)
            resources = extract_origin_resources(detail)
            prepared.images = prepare_project_media(
                session=session,
                resources=resources,
                project_id=project_id,
                raw_dir=raw_dir,
                frame_dir=frame_dir,
                sample_count=args.sample_count,
                max_size=args.max_size,
            )
            prepared.first_image = prepared.images[0] if prepared.images else None
        except Exception as exc:  # Keep producing rows for failed projects.
            prepared.media_error = str(exc)
            print(f"  media error: {prepared.media_error}", file=sys.stderr)
            continue

        if args.dry_run:
            prepared.workflow_result = {"dry_run": True, "prepared_images": len(prepared.images)}
            continue

        try:
            uploaded_files = [
                upload_workflow_file(session, args.workflow_base_url, args.workflow_api_key, image_path, args.workflow_user)
                for image_path in prepared.images
            ]
            inputs = dict(extra_inputs)
            inputs[workflow_input_field] = uploaded_files
            prepared.workflow_result = run_workflow(
                session=session,
                workflow_base_url=args.workflow_base_url,
                api_key=args.workflow_api_key,
                inputs=inputs,
                user=args.workflow_user,
            )
        except Exception as exc:
            prepared.workflow_error = str(exc)
            print(f"  workflow error: {prepared.workflow_error}", file=sys.stderr)

    html_path = write_results_html(output_dir, frame_dir, prepared_projects, max_size=args.max_size)
    print(f"HTML result written to: {html_path}")
    return 0


def require_command(command: str) -> None:
    if shutil.which(command) is None:
        raise SystemExit(f"Required command not found: {command}")


def fetch_project_ids(session: requests.Session, cms_base_url: str, args: argparse.Namespace) -> list[str]:
    now_ms = int(time.time() * 1000)
    payload: dict[str, Any] = {
        "startTime": args.start_time or now_ms - 7 * 24 * 60 * 60 * 1000,
        "endTime": args.end_time or now_ms,
        "start": args.start,
        "num": args.num,
    }
    if args.user_id:
        payload["userId"] = args.user_id
    if args.task_statuses:
        payload["taskStatusList"] = args.task_statuses
    if args.project_scene:
        payload["projectScene"] = args.project_scene
    if args.exclude_inner_user:
        payload["excludeInnerUser"] = True

    response = session.post(
        f"{cms_base_url}/aholo/api/cms/project/list",
        json=payload,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    result = unwrap(data)
    rows = result.get("result", result if isinstance(result, list) else [])
    if not isinstance(rows, list):
        raise RuntimeError(f"Unexpected CMS list response: {json.dumps(data, ensure_ascii=False)[:500]}")

    project_ids = []
    for row in rows:
        project_id = row.get("id") or row.get("projectId") or row.get("obsId")
        if project_id:
            project_ids.append(str(project_id))
    return project_ids


def fetch_project_detail(session: requests.Session, cms_base_url: str, project_id: str) -> dict[str, Any]:
    response = session.get(
        f"{cms_base_url}/aholo/api/cms/project/detail",
        params={"projectId": project_id},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    detail = unwrap(data)
    if not isinstance(detail, dict):
        raise RuntimeError(f"Unexpected CMS detail response for {project_id}")
    return detail


def unwrap(response_json: Any) -> Any:
    if isinstance(response_json, dict) and "d" in response_json:
        return response_json["d"]
    return response_json


def extract_origin_resources(detail: dict[str, Any]) -> list[Resource]:
    task = detail.get("task") or {}
    task_input = task.get("input") or {}
    if isinstance(task_input, str):
        task_input = json.loads(task_input)
    origin_resources = task_input.get("originResources") or []
    resources = []
    for item in origin_resources:
        if isinstance(item, str):
            item = {"url": item}
        if not isinstance(item, dict) or not item.get("url"):
            continue
        resources.append(
            Resource(
                url=str(item["url"]),
                name=str(item.get("name") or Path(urlparse(str(item["url"])).path).name or "resource"),
                type=item.get("type"),
                meta=item.get("meta") if isinstance(item.get("meta"), dict) else None,
            )
        )
    return resources


def prepare_project_media(
    session: requests.Session,
    resources: list[Resource],
    project_id: str,
    raw_dir: Path,
    frame_dir: Path,
    sample_count: int,
    max_size: int,
) -> list[Path]:
    if sample_count < 1:
        raise ValueError("--sample-count must be >= 1")

    image_resources = [resource for resource in resources if classify_resource(resource) == "image"]
    video_resources = [resource for resource in resources if classify_resource(resource) == "video"]
    prepared_images: list[Path] = []

    selected_images = sample_evenly(image_resources, sample_count)
    for index, resource in enumerate(selected_images, start=1):
        raw_path = download_resource(session, resource, raw_dir / safe_name(project_id), index)
        output_path = frame_dir / f"{safe_name(project_id)}_image_{index:02d}.jpg"
        resize_image(raw_path, output_path, max_size)
        assert_within_limit(output_path, max_size)
        prepared_images.append(output_path)

    for video_index, resource in enumerate(video_resources, start=1):
        raw_path = download_resource(session, resource, raw_dir / safe_name(project_id), video_index + 1000)
        frame_times = uniform_video_times(raw_path, sample_count)
        for frame_index, timestamp in enumerate(frame_times, start=1):
            output_path = frame_dir / f"{safe_name(project_id)}_video_{video_index:02d}_frame_{frame_index:02d}.jpg"
            extract_video_frame(raw_path, output_path, timestamp, max_size)
            assert_within_limit(output_path, max_size)
            prepared_images.append(output_path)

    return prepared_images


def classify_resource(resource: Resource) -> str | None:
    name = (resource.name or "").lower()
    path = urlparse(resource.url).path.lower()
    extension = Path(name or path).suffix
    if extension in IMAGE_EXTENSIONS:
        return "image"
    if extension in VIDEO_EXTENSIONS:
        return "video"

    content_type = ""
    if resource.meta:
        content_type = str(resource.meta.get("contentType") or resource.meta.get("mimeType") or "").lower()
    if content_type.startswith("image/"):
        return "image"
    if content_type.startswith("video/"):
        return "video"
    return None


def sample_evenly(items: list[Resource], count: int) -> list[Resource]:
    if len(items) <= count:
        return items
    if count == 1:
        return [items[len(items) // 2]]
    indexes = [round(index * (len(items) - 1) / (count - 1)) for index in range(count)]
    return [items[index] for index in indexes]


def download_resource(session: requests.Session, resource: Resource, directory: Path, index: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    parsed_name = Path(urlparse(resource.url).path).name
    extension = Path(resource.name or parsed_name).suffix or guess_extension(resource.url) or ".bin"
    output_path = directory / f"{index:03d}_{safe_name(Path(resource.name or parsed_name or 'resource').stem)}{extension}"

    with session.get(resource.url, stream=True, timeout=REQUEST_TIMEOUT) as response:
        response.raise_for_status()
        with output_path.open("wb") as output:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    output.write(chunk)
    return output_path


def guess_extension(url: str) -> str:
    extension = Path(urlparse(url).path).suffix
    if extension:
        return extension
    return mimetypes.guess_extension(mimetypes.guess_type(url)[0] or "") or ""


def resize_image(input_path: Path, output_path: Path, max_size: int) -> None:
    run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vf",
            scale_filter(max_size),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(output_path),
        ]
    )


def extract_video_frame(input_path: Path, output_path: Path, timestamp: float, max_size: int) -> None:
    run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{timestamp:.3f}",
            "-i",
            str(input_path),
            "-frames:v",
            "1",
            "-vf",
            scale_filter(max_size),
            "-q:v",
            "2",
            str(output_path),
        ]
    )


def scale_filter(max_size: int) -> str:
    # Keeps aspect ratio, never upscales, and guarantees both dimensions <= max_size.
    return (
        "scale="
        f"w='if(gte(iw,ih),min({max_size},iw),-2)':"
        f"h='if(gte(iw,ih),-2,min({max_size},ih))'"
    )


def run_ffmpeg(command: list[str]) -> None:
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip()[-1200:])


def uniform_video_times(video_path: Path, count: int) -> list[float]:
    duration = probe_duration(video_path)
    if duration <= 0:
        raise RuntimeError(f"Cannot read video duration: {video_path}")
    safe_end = max(0.0, duration - 0.04)
    if count == 1:
        return [safe_end / 2]
    return [min(safe_end, safe_end * index / (count - 1)) for index in range(count)]


def probe_duration(video_path: Path) -> float:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip())
    return float(completed.stdout.strip() or 0)


def assert_within_limit(image_path: Path, max_size: int) -> None:
    width, height = probe_image_size(image_path)
    if width > max_size or height > max_size:
        raise RuntimeError(f"{image_path} is {width}x{height}, expected <= {max_size}px")


def probe_image_size(image_path: Path) -> tuple[int, int]:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=s=x:p=0",
            str(image_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip())
    width, height = completed.stdout.strip().split("x", 1)
    return int(width), int(height)


def discover_workflow_input_field(session: requests.Session, workflow_base_url: str, api_key: str) -> str:
    try:
        response = session.get(
            api_url(workflow_base_url, "/v1/parameters"),
            headers=auth_headers(api_key),
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        parameters = response.json()
        field = find_file_input_field(parameters)
        if field:
            return field
    except Exception as exc:
        print(f"Could not auto-detect workflow input field: {exc}", file=sys.stderr)
    return "images"


def find_file_input_field(parameters: Any) -> str | None:
    forms = parameters.get("user_input_form", []) if isinstance(parameters, dict) else []
    for item in forms:
        if not isinstance(item, dict):
            continue
        for form_type, config in item.items():
            if not isinstance(config, dict):
                continue
            variable = config.get("variable")
            if variable and ("file" in form_type or config.get("type") in {"file", "file-list"}):
                return str(variable)
            label = str(config.get("label") or variable or "").lower()
            if variable and any(keyword in label for keyword in ("image", "images", "图片", "素材")):
                return str(variable)
    return None


def upload_workflow_file(
    session: requests.Session,
    workflow_base_url: str,
    api_key: str,
    image_path: Path,
    user: str,
) -> dict[str, Any]:
    with image_path.open("rb") as image_file:
        response = session.post(
            api_url(workflow_base_url, "/v1/files/upload"),
            headers=auth_headers(api_key, include_content_type=False),
            data={"user": user},
            files={"file": (image_path.name, image_file, "image/jpeg")},
            timeout=REQUEST_TIMEOUT,
        )
    response.raise_for_status()
    payload = response.json()
    upload_id = payload.get("id") or payload.get("file_id") or payload.get("upload_file_id")
    if not upload_id:
        raise RuntimeError(f"File upload response missing id: {payload}")
    return {"type": "image", "transfer_method": "local_file", "upload_file_id": upload_id}


def run_workflow(
    session: requests.Session,
    workflow_base_url: str,
    api_key: str,
    inputs: dict[str, Any],
    user: str,
) -> Any:
    response = session.post(
        api_url(workflow_base_url, "/v1/workflows/run"),
        headers=auth_headers(api_key),
        json={"inputs": inputs, "response_mode": "blocking", "user": user},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data", payload)
    return data.get("outputs", data) if isinstance(data, dict) else data


def api_url(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + path


def auth_headers(api_key: str, include_content_type: bool = True) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {api_key}"}
    if include_content_type:
        headers["Content-Type"] = "application/json"
    return headers


def write_results_html(
    output_dir: Path,
    frame_dir: Path,
    projects: list[PreparedProject],
    max_size: int,
) -> Path:
    html_path = output_dir / "results.html"
    rows = "\n".join(project_row(project, html_path.parent, max_size) for project in projects)
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CMS Workflow 结果</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 24px; color: #111827; background: #F9FAFB; }}
        h1 {{ margin: 0 0 8px; font-size: 24px; }}
        .meta {{ margin-bottom: 20px; color: #6B7280; }}
        table {{ width: 100%; border-collapse: collapse; background: #FFFFFF; border: 1px solid #E5E7EB; }}
        th, td {{ padding: 12px; border-bottom: 1px solid #E5E7EB; vertical-align: top; text-align: left; }}
        th {{ background: #F3F4F6; font-size: 13px; }}
        img {{ max-width: 180px; max-height: 180px; border-radius: 8px; border: 1px solid #E5E7EB; background: #FFFFFF; }}
        pre {{ white-space: pre-wrap; word-break: break-word; margin: 0; font-size: 12px; line-height: 1.5; }}
        .error {{ color: #B91C1C; }}
    </style>
</head>
<body>
    <h1>CMS Workflow 结果</h1>
    <div class="meta">所有抽帧/选图结果均保持比例并限制在 {max_size}px 以内。图片目录：{html.escape(str(frame_dir.relative_to(output_dir)))}</div>
    <table>
        <thead>
            <tr>
                <th>方案id</th>
                <th>抽帧后第一张图片</th>
                <th>workflow的结果</th>
            </tr>
        </thead>
        <tbody>
{rows}
        </tbody>
    </table>
</body>
</html>
"""
    html_path.write_text(html_doc, encoding="utf-8")
    return html_path


def project_row(project: PreparedProject, html_dir: Path, max_size: int) -> str:
    first_image_html = '<span class="error">无可用图片</span>'
    if project.first_image:
        relative_path = project.first_image.relative_to(html_dir)
        width, height = probe_image_size(project.first_image)
        first_image_html = (
            f'<img src="{html.escape(str(relative_path))}" '
            f'alt="{html.escape(project.project_id)} 第一张图片" '
            f'title="{width}x{height}, <= {max_size}px">'
        )

    if project.media_error:
        result_html = f'<pre class="error">media error: {html.escape(project.media_error)}</pre>'
    elif project.workflow_error:
        result_html = f'<pre class="error">workflow error: {html.escape(project.workflow_error)}</pre>'
    else:
        result_text = json.dumps(project.workflow_result, ensure_ascii=False, indent=2)
        result_html = f"<pre>{html.escape(result_text)}</pre>"

    return f"""            <tr>
                <td>{html.escape(project.project_id)}</td>
                <td>{first_image_html}</td>
                <td>{result_html}</td>
            </tr>"""


def parse_json_object(value: str, label: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{label} must be valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise SystemExit(f"{label} must be a JSON object")
    return parsed


def safe_name(value: str) -> str:
    safe = re.sub(r"[^0-9A-Za-z._\-\u4e00-\u9fa5]+", "_", value).strip("._")
    return safe or "unnamed"


if __name__ == "__main__":
    raise SystemExit(main())
