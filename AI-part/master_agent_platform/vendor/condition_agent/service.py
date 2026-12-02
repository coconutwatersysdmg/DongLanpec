# -*- coding: utf-8 -*-
"""条件输入 Agent 的 HTTP 接口层（api.py 的薄包装）。

【为什么需要这一层】
    api.py 解决了"不依赖界面"，但仍然要在同一个 Python 进程里 import 才能调。
    别的模块跨语言、跨机器、或者只想用 Postman 打一下时，需要一个 HTTP 入口。
    本文件只做三件事：
        1) 把 HTTP 请求翻译成 api.py 的入参
        2) 把 HTTP 状态码与 api 的 status 字段对齐（见下表）
        3) 兜住所有异常，永远返回 JSON —— 绝不把 Flask 的 HTML 错误页丢给调用方

【契约：HTTP 状态码 ↔ code 字段】
    | 场景                      | HTTP | code               | status |
    |---------------------------|------|--------------------|--------|
    | 成功                      | 200  | ok                 | ok     |
    | 请求体不是 JSON 对象      | 400  | bad_request        | error  |
    | 字段缺失 / 类型不对       | 400  | invalid_field      | error  |
    | 路径后缀不是 .pdf         | 400  | not_a_pdf          | error  |
    | 路径不在允许的根目录下    | 403  | path_not_allowed   | error  |
    | PDF 文件不存在            | 404  | file_not_found     | error  |
    | 产品目录不存在            | 404  | dir_not_found      | error  |
    | 接口路径本身不存在        | 404  | not_found          | error  |
    | 方法不允许                | 405  | method_not_allowed | error  |
    | 请求体过大                | 413  | payload_too_large  | error  |
    | PDF 可读但解析/抽取失败   | 422  | extract_failed     | error  |
    | 未预期异常                | 500  | internal_error     | error  |

    为什么 422 而不是 400：请求本身合法（文件在、格式对），是内容处理不了。
    调用方据此能分清"该找甲方要一份能打开的 PDF"和"我参数写错了"。
    这两种情况混成一个码，排查时就只能去翻服务端日志。

【安全边界】
    - 默认只监听 127.0.0.1，不对外暴露
    - 设 CONDITION_AGENT_ALLOWED_ROOTS 可限定只允许访问哪些目录（os.pathsep 分隔）；
      不设则不限制（本机单人使用）。真实部署必须设，否则等于开放任意文件读取。
    - 异常栈默认不回传（会泄露本机路径），要排查时设 CONDITION_AGENT_DEBUG=1
    - 这是 Flask 开发服务器，仅供本机/内网联调用；对外发布请换 waitress / gunicorn

【跑起来】
    python service.py                 # 默认 127.0.0.1:8765
    python service.py --port 9000
    环境变量：CONDITION_AGENT_HOST / CONDITION_AGENT_PORT / CONDITION_AGENT_DEBUG
"""
import argparse
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

import api
import config

VERSION = "1.0.0"

# 请求体上限：本接口只收一个路径，1MB 已经非常宽松
MAX_BODY_BYTES = 1 * 1024 * 1024

# Werkzeug 内置异常的兜底文案（我们自己的业务 404 不经过这里）
_HTTP_FALLBACK = {
    404: ("not_found", "接口路径不存在"),
    405: ("method_not_allowed", "HTTP 方法不被支持"),
    413: ("payload_too_large", "请求体超过 %d 字节" % MAX_BODY_BYTES),
}


# ------------------------------------------------------------------
# 响应封装
# ------------------------------------------------------------------

def _ok(payload=None, started=None):
    """成功响应：status/code 固定，业务字段平铺在顶层。

    api.py 返回什么字段，HTTP 就返回什么字段 —— 不做二次包装，
    这样调用方看 INTERFACE.md 就能对，测试也只需要断言一套契约。
    """
    body = {"status": "ok", "code": "ok"}
    if started is not None:
        body["elapsed_ms"] = _elapsed(started)
    if payload:
        body.update(payload)
    return jsonify(body), 200


