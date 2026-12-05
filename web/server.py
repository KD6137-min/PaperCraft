"""Small, stateless HTTP server for the school intranet edition.

Each request carries a complete project. The server never stores teacher work.
Qt painting runs in isolated worker processes, on each worker's main thread.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import math
import multiprocessing
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImageReader

from app.export.export_service import ExportBlocked, ExportWarningRequired, _check
from app.export.pdf_export import _verify
from web.layout import build_layout
from app.model.project import Project
from web.model import WebProject
from web.spec import WEB_SPEC_OVERRIDES, WEB_LEGACY_SPEC_VALUES
from app.model.template_spec import PaperSpec
from app.render.fonts import ensure_fonts
from app.render.qtapp import ensure_qt_app
from web.presentation import svg_previews, web_pdf_bytes

ASSETS = Path(__file__).with_name("static")
MAX_BODY = 16 * 1024 * 1024
MAX_IMAGE = 10 * 1024 * 1024
MAX_PAGES = 30
_QT_APP = None


def init_renderer(local_images=False) -> None:
    global _QT_APP
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _QT_APP = ensure_qt_app()
    ensure_fonts()
    QImageReader.setAllocationLimit(384 if local_images else 64)


class RequestError(ValueError):
    pass


def _check_tree(value, depth: int = 0) -> None:
    if depth > 12:
        raise RequestError("项目数据嵌套过深。")
    if isinstance(value, (int, float)) and (not math.isfinite(value) or abs(value) > 10_000_000):
        raise RequestError("项目包含无效数值。")
    if isinstance(value, dict):
        if len(value) > 250:
            raise RequestError("项目字段过多。")
        for child in value.values():
            _check_tree(child, depth + 1)
    elif isinstance(value, list):
        if len(value) > 1000:
            raise RequestError("项目列表过长。")
        for child in value:
            _check_tree(child, depth + 1)


def _validate_image(question, image_root=None) -> None:
    if not question.has_stem_image:
        return
    if image_root is not None and question.stem_image_data.startswith('local-image:'):
        from desktop.image_assets import asset_info
        info=asset_info(image_root,question.stem_image_data)
        question.stem_image_mime=info['mime']
        return
    try:
        raw = base64.b64decode(question.stem_image_data, validate=True)
    except (ValueError, UnicodeError) as exc:
        raise RequestError("题干图片数据损坏。") from exc
    if len(raw) > MAX_IMAGE:
        raise RequestError("单张题干图片不能超过 10 MB。")
    buffer = QBuffer()
    buffer.setData(raw)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer)
    image_format = bytes(reader.format()).decode("ascii", "ignore")
    if image_format not in ("png", "jpeg", "jpg", "webp"):
        raise RequestError("题干图片仅支持 PNG、JPEG 和 WebP。")
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 16_000_000:
        raise RequestError("题干图片不能超过 1600 万像素。")
    if reader.read().isNull():
        raise RequestError("题干图片无法解码，请重新上传。")
    question.stem_image_mime = "image/jpeg" if image_format in ("jpg", "jpeg") else f"image/{image_format}"


def parse_project(data: object, image_root=None) -> Project:
    if not isinstance(data, dict):
        raise RequestError("项目数据必须是 JSON 对象。")
    _check_tree(data)
    for field in ("student_id", "layout_options", "paper_spec"):
        if data.get(field) is not None and not isinstance(data[field], dict):
            raise RequestError(f"{field} 必须是对象。")
    # These are the dimensions editable in the desktop UI. Protocol constants
    # are fixed for the online edition so malformed files cannot alter loops.
    spec_data = data.get("paper_spec") or {}
    defaults = PaperSpec().to_dict()
    for field, value in spec_data.items():
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise RequestError("纸张参数必须是有限数值。")
        allowed = (defaults.get(field), WEB_SPEC_OVERRIDES.get(field, defaults.get(field)),
                   *WEB_LEGACY_SPEC_VALUES.get(field, ()))
        if field not in ("width_mm", "height_mm", "seal_width_mm") and value not in allowed:
            raise RequestError(f"在线版暂不支持修改版式协议参数：{field}")
    sections = data.get("objective_sections", [])
    if not isinstance(sections, list) or len(sections) > 3 or any(not isinstance(s, dict) for s in sections):
        raise RequestError("客观题分组格式有误。")
    for section in sections:
        if not isinstance(section.get("question_ids", []), list):
            raise RequestError("客观题题号格式有误。")
        labels = section.get("option_labels") or []
        if not isinstance(labels, list) or len(labels) > 8 or any(not isinstance(v, str) or len(v) > 8 for v in labels):
            raise RequestError("客观题最多支持 8 个选项，每个标签最多 8 个字。")
    questions = data.get("subjective_questions", [])
    if not isinstance(questions, list) or len(questions) > 200:
        raise RequestError("主观题数量不能超过 200。")
    for item in questions:
        if not isinstance(item, dict):
            raise RequestError("题目格式有误。")
        continuation = item.get("web_continuation")
        if continuation is not None:
            if not isinstance(continuation, dict):
                raise RequestError("续答区设置格式有误。")
            for key in ("primary_height_mm", "continuation_height_mm"):
                value = continuation.get(key)
                minimum = 14 if key == "primary_height_mm" else 16
                if value is not None and (not isinstance(value, (int, float)) or
                                          not math.isfinite(value) or not minimum <= value <= 230):
                    raise RequestError(f"答题区高度须为 {minimum} 至 230 mm。")
            if "pin_to_bottom" in continuation and not isinstance(continuation["pin_to_bottom"], bool):
                raise RequestError("续答区贴底设置格式有误。")
        if "web_fixed_height" in item and not isinstance(item["web_fixed_height"], bool):
            raise RequestError("题高固定设置格式有误。")
        if "web_end_at_primary" in item and not isinstance(item["web_end_at_primary"], bool):
            raise RequestError("题目结束位置格式有误。")
        base_height = item.get("web_placement_base_height_mm")
        if base_height is not None and (not isinstance(base_height, (int, float)) or
                not math.isfinite(base_height) or not 0 < base_height <= 1200):
            raise RequestError("题目原始高度格式有误。")
        if "web_no_auto_extend" in item and not isinstance(item["web_no_auto_extend"], bool):
            raise RequestError("自动延伸设置格式有误。")
        gap = item.get("web_start_gap_mm")
        if gap is not None and (not isinstance(gap, (int, float)) or not math.isfinite(gap)
                                or not 0 <= gap <= 200):
            raise RequestError("题目上沿间距须为 0 至 200 mm。")
        stem = item.get("stem_image") or {}
        if not isinstance(stem, dict):
            raise RequestError("题干图片格式有误。")
        if stem.get("rect") is not None and (not isinstance(stem["rect"], list) or len(stem["rect"]) != 4):
            raise RequestError("题干图片位置必须包含四个数值。")
        if stem.get("rect") is not None and any(not isinstance(v, (int, float)) for v in stem["rect"]):
            raise RequestError("题干图片位置必须是有限数值。")
        if isinstance(stem, dict) and len(str(stem.get("data", ""))) > MAX_IMAGE * 4 // 3 + 16:
            raise RequestError("单张题干图片不能超过 10 MB。")
        if item.get("slot_page") is not None and not 1 <= int(item["slot_page"]) <= MAX_PAGES:
            raise RequestError("题目所在页须为 1 至 30 页。")
    from web.tiling import validate_tiling
    validate_tiling(data.get("web_tiling"))
    project = WebProject.from_dict(data)
    if project.objective_count > 500:
        raise RequestError("客观题数量不能超过 500。")
    ids = [qid for s in project.objective_sections for qid in s.question_ids] + [q.id for q in project.subjective_questions]
    if len(ids) != len(set(ids)) or any(not qid or len(qid) > 100 for qid in ids):
        raise RequestError("题目编号重复或无效。")
    for field in ("school_name", "course_name", "class_names"):
        if len(getattr(project, field)) > 200:
            raise RequestError("学校、课程或班级名称过长。")
    if project.variant not in ("A", "B") or not 1 <= project.exam_duration_min <= 1440:
        raise RequestError("卷型或考试时长无效。")
    if not 0 <= project.target_total_score <= 10000:
        raise RequestError("目标总分须为 0 至 10000。")
    if any(not 0 <= s.score_per_question <= 1000 for s in project.objective_sections):
        raise RequestError("客观题分值须为 0 至 1000。")
    for question in project.subjective_questions:
        if not 0 <= question.score <= 1000 or not 0 < question.height_mm <= 1200 or len(question.hint) > 500:
            raise RequestError("题目分值、题高或提示长度超出范围。")
        _validate_image(question,image_root)
    return project


def get_layout(project: Project):
    layout = build_layout(project)
    if getattr(project, "web_tiling", None) is not None and layout.errors:
        raise RequestError("；".join(issue.message for issue in layout.errors[:3]))
    if layout.page_count > MAX_PAGES:
        raise RequestError("答题卡超过 30 页，请减少题目或题高。")
    return layout


def render_project(data: object, image_root=None) -> dict:
    project = parse_project(data,image_root)
    layout = get_layout(project)
    # The browser paints image overlays, allowing smooth dragging without a
    # server round trip. Export still uses the original project and images.
    preview_project = project.clone()
    for question in preview_project.subjective_questions:
        question.stem_image_data = ""
    preview_layout = replace(layout, project=preview_project)
    previews = svg_previews(preview_layout)
    return {
        "project": project.to_dict(),
        "summary": layout.to_summary_dict(),
        "pages": [
            {
                "layout": page.to_dict(),
                "image": "data:image/svg+xml;base64," + base64.b64encode(preview).decode("ascii"),
            }
            for page, preview in zip(layout.pages, previews)
        ],
    }


def export_project_pdf(data: object, allow_warnings: bool, image_root=None) -> bytes:
    project = parse_project(data,image_root)
    layout = get_layout(project)
    if image_root is not None:
        from desktop.image_assets import asset_paths
        for question in layout.project.subjective_questions:
            if question.stem_image_data.startswith('local-image:'):
                question._stem_image_path=str(asset_paths(image_root,question.stem_image_data)[0])
    _check(layout, allow_warnings)
    try:
        with tempfile.TemporaryDirectory(prefix="jypaper-web-") as folder:
            target = Path(folder) / "paper.pdf"
            target.write_bytes(web_pdf_bytes(layout))
            _verify(target, layout)
            return target.read_bytes()
    finally:
        from app.render.draw_page import _STEM_CACHE
        _STEM_CACHE.clear()


def process_request(path: str, payload: object, allow_warnings: bool = False, image_root=None) -> tuple[int, object]:
    """Return plain data across process boundaries, including validation errors."""
    try:
        return 200, render_project(payload,image_root) if path == "/api/render" else export_project_pdf(payload, allow_warnings,image_root)
    except ExportBlocked as exc:
        return 422, {"error": str(exc), "issues": [i.to_dict() for i in exc.issues]}
    except ExportWarningRequired as exc:
        return 409, {"error": str(exc), "issues": [i.to_dict() for i in exc.issues]}
    except (ValueError, TypeError, ArithmeticError, KeyError, AttributeError) as exc:
        return 400, {"error": f"项目数据无效：{exc}"}


from web.assets import ASSET_NAMES, bundle_id, index_html, version_info


class Handler(BaseHTTPRequestHandler):
    server_version = "JYPaperWeb/1.0"

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(20)

    def _send(self, status: int, body: bytes, content_type: str, filename: str | None = None, cache_control: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_HEAD(self) -> None:
        if urlsplit(self.path).path == "/downloads/answer-card-windows.exe":
            from web.downloads import send_installer
            send_installer(self, head=True)
        elif urlsplit(self.path).path == "/downloads/answer-card-macos-arm64.zip":
            from web.downloads import send_macos_package
            send_macos_package(self, head=True)
        else:
            self.send_error(404)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/downloads/answer-card-windows.exe":
            from web.downloads import send_installer
            send_installer(self)
            return
        if path == "/downloads/answer-card-macos-arm64.zip":
            from web.downloads import send_macos_package
            send_macos_package(self)
            return
        if path == "/health":
            self._json(200, {"status": "ok"})
            return
        if path == "/version.json":
            self._send(200, json.dumps(version_info()).encode(), "application/json", cache_control="no-cache")
            return
        if path in ("/", "/index.html"):
            self._send(200, index_html(), "text/html; charset=utf-8", cache_control="no-cache")
            return
        if path.startswith("/assets/"):
            parts = path.split("/")
            if len(parts) != 4 or parts[2] != bundle_id() or parts[3] not in ASSET_NAMES:
                self.send_error(404)
                return
            name = parts[3]
            media = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
            self._send(200, (ASSETS / name).read_bytes(), media[Path(name).suffix], cache_control="public, max-age=31536000, immutable")
            return
        if path == "/api/default":
            self._json(200, {"project": WebProject.default().to_dict()})
            return
        names = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/drafts.js": "drafts.js", "/updates.js": "updates.js", "/api-path.js": "api-path.js", "/editor-core.js": "editor-core.js", "/tiled-editor.js": "tiled-editor.js", "/fill-editor.js": "fill-editor.js", "/style.css": "style.css", "/favicon.svg": "favicon.svg"}
        names.update({"/" + name: name for name in ASSET_NAMES})
        name = names.get(path)
        if name is None:
            self.send_error(404)
            return
        media = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
        self._send(200, (ASSETS / name).read_bytes(), media[Path(name).suffix])

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path not in ("/api/render", "/api/pdf"):
            # Drain bounded request bodies before closing: unread bytes can turn
            # a deliberate 404 into a TCP reset on Windows.
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if 0 < length <= MAX_BODY:
                    self.rfile.read(length)
            except (ValueError, TimeoutError):
                pass
            self.send_error(404)
            return
        if not self.server.render_slots.acquire(blocking=False):
            self._json(503, {"error": "当前生成任务较多，请稍后重试。"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise RequestError("请求大小超过 16 MB。")
            payload = json.loads(self.rfile.read(length))
            status, result = self.server.renderer.submit(process_request, path, payload, self.headers.get("X-Allow-Warnings") == "1", self.server.image_root).result()
            if isinstance(result, bytes):
                self._send(status, result, "application/pdf", "paper.pdf")
            else:
                self._json(status, result)
        except (ValueError, TypeError, RecursionError) as exc:
            self._json(400, {"error": str(exc)})
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            logging.exception("Web request failed")
            self._json(500, {"error": "服务器处理失败，请检查项目数据或联系管理员。"})
        finally:
            self.server.render_slots.release()


def create_server(host: str, port: int, workers: int = 2, *, handler_class=Handler, app_installer=None, macos_package=None, image_root=None) -> ThreadingHTTPServer:
    from web.downloads import installer_path,macos_package_path
    package = installer_path(app_installer)
    mac_package = macos_package_path(macos_package)
    server = ThreadingHTTPServer((host, port), handler_class)
    server.app_installer = package
    server.macos_package = mac_package
    server.image_root = str(image_root) if image_root is not None else None
    server.renderer = ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"), initializer=init_renderer, initargs=(image_root is not None,))
    server.render_slots = BoundedSemaphore(workers * 2)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="答题卡生成器在线版")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--app-installer", type=Path, help="本地下载按钮使用的 Windows 安装包；云端可由静态网关提供同路径文件")
    parser.add_argument("--macos-package", type=Path, help="本地下载按钮使用的 macOS arm64 ZIP")
    args = parser.parse_args()
    server = create_server(args.host, args.port, args.workers, app_installer=args.app_installer,macos_package=args.macos_package)
    print(f"JYPaper web: http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.renderer.shutdown(wait=True, cancel_futures=True)


if __name__ == "__main__":
    main()
