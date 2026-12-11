"""Skills Hub sidebar plugin (`data-view="skills"`).

Three-Domain Client-Side Skill Architecture:
- `official` (`skills/official/*-official/`): Official recommended strategies, data analysis skills, and tool skills.
- `user` (`skills/user/*-user/`): User-created, imported, or Copy-on-Write forked skills (stored strictly on this machine).
- `infra` (`skills/infra/*-infra/`): Internal runtime & CLI/Agent infrastructure skills (hidden from Skills UI).
"""

from __future__ import annotations

from http import HTTPStatus
from urllib.parse import unquote

from app.plugin_kernel import PluginContext, RAW_RESPONSE_SENT, RequestContext


def register(ctx: PluginContext) -> None:
    def _start() -> None:
        from app import skill_graph
        skill_graph.start_background_warmup()

    ctx.on_start(_start)

    def get_local_skills(req: RequestContext):
        from app import skill_catalogue
        try:
            name = req.q_str("name", "").strip()
            if name:
                return skill_catalogue.read_skill(
                    name,
                    subskill=req.query.get("subskill", [None])[0],
                    level=req.query.get("level", [None])[0],
                )
            return skill_catalogue.list_skills()
        except OSError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def get_remote_skills(req: RequestContext):
        from app import data_backend_client as data_backend
        try:
            return data_backend.skills(
                req.q_str("q", ""),
                req.q_str("category", ""),
                req.q_str("cursor", ""),
                req.q_str("mode", "exact"),
            )
        except data_backend.BackendError as exc:
            return {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE

    def get_remote_skill_detail(req: RequestContext):
        from app import data_backend_client as data_backend, skill_graph
        ident = unquote(req.path.split("/api/remote-skills/", 1)[1])
        try:
            rec = data_backend.skill(ident)
            if isinstance(rec, dict):
                rec = {**rec, "graph_bundle": skill_graph.build_provider_skill_graph(rec)}
            return rec
        except data_backend.BackendError as exc:
            return {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE

    def post_remote_skill_update(_req: RequestContext):
        return {
            "error": "官方推荐 Skill 为只读；修改内容后保存将自动生成本地副本，仅保存在本机",
        }, HTTPStatus.FORBIDDEN

    def post_distill_community(req: RequestContext):
        from app.skill_backtest import distill_community_post_skill
        return distill_community_post_skill(req.payload)

    # ---- My Skills (local only) ----
    def _local(fn):
        def wrapped(req: RequestContext):
            try:
                return fn(req)
            except ValueError as exc:
                return {"error": str(exc)}, HTTPStatus.BAD_REQUEST
            except OSError as exc:
                return {"error": f"本机 Skill 读写失败：{exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR
        return wrapped

    def get_my_skills(req: RequestContext):
        from app import local_skills
        name = req.q_str("name", "").strip()
        return local_skills.read_local_skill(name) if name else local_skills.list_local_skills()

    def post_my_skill_create(req: RequestContext):
        from app import local_skills
        return local_skills.create_local_skill(req.payload)

    def post_my_skill_update(req: RequestContext):
        from app import local_skills
        return local_skills.update_local_skill(str(req.payload.get("name") or ""), req.payload)

    def post_my_skill_import(req: RequestContext):
        from app import local_skills
        return local_skills.import_local_skill(req.payload)

    def post_my_skill_delete(req: RequestContext):
        from app import local_skills
        return local_skills.delete_local_skill(str(req.payload.get("name") or ""))

    def post_my_skill_copy_provider(req: RequestContext):
        from app import data_backend_client as data_backend
        from app import local_skills
        rid = str(req.payload.get("record_id") or "").strip()
        if not rid:
            raise ValueError("缺少数据提供方 Skill 标识")
        try:
            record = data_backend.skill(rid)
        except data_backend.BackendError as exc:
            return {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE
        return local_skills.copy_provider_skill(record)

    def post_my_skill_backtest(req: RequestContext):
        from app import local_skills
        return local_skills.one_click_backtest(
            str(req.payload.get("name") or ""),
            str(req.payload.get("skill_category") or ""),
        )

    def get_skills_catalog(req: RequestContext):
        from app import skill_graph
        inc_init = req.q_str("include_initial", "").strip().lower() in ("1", "true", "yes")
        force = req.q_str("force", "").strip().lower() in ("1", "true", "yes")
        return skill_graph.list_unified_skills(
            category=req.q_str("category", ""),
            query=req.q_str("q", ""),
            domain=req.q_str("domain", ""),
            include_initial=inc_init,
            selected_uid=req.q_str("selected_uid", ""),
            force=force,
        )

    def get_skill_graph_endpoint(req: RequestContext):
        from app import skill_graph
        uid = req.q_str("uid", "") or req.q_str("id", "") or req.q_str("name", "")
        return skill_graph.get_skill_graph(uid)

    def get_skill_node_file(req: RequestContext):
        from app import skill_graph
        uid = req.q_str("uid", "") or req.q_str("id", "") or req.q_str("name", "")
        path = req.q_str("path", "")
        return skill_graph.read_node_file(uid, path)

    def post_skill_node_file_save(req: RequestContext):
        from app import skill_graph
        uid = str(req.payload.get("uid") or req.payload.get("id") or req.payload.get("name") or "")
        path = str(req.payload.get("path") or "")
        content = str(req.payload.get("content") or "")
        create_new = bool(req.payload.get("create"))
        return skill_graph.save_node_file(uid, path, content, create_if_missing=create_new)

    def post_skill_fork_user(req: RequestContext):
        from app import skill_graph
        uid = str(req.payload.get("uid") or req.payload.get("id") or req.payload.get("name") or "")
        return skill_graph.fork_skill_to_user(uid)

    def post_skill_tags(req: RequestContext):
        from app import skill_graph
        uid = str(req.payload.get("uid") or req.payload.get("id") or req.payload.get("name") or "")
        category = str(req.payload.get("category") or "")
        topic_tag = (
            req.payload.get("topic_tag")
            if "topic_tag" in req.payload
            else (req.payload.get("tag") if "tag" in req.payload else req.payload.get("tags", ""))
        )
        topic_tag_en = str(
            req.payload.get("topic_tag_en")
            if "topic_tag_en" in req.payload
            else req.payload.get("tag_en", "")
        )
        return skill_graph.update_skill_tags(
            uid,
            category=category,
            topic_tag=topic_tag,
            topic_tag_en=topic_tag_en,
        )

    def get_skill_visualize(req: RequestContext):
        from app import skill_visualizer
        target = (
            req.q_str("target", "")
            or req.q_str("path", "")
            or req.q_str("uid", "")
            or req.q_str("id", "")
            or req.q_str("name", "")
        ).strip()
        return skill_visualizer.visualize_skill(target, write_svg=True)

    def post_skill_visualize(req: RequestContext):
        from app import skill_visualizer
        target = str(
            req.payload.get("target")
            or req.payload.get("path")
            or req.payload.get("uid")
            or req.payload.get("id")
            or req.payload.get("name")
            or ""
        ).strip()
        return skill_visualizer.visualize_skill(target, write_svg=True)

    def get_skill_graph_svg(req: RequestContext):
        from app import skill_visualizer
        target = (
            req.q_str("target", "")
            or req.q_str("path", "")
            or req.q_str("uid", "")
            or req.q_str("id", "")
            or req.q_str("name", "")
        ).strip()
        svg_bytes, meta = skill_visualizer.render_skill_svg_bytes(target)
        if svg_bytes is None:
            status = HTTPStatus.UNPROCESSABLE_ENTITY if meta.get("is_skill") else HTTPStatus.NOT_FOUND
            return {
                "ok": False,
                "is_skill": bool(meta.get("is_skill")),
                "is_heterogeneous": False,
                "should_render": False,
                "error": meta.get("error") or "单文件扁平 SKILL.md 非异构结构，无需生成 SVG 拓扑图",
            }, status
        h = req.handler
        h.send_response(HTTPStatus.OK)
        h.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        h.send_header("Content-Length", str(len(svg_bytes)))
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        h.wfile.write(svg_bytes)
        return RAW_RESPONSE_SENT

    def get_tutorial(req: RequestContext):
        from app import tutorial_service
        action = req.q_str("action", "").strip()
        chapter = req.q_str("chapter", "") or req.q_str("id", "")
        query = req.q_str("q", "") or req.q_str("query", "")
        if not action:
            action = "search" if query else ("show" if chapter else "list")
        limit = int(req.q_str("limit", "8") or "8")
        return tutorial_service.dispatch_tutorial_action(action, chapter=chapter, query=query, limit=limit)

    def post_tutorial(req: RequestContext):
        from app import tutorial_service
        action = str(req.payload.get("action") or "").strip()
        chapter = str(req.payload.get("chapter") or req.payload.get("id") or "")
        query = str(req.payload.get("q") or req.payload.get("query") or "")
        if not action:
            action = "search" if query else ("show" if chapter else "list")
        limit = int(req.payload.get("limit") or 8)
        return tutorial_service.dispatch_tutorial_action(action, chapter=chapter, query=query, limit=limit)

    ctx.get("/api/local-skills", get_local_skills, sub_unit="local_skills")
    ctx.get("/api/remote-skills", get_remote_skills, sub_unit="remote_skills")
    ctx.get_prefix("/api/remote-skills/", get_remote_skill_detail, sub_unit="remote_skills")
    ctx.post_prefix("/api/remote-skills/", post_remote_skill_update, sub_unit="remote_skills")
    ctx.post("/api/skill-backtest/distill-community", post_distill_community, sub_unit="skill_distiller")

    ctx.get("/api/skills/catalog", _local(get_skills_catalog), sub_unit="my_skills")
    ctx.get("/api/skills/graph", _local(get_skill_graph_endpoint), sub_unit="my_skills")
    ctx.get("/api/skills/node-file", _local(get_skill_node_file), sub_unit="my_skills")
    ctx.post("/api/skills/node-file/save", _local(post_skill_node_file_save), sub_unit="my_skills")
    ctx.post("/api/skills/tags", _local(post_skill_tags), sub_unit="my_skills")
    ctx.post("/api/skills/fork-user", _local(post_skill_fork_user), sub_unit="my_skills")
    ctx.post("/api/skills/fork-private", _local(post_skill_fork_user), sub_unit="my_skills")

    ctx.get("/api/my-skills", _local(get_my_skills), sub_unit="my_skills")
    ctx.post("/api/my-skills/create", _local(post_my_skill_create), sub_unit="my_skills")
    ctx.post("/api/my-skills/update", _local(post_my_skill_update), sub_unit="my_skills")
    ctx.post("/api/my-skills/import", _local(post_my_skill_import), sub_unit="my_skills")
    ctx.post("/api/my-skills/delete", _local(post_my_skill_delete), sub_unit="my_skills")
    ctx.post("/api/my-skills/copy-provider", _local(post_my_skill_copy_provider), sub_unit="my_skills")
    ctx.post("/api/my-skills/backtest", _local(post_my_skill_backtest), sub_unit="skill_distiller")

    ctx.get("/api/skills/visualize", _local(get_skill_visualize), sub_unit="local_skills")
    ctx.post("/api/skills/visualize", _local(post_skill_visualize), sub_unit="local_skills")
    ctx.get("/api/skills/graph.svg", _local(get_skill_graph_svg), sub_unit="local_skills")
    ctx.get("/api/tutorial", _local(get_tutorial), sub_unit="local_skills")
    ctx.post("/api/tutorial", _local(post_tutorial), sub_unit="local_skills")