def _fail(code, message, http_status, field=None, started=None, detail=""):
    """失败响应：一定带 status=error + code + 可读的 error 说明。"""
    body = {"status": "error", "code": code, "error": message}
    if field:
        body["field"] = field
    if started is not None:
        body["elapsed_ms"] = _elapsed(started)
    if detail and _debug():
        body["traceback"] = detail
    return jsonify(body), http_status


def _elapsed(started):
    return int((time.time() - started) * 1000)


def _debug():
    return (os.environ.get("CONDITION_AGENT_DEBUG") or "").strip() not in ("", "0", "false")


# ------------------------------------------------------------------
# 路径安全
# ------------------------------------------------------------------

def _allowed_roots():
    raw = os.environ.get("CONDITION_AGENT_ALLOWED_ROOTS") or ""
    return [os.path.realpath(p) for p in raw.split(os.pathsep) if p.strip()]


def _under_roots(path):
    """未配置根目录时不限制；配了就必须落在某个根目录下（防任意文件读取）。"""
    roots = _allowed_roots()
    if not roots:
        return True
    real = os.path.realpath(path)
    for root in roots:
        try:
            if os.path.commonpath([real, root]) == root:
                return True
        except ValueError:
            # Windows 下不同盘符无法比较，直接判否
            continue
    return False


# ------------------------------------------------------------------
# 应用
# ------------------------------------------------------------------

def create_app():
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    app.json.ensure_ascii = False      # 中文不转 \uXXXX，抓包和报告里能直接读
    app.json.sort_keys = False         # 保持字段顺序，diff 报告时更稳

    # ---------------- 请求日志 ----------------
    @app.before_request
    def _mark_start():
        g.started = time.time()

    @app.after_request
    def _log(resp):
        started = getattr(g, "started", None)
        cost = _elapsed(started) if started else -1
        print("[service] %s %s -> %d (%dms)"
              % (request.method, request.full_path.rstrip("?"),
                 resp.status_code, cost), flush=True)
        resp.headers["X-Elapsed-Ms"] = str(cost)
        return resp

    # ---------------- 健康检查 ----------------
    @app.get("/health")
    def health():
        """就绪探针。测试脚本靠它判断服务起没起，别用 sleep 硬等。"""
        llm = config.llm_enabled()
        return _ok({
            "version": VERSION,
            "engine": "llm" if llm else "rules",
            "provider": config.LLM_LABEL if llm else "",
            "product_dir": config.PRODUCT_DIR,
            "roots_restricted": bool(_allowed_roots()),
            "max_body_bytes": MAX_BODY_BYTES,
        }, started=g.started)

    # ---------------- 产品清单 ----------------
    @app.get("/api/products")
    def products():
        """扫产品目录。

        dir 不传就用 config.PRODUCT_DIR；显式传了但目录不存在 → 404，
        因为那是调用方的错误。默认目录不存在只返回空清单（200），
        否则新机器上第一次调就报错，很烦。
        """
        raw = (request.args.get("dir") or "").strip()
        target = raw or config.PRODUCT_DIR

        if raw and not os.path.isdir(target):
            return _fail("dir_not_found", "产品目录不存在：%s" % raw, 404,
                         field="dir", started=g.started)
        if not _under_roots(target):
            return _fail("path_not_allowed", "目录不在允许访问的范围内", 403,
                         field="dir", started=g.started)

        items = api.list_products(target)
        return _ok({"dir": target,
                    "dir_exists": os.path.isdir(target),
                    "count": len(items),
                    "items": items}, started=g.started)

    # ---------------- 核心接口 ----------------
    @app.post("/api/condition-agent")
    def condition_agent():
        """单本产品 PDF → 五张表数据。

        请求体（JSON 对象）：
            pdf_path       必填，.pdf 路径
            equipment_tag  选填，位号（一本 PDF 含多台时用来挑）
            design_stage   选填，"方案设计" 时不显示涂漆页签
            save_record    选填 bool，默认 false；true 才在本机写 records.jsonl
        """
        payload, err = _read_json()
        if err:
            return _fail("bad_request", err, 400, started=g.started)

        # --- 逐字段校验：先全部查完再报，避免"改一个错又冒一个"地来回试 ---
        pdf_path = payload.get("pdf_path")
        if not isinstance(pdf_path, str) or not pdf_path.strip():
            return _fail("invalid_field", "pdf_path 必填，且必须是非空字符串", 400,
                         field="pdf_path", started=g.started)
        pdf_path = pdf_path.strip()

        for key in ("equipment_tag", "design_stage"):
            if payload.get(key) is not None and not isinstance(payload[key], str):
                return _fail("invalid_field", "%s 必须是字符串或 null" % key, 400,
                             field=key, started=g.started)

        save_record = payload.get("save_record", False)
        if not isinstance(save_record, bool):
            return _fail("invalid_field", "save_record 必须是布尔值", 400,
                         field="save_record", started=g.started)

        if not pdf_path.lower().endswith(".pdf"):
            return _fail("not_a_pdf", "pdf_path 必须指向 .pdf 文件：%s" % pdf_path, 400,
                         field="pdf_path", started=g.started)
        if not _under_roots(pdf_path):
            return _fail("path_not_allowed", "路径不在允许访问的范围内", 403,
                         field="pdf_path", started=g.started)
        if not os.path.isfile(pdf_path):
            return _fail("file_not_found", "PDF 不存在：%s" % pdf_path, 404,
                         field="pdf_path", started=g.started)

        try:
            res = api.run_condition_agent(
                pdf_path,
                equipment_tag=(payload.get("equipment_tag") or None),
                save_record=save_record,
                design_stage=(payload.get("design_stage") or None),
            )
        except Exception as exc:                     # api 层声称不抛，兜一层
            return _fail("internal_error", "服务内部异常：%s: %s"
                         % (type(exc).__name__, exc), 500,
                         started=g.started, detail=traceback.format_exc())

        if res.get("status") != "ok":
            # 文件能打开、参数也合法，是内容处理不了 → 422
            return _fail("extract_failed", res.get("error") or "抽取失败", 422,
                         started=g.started, detail=res.get("traceback", ""))

        return _ok(res, started=g.started)

    # ---------------- 异常统一收口 ----------------
    @app.errorhandler(HTTPException)
    def _http_error(err):
        code, msg = _HTTP_FALLBACK.get(err.code, ("http_%d" % err.code,
                                                  err.description or "请求失败"))
        return _fail(code, msg, err.code, started=getattr(g, "started", None))

    @app.errorhandler(Exception)
    def _internal_error(err):
        return _fail("internal_error", "服务内部异常：%s: %s" % (type(err).__name__, err),
                     500, started=getattr(g, "started", None),
                     detail=traceback.format_exc())

    return app


def _read_json():
    """读请求体 → (dict, 错误说明)。三条硬约束：不能空、不能是坏 JSON、必须是对象。"""
    if not request.get_data():
        return None, "请求体为空，需要 JSON 对象，例如 {\"pdf_path\": \"D:/x.pdf\"}"
    try:
        data = request.get_json(force=True, silent=False)
    except Exception:
        # 不回传 Werkzeug 原文：那是给浏览器看的，对调用方没有信息量
        return None, "请求体不是合法 JSON（解析失败），请检查引号、逗号是否配对"
    if not isinstance(data, dict):
        return None, "请求体必须是 JSON 对象，实际是 %s" % type(data).__name__
    return data, ""


def main(argv=None):
    parser = argparse.ArgumentParser(description="条件输入 Agent HTTP 接口")
    parser.add_argument("--host", default=os.environ.get("CONDITION_AGENT_HOST", "127.0.0.1"),
                        help="监听地址，默认 127.0.0.1（只本机可访问）")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("CONDITION_AGENT_PORT", "8765")),
                        help="监听端口，默认 8765")
    args = parser.parse_args(argv)

    app = create_app()
    print("[service] condition_agent %s" % VERSION, flush=True)
    print("[service] http://%s:%d  engine=%s  product_dir=%s"
          % (args.host, args.port,
             "llm" if config.llm_enabled() else "rules", config.PRODUCT_DIR), flush=True)
    print("[service] 健康检查 GET /health，按 Ctrl+C 停止", flush=True)
    app.run(host=args.host, port=args.port, threaded=True,
            debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
