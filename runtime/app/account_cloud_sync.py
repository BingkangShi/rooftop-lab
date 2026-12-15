# -*- coding: utf-8 -*-
"""Per-Account Cross-Device & Cross-Agent-App Cloud Sync (Windows Client / Agent Plugin).

Syncs strictly the 3 account-scoped user categories with RoofTop Data Backend
(`/v1/account/sync`), so logging into the same account across different hardware
devices or different Agent Apps (DSH / Antigravity / Codex / WorkBuddy / Hermes)
stays seamlessly synchronized:
  1. Active auto-watch strategies (`user_watch_strategies`) & archive logs (`user_strategy_history_logs`).
  2. Collected official market strategies & factors (`origin == 'market_collected'`).
  3. User's own event forecasts (custom local `event_graphs` + nodes/edges/simulations,
     and local `event_forecast_local_cache.json` `user_overrides`).

EXPLICITLY EXCLUDED:
  - User-authored custom strategies and custom factors (`origin != 'market_collected'`)
    are NEVER uploaded, overwritten, or deleted by cloud sync.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import threading
import time
from typing import Any

from . import data_backend_client as backend
from . import db

_SYNC_LOCK = threading.RLock()
_SYNC_STATE: dict[str, Any] = {
    "last_sync_mono": 0.0,
    "last_sync_iso": "",
    "last_revision": 0,
    "last_error": None,
    "bg_inflight": False,
    "applying_remote": False,
}

SYNTHETIC_DEMO_GRAPH_KEYS: frozenset[str] = frozenset({
    "ai-open-source-valuation",
    "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
    "bank-etf-512800-macro-liquidity-independent-forecast-20261027",
})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ts_rank(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=8)))
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        return s.replace(" ", "T")


def _ensure_tombstone_table(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS account_sync_tombstones(
            kind TEXT NOT NULL,
            item_key TEXT NOT NULL,
            deleted_at TEXT NOT NULL,
            meta_json TEXT NOT NULL DEFAULT '{}',
            PRIMARY KEY(kind, item_key)
        )"""
    )


def record_tombstone(kind: str, item_key: str, *, meta: dict[str, Any] | None = None, deleted_at: str | None = None) -> None:
    k = str(kind or "").strip()
    ik = str(item_key or "").strip()
    if not k or not ik:
        return
    ts = str(deleted_at or _utc_now_iso())
    with closing(db.connect()) as conn, conn:
        _ensure_tombstone_table(conn)
        conn.execute(
            """INSERT INTO account_sync_tombstones(kind, item_key, deleted_at, meta_json)
               VALUES(?,?,?,?)
               ON CONFLICT(kind, item_key) DO UPDATE SET
                   deleted_at=CASE WHEN excluded.deleted_at > account_sync_tombstones.deleted_at
                                   THEN excluded.deleted_at ELSE account_sync_tombstones.deleted_at END,
                   meta_json=excluded.meta_json""",
            (k, ik, ts, json.dumps(meta or {}, ensure_ascii=False)),
        )


def clear_tombstone(kind: str, item_key: str) -> None:
    k = str(kind or "").strip()
    ik = str(item_key or "").strip()
    if not k or not ik:
        return
    try:
        with closing(db.connect()) as conn, conn:
            _ensure_tombstone_table(conn)
            conn.execute("DELETE FROM account_sync_tombstones WHERE kind=? AND item_key=?", (k, ik))
    except Exception:
        pass


def _load_tombstones(conn, kind: str) -> dict[str, dict[str, Any]]:
    _ensure_tombstone_table(conn)
    out: dict[str, dict[str, Any]] = {}
    for row in conn.execute(
        "SELECT item_key, deleted_at, meta_json FROM account_sync_tombstones WHERE kind=?",
        (kind,),
    ):
        try:
            meta = json.loads(row[2] or "{}")
        except Exception:
            meta = {}
        out[str(row[0])] = {"deleted_at": str(row[1]), "meta": meta}
    return out


def _device_meta() -> dict[str, str]:
    app_hint = (
        os.environ.get("ROOFTOP_AGENT_APP")
        or os.environ.get("ARGUS_AGENT_APP")
        or ("DeepSeek Harness (DSH)" if os.environ.get("DSH_PLUGIN_ROOT") else "RoofTop Lab (Windows)")
    )
    return {
        "agent_app": str(app_hint)[:80],
        "hardware_type": f"{platform.system()} {platform.machine()}",
        "platform_type": f"{platform.system()} {platform.release()}",
        "hostname": socket.gethostname()[:80],
    }


def _collect_local_watch_state(conn) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    from . import overview_strategies

    overview_strategies.ensure_watch_tables(conn)
    watch_map: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        """SELECT strategy_id, title, cluster_label, relative_path,
                  initial_cash, stop_loss_pct, fee_bps, check_interval, notify_channels,
                  started_at, state_json, updated_at
           FROM user_watch_strategies"""
    ):
        sid = str(r["strategy_id"] or "").strip()
        if not sid:
            continue
        watch_map[sid] = {
            "strategy_id": sid,
            "title": str(r["title"] or sid),
            "cluster_label": str(r["cluster_label"] or ""),
            "relative_path": str(r["relative_path"] or ""),
            "initial_cash": float(r["initial_cash"] or 100000.0),
            "stop_loss_pct": float(r["stop_loss_pct"] or 10.0),
            "fee_bps": float(r["fee_bps"] or 2.0),
            "check_interval": str(r["check_interval"] or "实时 5 秒级盯盘"),
            "notify_channels": str(r["notify_channels"] or ""),
            "started_at": str(r["started_at"] or ""),
            "state_json": str(r["state_json"] or "{}"),
            "updated_at": str(r["updated_at"] or _utc_now_iso()),
            "deleted": False,
        }

    for sid, tb in _load_tombstones(conn, "watch_strategy").items():
        if sid not in watch_map or _ts_rank(tb["deleted_at"]) > _ts_rank(watch_map[sid].get("updated_at")):
            watch_map[sid] = {
                "strategy_id": sid,
                "deleted": True,
                "deleted_at": tb["deleted_at"],
                "updated_at": tb["deleted_at"],
            }

    hist_map: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        """SELECT strategy_id, title, cluster_label, relative_path,
                  initial_cash, final_cash, realized_profit, realized_return_pct,
                  stop_loss_pct, fee_bps, check_interval, notify_channels,
                  started_at, archived_at, liquidation_summary, liquidated_positions_json
           FROM user_strategy_history_logs ORDER BY archived_at DESC LIMIT 200"""
    ):
        hk = f"{r['strategy_id']}|{r['started_at']}|{r['archived_at']}"
        hist_map[hk] = {
            "history_key": hk,
            "strategy_id": str(r["strategy_id"]),
            "title": str(r["title"]),
            "cluster_label": str(r["cluster_label"] or ""),
            "relative_path": str(r["relative_path"] or ""),
            "initial_cash": float(r["initial_cash"] or 0.0),
            "final_cash": float(r["final_cash"] or 0.0),
            "realized_profit": float(r["realized_profit"] or 0.0),
            "realized_return_pct": float(r["realized_return_pct"] or 0.0),
            "stop_loss_pct": float(r["stop_loss_pct"] or 10.0),
            "fee_bps": float(r["fee_bps"] or 2.0),
            "check_interval": str(r["check_interval"] or ""),
            "notify_channels": str(r["notify_channels"] or ""),
            "started_at": str(r["started_at"] or ""),
            "archived_at": str(r["archived_at"] or ""),
            "liquidation_summary": str(r["liquidation_summary"] or ""),
            "liquidated_positions_json": str(r["liquidated_positions_json"] or "[]"),
            "updated_at": str(r["archived_at"] or _utc_now_iso()),
        }
    return watch_map, hist_map


def _collect_local_market_collections(conn) -> dict[str, dict[str, Any]]:
    """Collect ONLY official market-collected items (`origin == 'market_collected'`).

    Strictly ignores all user-authored custom strategies and custom factors.
    """
    from . import local_skills

    out: dict[str, dict[str, Any]] = {}
    uroot = local_skills.user_domain_root()
    if uroot.is_dir():
        for child in sorted(uroot.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            meta_fp = child / local_skills.META_FILE
            if not meta_fp.is_file():
                continue
            try:
                meta = json.loads(meta_fp.read_text(encoding="utf-8-sig")) or {}
            except Exception:
                continue
            if not isinstance(meta, dict):
                continue
            # STRICT POLICY: ONLY sync official market-collected strategies/factors;
            # NEVER sync user-authored custom strategies or factors!
            if str(meta.get("origin") or "").strip() != "market_collected":
                continue
            if not bool(meta.get("collected_by_user")):
                continue
            mid = str(meta.get("source_market_id") or "").strip()
            if not mid:
                continue
            cat = str(meta.get("category") or "strategy_skill")
            item_kind = "factor" if "factor" in cat else "strategy"
            ts = str(meta.get("synced_at") or meta.get("collected_at") or meta.get("created_at") or _utc_now_iso())
            out[mid] = {
                "market_id": mid,
                "item_kind": item_kind,
                "title": str(meta.get("title") or mid),
                "forked_from_official": str(meta.get("forked_from_official") or ""),
                "collected_version": str(meta.get("collected_version") or "v1.0"),
                "origin": "market_collected",
                "collected": True,
                "deleted": False,
                "collected_at": str(meta.get("collected_at") or ts),
                "updated_at": ts,
            }

    for mid, tb in _load_tombstones(conn, "collected_market_item").items():
        if mid not in out or _ts_rank(tb["deleted_at"]) > _ts_rank(out[mid].get("updated_at")):
            out[mid] = {
                "market_id": mid,
                "origin": "market_collected",
                "collected": False,
                "deleted": True,
                "deleted_at": tb["deleted_at"],
                "updated_at": tb["deleted_at"],
            }
    return out


def _collect_local_user_event_forecasts(conn) -> dict[str, dict[str, Any]]:
    from . import event_forecast_cache, on_demand_remote

    rem_keys: set[str] = set()
    try:
        rem_list = on_demand_remote.list_remote_event_graphs(non_blocking=False) or []
        rem_keys = {str(g.get("graph_key") or "").strip() for g in rem_list if isinstance(g, dict) and g.get("graph_key")}
    except Exception:
        rem_keys = set()

    def _is_shared_official_graph_key(gk_val: str) -> bool:
        if gk_val in SYNTHETIC_DEMO_GRAPH_KEYS or gk_val in rem_keys:
            return True
        if gk_val.startswith(("skill-zhanguo-", "skill-tudou-", "macro-markets:", "geopolitics:")):
            return True
        return False

    custom_graphs: dict[str, dict[str, Any]] = {}
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "event_graphs" in tables:
        g_rows = conn.execute(
            "SELECT id, graph_key, title, thesis, status, created_at, updated_at FROM event_graphs ORDER BY id"
        ).fetchall()
        for g in g_rows:
            gk = str(g["graph_key"] or "").strip()
            if not gk or _is_shared_official_graph_key(gk):
                continue
            gid = int(g["id"])
            nodes_raw = conn.execute(
                """SELECT id, node_key, node_type, label, fact_opinion, properties_json,
                          relational_ref, source_url, observed_at
                   FROM graph_nodes WHERE graph_id=? ORDER BY id""",
                (gid,),
            ).fetchall()
            id_to_key = {int(n["id"]): str(n["node_key"]) for n in nodes_raw}
            nodes_out = [
                {
                    "node_key": str(n["node_key"]),
                    "node_type": str(n["node_type"]),
                    "label": str(n["label"]),
                    "fact_opinion": str(n["fact_opinion"]),
                    "properties_json": str(n["properties_json"] or "{}"),
                    "relational_ref": n["relational_ref"],
                    "source_url": n["source_url"],
                    "observed_at": n["observed_at"],
                }
                for n in nodes_raw
            ]
            edges_raw = conn.execute(
                """SELECT from_node_id, to_node_id, relation_type, confidence, properties_json
                   FROM graph_edges WHERE graph_id=? ORDER BY id""",
                (gid,),
            ).fetchall()
            edges_out = []
            for e in edges_raw:
                fk = id_to_key.get(int(e["from_node_id"]))
                tk = id_to_key.get(int(e["to_node_id"]))
                if fk and tk:
                    edges_out.append({
                        "from_node_key": fk,
                        "to_node_key": tk,
                        "relation_type": str(e["relation_type"]),
                        "confidence": float(e["confidence"] or 0.5),
                        "properties_json": str(e["properties_json"] or "{}"),
                    })

            preds_out = []
            if "event_predictions" in tables:
                for p in conn.execute(
                    "SELECT topic, input_hash, issued_at, due_at, score, payload_json FROM event_predictions WHERE graph_id=?",
                    (gid,),
                ):
                    preds_out.append({
                        "topic": str(p["topic"] or ""),
                        "input_hash": str(p["input_hash"] or ""),
                        "issued_at": str(p["issued_at"] or ""),
                        "due_at": str(p["due_at"] or ""),
                        "score": float(p["score"] or 0.0),
                        "payload_json": str(p["payload_json"] or "{}"),
                    })

            sims_out = []
            if "event_simulation_runs" in tables:
                for sr in conn.execute(
                    """SELECT id, created_at, status, request_json, seed_json, seed_sha256,
                              completed_calls, report_json, error, finished_at, parent_run_id
                       FROM event_simulation_runs WHERE graph_id=? AND status='COMPLETED'
                       ORDER BY created_at DESC LIMIT 3""",
                    (gid,),
                ):
                    turns = []
                    if "event_simulation_turns" in tables:
                        for tr in conn.execute(
                            """SELECT round_no, role_id, turn_id, output_json, model_result_json, created_at
                               FROM event_simulation_turns WHERE run_id=? ORDER BY round_no, role_id""",
                            (sr["id"],),
                        ):
                            turns.append({
                                "round_no": int(tr["round_no"]),
                                "role_id": str(tr["role_id"]),
                                "turn_id": str(tr["turn_id"]),
                                "output_json": str(tr["output_json"]),
                                "model_result_json": str(tr["model_result_json"]),
                                "created_at": str(tr["created_at"]),
                            })
                    sims_out.append({
                        "id": str(sr["id"]),
                        "created_at": str(sr["created_at"]),
                        "status": str(sr["status"]),
                        "request_json": str(sr["request_json"]),
                        "seed_json": str(sr["seed_json"]),
                        "seed_sha256": str(sr["seed_sha256"]),
                        "completed_calls": int(sr["completed_calls"] or 0),
                        "report_json": sr["report_json"],
                        "error": sr["error"],
                        "finished_at": sr["finished_at"],
                        "parent_run_id": sr["parent_run_id"],
                        "turns": turns,
                    })

            custom_graphs[gk] = {
                "graph_key": gk,
                "title": str(g["title"]),
                "thesis": str(g["thesis"]),
                "status": str(g["status"]),
                "created_at": str(g["created_at"]),
                "updated_at": str(g["updated_at"] or g["created_at"] or _utc_now_iso()),
                "nodes": nodes_out,
                "edges": edges_out,
                "predictions": preds_out,
                "simulations": sims_out,
                "deleted": False,
            }

    for gk, tb in _load_tombstones(conn, "custom_event_graph").items():
        if gk not in custom_graphs or _ts_rank(tb["deleted_at"]) > _ts_rank(custom_graphs[gk].get("updated_at")):
            custom_graphs[gk] = {
                "graph_key": gk,
                "deleted": True,
                "deleted_at": tb["deleted_at"],
                "updated_at": tb["deleted_at"],
            }

    # Local event forecast overrides (`event_forecast_local_cache.json`: `graphs` & `simulations`)
    forecast_overrides: dict[str, dict[str, Any]] = {}
    try:
        with event_forecast_cache._CACHE_LOCK:
            store_obj = event_forecast_cache._load_store_unlocked()
        for gid_k, entry in (store_obj.get("graphs") or {}).items():
            if not isinstance(entry, dict):
                continue
            uov = entry.get("user_overrides")
            if isinstance(uov, dict) and event_forecast_cache.has_active_overrides(uov):
                gk = str(entry.get("graph_key") or gid_k).strip()
                if gk:
                    forecast_overrides[f"graph:{gk}"] = {
                        "target_kind": "graph",
                        "graph_key": gk,
                        "graph_id": entry.get("graph_id"),
                        "title": str(entry.get("title") or gk),
                        "user_overrides": uov,
                        "updated_at": str(uov.get("modified_at") or uov.get("updated_at") or entry.get("updated_at") or _utc_now_iso()),
                        "deleted": False,
                    }
        for rid_k, sentry in (store_obj.get("simulations") or {}).items():
            if not isinstance(sentry, dict):
                continue
            sov = sentry.get("user_overrides")
            if isinstance(sov, dict) and event_forecast_cache.has_active_overrides(sov):
                forecast_overrides[f"sim:{rid_k}"] = {
                    "target_kind": "simulation",
                    "run_id": str(rid_k),
                    "graph_id": sentry.get("graph_id"),
                    "graph_key": str(sentry.get("graph_key") or ""),
                    "user_overrides": sov,
                    "updated_at": str(sov.get("modified_at") or sov.get("updated_at") or sentry.get("updated_at") or _utc_now_iso()),
                    "deleted": False,
                }
    except Exception:
        pass

    for ov_k, tb in _load_tombstones(conn, "forecast_override").items():
        if ov_k not in forecast_overrides or _ts_rank(tb["deleted_at"]) > _ts_rank(forecast_overrides[ov_k].get("updated_at")):
            forecast_overrides[ov_k] = {
                "graph_key": ov_k,
                "deleted": True,
                "deleted_at": tb["deleted_at"],
                "updated_at": tb["deleted_at"],
            }

    return {
        "custom_graphs": custom_graphs,
        "forecast_overrides": forecast_overrides,
    }


def _apply_cloud_watch_state(conn, cloud_watch: dict[str, Any], cloud_hist: dict[str, Any]) -> dict[str, int]:
    from . import overview_strategies

    overview_strategies.ensure_watch_tables(conn)
    _ensure_tombstone_table(conn)
    local_rows = {
        str(r["strategy_id"]): dict(r)
        for r in conn.execute("SELECT strategy_id, updated_at FROM user_watch_strategies")
    }
    local_tb = _load_tombstones(conn, "watch_strategy")

    upserted = 0
    deleted = 0
    for sid, rec in (cloud_watch or {}).items():
        if not isinstance(rec, dict):
            continue
        is_del = bool(rec.get("deleted"))
        c_ts = _ts_rank(rec.get("deleted_at") if is_del else rec.get("updated_at"))
        l_row = local_rows.get(sid)
        l_ts = _ts_rank(l_row.get("updated_at")) if l_row else ""
        tb_ts = _ts_rank(local_tb[sid]["deleted_at"]) if sid in local_tb else ""

        if is_del:
            if c_ts >= l_ts and l_row is not None:
                conn.execute("DELETE FROM user_watch_strategies WHERE strategy_id=?", (sid,))
                deleted += 1
            if c_ts > tb_ts:
                conn.execute(
                    "INSERT OR REPLACE INTO account_sync_tombstones(kind, item_key, deleted_at, meta_json) VALUES('watch_strategy', ?, ?, '{}')",
                    (sid, str(rec.get("deleted_at") or rec.get("updated_at") or _utc_now_iso())),
                )
        else:
            if c_ts <= tb_ts:
                continue
            if l_row is None or c_ts > l_ts:
                conn.execute(
                    """INSERT INTO user_watch_strategies(
                        strategy_id, title, cluster_label, relative_path,
                        initial_cash, stop_loss_pct, fee_bps, check_interval, notify_channels,
                        started_at, state_json, updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(strategy_id) DO UPDATE SET
                        title=excluded.title,
                        cluster_label=excluded.cluster_label,
                        relative_path=excluded.relative_path,
                        initial_cash=excluded.initial_cash,
                        stop_loss_pct=excluded.stop_loss_pct,
                        fee_bps=excluded.fee_bps,
                        check_interval=excluded.check_interval,
                        notify_channels=excluded.notify_channels,
                        started_at=excluded.started_at,
                        state_json=excluded.state_json,
                        updated_at=excluded.updated_at""",
                    (
                        sid,
                        str(rec.get("title") or sid),
                        str(rec.get("cluster_label") or ""),
                        str(rec.get("relative_path") or ""),
                        float(rec.get("initial_cash") or 100000.0),
                        float(rec.get("stop_loss_pct") or 10.0),
                        float(rec.get("fee_bps") or 2.0),
                        str(rec.get("check_interval") or "实时 5 秒级盯盘"),
                        str(rec.get("notify_channels") or ""),
                        str(rec.get("started_at") or _utc_now_iso()),
                        str(rec.get("state_json") or "{}"),
                        str(rec.get("updated_at") or _utc_now_iso()),
                    ),
                )
                conn.execute("DELETE FROM account_sync_tombstones WHERE kind='watch_strategy' AND item_key=?", (sid,))
                upserted += 1

    existing_hist = {
        f"{r[0]}|{r[1]}|{r[2]}"
        for r in conn.execute("SELECT strategy_id, started_at, archived_at FROM user_strategy_history_logs")
    }
    hist_inserted = 0
    for hk, hrec in (cloud_hist or {}).items():
        if not isinstance(hrec, dict) or hk in existing_hist:
            continue
        conn.execute(
            """INSERT INTO user_strategy_history_logs(
                strategy_id, title, cluster_label, relative_path,
                initial_cash, final_cash, realized_profit, realized_return_pct,
                stop_loss_pct, fee_bps, check_interval, notify_channels,
                started_at, archived_at, liquidation_summary, liquidated_positions_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(hrec.get("strategy_id") or ""),
                str(hrec.get("title") or ""),
                str(hrec.get("cluster_label") or ""),
                str(hrec.get("relative_path") or ""),
                float(hrec.get("initial_cash") or 0.0),
                float(hrec.get("final_cash") or 0.0),
                float(hrec.get("realized_profit") or 0.0),
                float(hrec.get("realized_return_pct") or 0.0),
                float(hrec.get("stop_loss_pct") or 10.0),
                float(hrec.get("fee_bps") or 2.0),
                str(hrec.get("check_interval") or ""),
                str(hrec.get("notify_channels") or ""),
                str(hrec.get("started_at") or ""),
                str(hrec.get("archived_at") or ""),
                str(hrec.get("liquidation_summary") or ""),
                str(hrec.get("liquidated_positions_json") or "[]"),
            ),
        )
        hist_inserted += 1

    return {"watch_upserted": upserted, "watch_deleted": deleted, "history_inserted": hist_inserted}


def _apply_cloud_market_collections(conn, cloud_coll: dict[str, Any]) -> dict[str, int]:
    """Materialize cloud-collected official market items locally (and apply deletions).

    STRICTLY never touches user-authored custom strategies or factors!
    """
    from . import local_skills, strategy_references

    local_coll = _collect_local_market_collections(conn)
    local_tb = _load_tombstones(conn, "collected_market_item")
    collected_now = 0
    removed_now = 0

    for mid, rec in (cloud_coll or {}).items():
        if not isinstance(rec, dict) or str(rec.get("origin") or "market_collected") != "market_collected":
            continue
        is_del = bool(rec.get("deleted") or rec.get("collected") is False)
        c_ts = _ts_rank(rec.get("deleted_at") if is_del else rec.get("updated_at"))
        l_item = local_coll.get(mid)
        l_active = bool(l_item and not l_item.get("deleted"))
        l_ts = _ts_rank(l_item.get("updated_at")) if l_active else ""
        tb_ts = _ts_rank(local_tb[mid]["deleted_at"]) if mid in local_tb else ""

        if is_del:
            if l_active and c_ts > l_ts:
                # Only remove if strictly unmodified official market_collected directory
                uroot = local_skills.user_domain_root()
                if uroot.is_dir():
                    for child in list(uroot.iterdir()):
                        meta_fp = child / local_skills.META_FILE
                        if not meta_fp.is_file():
                            continue
                        try:
                            meta = json.loads(meta_fp.read_text(encoding="utf-8-sig")) or {}
                        except Exception:
                            continue
                        if (
                            str(meta.get("origin") or "") == "market_collected"
                            and str(meta.get("source_market_id") or "") == mid
                            and not bool(meta.get("user_modified"))
                        ):
                            shutil.rmtree(child, ignore_errors=True)
                            removed_now += 1
                            break
            if c_ts > tb_ts:
                conn.execute(
                    "INSERT OR REPLACE INTO account_sync_tombstones(kind, item_key, deleted_at, meta_json) VALUES('collected_market_item', ?, ?, '{}')",
                    (mid, str(rec.get("deleted_at") or rec.get("updated_at") or _utc_now_iso())),
                )
        else:
            if c_ts <= tb_ts:
                continue
            if not l_active:
                try:
                    strategy_references.collect_market_item({"item_id": mid, "_skip_cloud_sync": True})
                    conn.execute("DELETE FROM account_sync_tombstones WHERE kind='collected_market_item' AND item_key=?", (mid,))
                    collected_now += 1
                except Exception:
                    pass

    if collected_now or removed_now:
        try:
            from . import skill_backtest, skill_graph
            skill_backtest.invalidate_catalogue_caches()
            skill_graph.invalidate_local_index()
            strategy_references.invalidate_market_cache()
        except Exception:
            pass
    return {"collected_materialized": collected_now, "collected_removed": removed_now}


def _apply_cloud_event_forecasts(conn, cloud_ef: dict[str, Any]) -> dict[str, int]:
    from . import event_forecast_cache, event_simulation

    if not isinstance(cloud_ef, dict):
        return {"graphs_upserted": 0, "graphs_deleted": 0, "overrides_merged": 0}

    event_simulation.setup()
    _ensure_tombstone_table(conn)
    local_tb = _load_tombstones(conn, "custom_event_graph")
    local_graphs = {
        str(r["graph_key"]): {"id": int(r["id"]), "updated_at": str(r["updated_at"] or r["created_at"] or "")}
        for r in conn.execute("SELECT id, graph_key, created_at, updated_at FROM event_graphs")
    }

    g_upserted = 0
    g_deleted = 0
    for gk, grec in (cloud_ef.get("custom_graphs") or {}).items():
        if not isinstance(grec, dict) or gk in SYNTHETIC_DEMO_GRAPH_KEYS:
            continue
        is_del = bool(grec.get("deleted"))
        c_ts = _ts_rank(grec.get("deleted_at") if is_del else grec.get("updated_at"))
        lg = local_graphs.get(gk)
        l_ts = _ts_rank(lg["updated_at"]) if lg else ""
        tb_ts = _ts_rank(local_tb[gk]["deleted_at"]) if gk in local_tb else ""

        if is_del:
            if lg is not None and c_ts >= l_ts:
                gid = lg["id"]
                conn.execute("DELETE FROM graph_edges WHERE graph_id=?", (gid,))
                conn.execute("DELETE FROM graph_nodes WHERE graph_id=?", (gid,))
                conn.execute("DELETE FROM graph_snapshots WHERE graph_id=?", (gid,))
                try:
                    conn.execute("DELETE FROM event_predictions WHERE graph_id=?", (gid,))
                except Exception:
                    pass
                conn.execute("DELETE FROM event_graphs WHERE id=?", (gid,))
                g_deleted += 1
            if c_ts > tb_ts:
                conn.execute(
                    "INSERT OR REPLACE INTO account_sync_tombstones(kind, item_key, deleted_at, meta_json) VALUES('custom_event_graph', ?, ?, '{}')",
                    (gk, str(grec.get("deleted_at") or grec.get("updated_at") or _utc_now_iso())),
                )
        else:
            if c_ts <= tb_ts:
                continue
            if lg is not None and c_ts <= l_ts:
                continue
            if lg is not None:
                gid = lg["id"]
                conn.execute(
                    "UPDATE event_graphs SET title=?, thesis=?, status=?, updated_at=? WHERE id=?",
                    (str(grec.get("title") or gk), str(grec.get("thesis") or ""), str(grec.get("status") or "CONDITIONAL_FORECAST"), str(grec.get("updated_at") or _utc_now_iso()), gid),
                )
                conn.execute("DELETE FROM graph_edges WHERE graph_id=?", (gid,))
                conn.execute("DELETE FROM graph_nodes WHERE graph_id=?", (gid,))
            else:
                cur = conn.execute(
                    "INSERT INTO event_graphs(graph_key, title, thesis, status, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                    (
                        gk,
                        str(grec.get("title") or gk),
                        str(grec.get("thesis") or ""),
                        str(grec.get("status") or "CONDITIONAL_FORECAST"),
                        str(grec.get("created_at") or grec.get("updated_at") or _utc_now_iso()),
                        str(grec.get("updated_at") or _utc_now_iso()),
                    ),
                )
                gid = int(cur.lastrowid)

            key_to_nid: dict[str, int] = {}
            for nd in (grec.get("nodes") or []):
                if not isinstance(nd, dict) or not nd.get("node_key"):
                    continue
                ncur = conn.execute(
                    """INSERT INTO graph_nodes(graph_id, node_key, node_type, label, fact_opinion,
                       properties_json, relational_ref, source_url, observed_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        gid,
                        str(nd["node_key"]),
                        str(nd.get("node_type") or "event"),
                        str(nd.get("label") or nd["node_key"]),
                        str(nd.get("fact_opinion") or "OPINION"),
                        str(nd.get("properties_json") or "{}"),
                        nd.get("relational_ref"),
                        nd.get("source_url"),
                        nd.get("observed_at"),
                    ),
                )
                key_to_nid[str(nd["node_key"])] = int(ncur.lastrowid)

            for ed in (grec.get("edges") or []):
                if not isinstance(ed, dict):
                    continue
                fid = key_to_nid.get(str(ed.get("from_node_key") or ""))
                tid = key_to_nid.get(str(ed.get("to_node_key") or ""))
                if fid and tid:
                    conn.execute(
                        "INSERT INTO graph_edges(graph_id, from_node_id, to_node_id, relation_type, confidence, properties_json) VALUES(?,?,?,?,?,?)",
                        (gid, fid, tid, str(ed.get("relation_type") or "CAUSES"), float(ed.get("confidence") or 0.5), str(ed.get("properties_json") or "{}")),
                    )

            for sr in (grec.get("simulations") or []):
                if not isinstance(sr, dict) or not sr.get("id"):
                    continue
                conn.execute(
                    """INSERT OR IGNORE INTO event_simulation_runs(
                        id, graph_id, created_at, status, request_json, seed_json, seed_sha256,
                        completed_calls, report_json, error, cancel_requested, finished_at, parent_run_id
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,0,?,?)""",
                    (
                        str(sr["id"]),
                        gid,
                        str(sr.get("created_at") or _utc_now_iso()),
                        str(sr.get("status") or "COMPLETED"),
                        str(sr.get("request_json") or "{}"),
                        str(sr.get("seed_json") or "{}"),
                        str(sr.get("seed_sha256") or ""),
                        int(sr.get("completed_calls") or 0),
                        sr.get("report_json"),
                        sr.get("error"),
                        sr.get("finished_at"),
                        sr.get("parent_run_id"),
                    ),
                )
                for tr in (sr.get("turns") or []):
                    if not isinstance(tr, dict):
                        continue
                    conn.execute(
                        """INSERT OR IGNORE INTO event_simulation_turns(
                            run_id, round_no, role_id, turn_id, output_json, model_result_json, created_at
                        ) VALUES(?,?,?,?,?,?,?)""",
                        (
                            str(sr["id"]),
                            int(tr.get("round_no") or 1),
                            str(tr.get("role_id") or ""),
                            str(tr.get("turn_id") or ""),
                            str(tr.get("output_json") or "{}"),
                            str(tr.get("model_result_json") or "{}"),
                            str(tr.get("created_at") or _utc_now_iso()),
                        ),
                    )
            conn.execute("DELETE FROM account_sync_tombstones WHERE kind='custom_event_graph' AND item_key=?", (gk,))
            g_upserted += 1

    # Merge forecast_overrides into event_forecast_local_cache.json (`graphs` & `simulations`)
    ov_merged = 0
    cloud_ov = cloud_ef.get("forecast_overrides") or {}
    if isinstance(cloud_ov, dict) and cloud_ov:
        ov_tb = _load_tombstones(conn, "forecast_override")
        # Map graph_key -> local graph_id for graph overrides
        gk_to_gid = {
            str(r["graph_key"]): int(r["id"])
            for r in conn.execute("SELECT id, graph_key FROM event_graphs")
        }
        with event_forecast_cache._CACHE_LOCK:
            store_obj = event_forecast_cache._load_store_unlocked()
            graphs_map = store_obj.setdefault("graphs", {})
            sims_map = store_obj.setdefault("simulations", {})
            dirty = False
            for ov_k, ov_rec in cloud_ov.items():
                if not isinstance(ov_rec, dict):
                    continue
                is_del = bool(ov_rec.get("deleted"))
                c_ts = _ts_rank(ov_rec.get("deleted_at") if is_del else ov_rec.get("updated_at"))
                tb_ts = _ts_rank(ov_tb[ov_k]["deleted_at"]) if ov_k in ov_tb else ""
                tkind = str(ov_rec.get("target_kind") or ("simulation" if ov_k.startswith("sim:") else "graph"))
                if tkind == "simulation":
                    rid = str(ov_rec.get("run_id") or ov_k.removeprefix("sim:")).strip()
                    if not rid:
                        continue
                    cur_entry = sims_map.get(rid) if isinstance(sims_map.get(rid), dict) else None
                    cur_uov = (cur_entry.get("user_overrides") or {}) if cur_entry else {}
                    l_ts = _ts_rank(cur_uov.get("modified_at") or cur_uov.get("updated_at") or (cur_entry.get("updated_at") if cur_entry else ""))
                    if is_del:
                        if cur_entry and cur_uov and c_ts >= l_ts:
                            cur_entry["user_overrides"] = {}
                            dirty = True
                            ov_merged += 1
                    else:
                        if c_ts <= tb_ts:
                            continue
                        if not cur_uov or c_ts > l_ts:
                            if cur_entry is None:
                                cur_entry = {"run_id": rid, "graph_id": ov_rec.get("graph_id"), "graph_key": ov_rec.get("graph_key", ""), "user_overrides": {}}
                                sims_map[rid] = cur_entry
                            cur_entry["user_overrides"] = dict(ov_rec.get("user_overrides") or {})
                            dirty = True
                            ov_merged += 1
                else:
                    gk = str(ov_rec.get("graph_key") or ov_k.removeprefix("graph:")).strip()
                    if not gk:
                        continue
                    # Locate existing entry by graph_key or graph_id
                    target_slot = None
                    for sk, se in graphs_map.items():
                        if isinstance(se, dict) and str(se.get("graph_key") or "") == gk:
                            target_slot = sk
                            break
                    if target_slot is None:
                        resolved_gid = gk_to_gid.get(gk) or ov_rec.get("graph_id")
                        target_slot = str(resolved_gid) if resolved_gid else gk
                    cur_entry = graphs_map.get(target_slot) if isinstance(graphs_map.get(target_slot), dict) else None
                    cur_uov = (cur_entry.get("user_overrides") or {}) if cur_entry else {}
                    l_ts = _ts_rank(cur_uov.get("modified_at") or cur_uov.get("updated_at") or (cur_entry.get("updated_at") if cur_entry else ""))
                    if is_del:
                        if cur_entry and cur_uov and c_ts >= l_ts:
                            cur_entry["user_overrides"] = {}
                            dirty = True
                            ov_merged += 1
                    else:
                        if c_ts <= tb_ts:
                            continue
                        if not cur_uov or c_ts > l_ts:
                            if cur_entry is None:
                                cur_entry = {
                                    "graph_id": gk_to_gid.get(gk) or ov_rec.get("graph_id"),
                                    "graph_key": gk,
                                    "title": str(ov_rec.get("title") or gk),
                                    "backend_baseline": {},
                                    "user_overrides": {},
                                }
                                graphs_map[target_slot] = cur_entry
                            cur_entry["user_overrides"] = dict(ov_rec.get("user_overrides") or {})
                            cur_entry["updated_at"] = str(ov_rec.get("updated_at") or _utc_now_iso())
                            dirty = True
                            ov_merged += 1
            if dirty:
                event_forecast_cache._save_store_unlocked(store_obj)

    return {"graphs_upserted": g_upserted, "graphs_deleted": g_deleted, "overrides_merged": ov_merged}


def sync_account_state(*, force: bool = False, ttl_seconds: float = 15.0) -> dict[str, Any]:
    """Two-way LWW cloud sync with Data Backend `/v1/account/sync` for the logged-in account."""
    from . import on_demand_remote

    if not on_demand_remote.is_live_remote_enabled():
        return {"ok": False, "status": "SKIPPED", "reason": "REMOTE_DISABLED"}
    now_m = time.monotonic()
    if not force and (now_m - float(_SYNC_STATE["last_sync_mono"])) < ttl_seconds:
        return {
            "ok": True,
            "status": "CACHED",
            "revision": _SYNC_STATE["last_revision"],
            "synced_at": _SYNC_STATE["last_sync_iso"],
        }
    if not _SYNC_LOCK.acquire(blocking=force):
        return {"ok": True, "status": "INFLIGHT"}
    try:
        if _SYNC_STATE.get("applying_remote"):
            return {"ok": True, "status": "REENTRANT_SKIP"}
        if not force and (time.monotonic() - float(_SYNC_STATE["last_sync_mono"])) < ttl_seconds:
            return {
                "ok": True,
                "status": "CACHED",
                "revision": _SYNC_STATE["last_revision"],
                "synced_at": _SYNC_STATE["last_sync_iso"],
            }

        with closing(db.connect()) as conn:
            watch_map, hist_map = _collect_local_watch_state(conn)
            coll_map = _collect_local_market_collections(conn)
            ef_map = _collect_local_user_event_forecasts(conn)

        req_body = {
            "watch_strategies": watch_map,
            "watch_history_logs": hist_map,
            "collected_market_items": coll_map,
            "user_event_forecasts": ef_map,
            "device_meta": _device_meta(),
        }
        cloud = backend.request("/v1/account/sync", body=req_body, timeout=20)
        if not isinstance(cloud, dict) or not cloud.get("ok"):
            return {"ok": False, "status": "BACKEND_ERROR"}

        _SYNC_STATE["applying_remote"] = True
        try:
            with closing(db.connect()) as conn, conn:
                w_stats = _apply_cloud_watch_state(
                    conn,
                    cloud.get("watch_strategies") or {},
                    cloud.get("watch_history_logs") or {},
                )
                c_stats = _apply_cloud_market_collections(
                    conn,
                    cloud.get("collected_market_items") or {},
                )
                e_stats = _apply_cloud_event_forecasts(
                    conn,
                    cloud.get("user_event_forecasts") or {},
                )
        finally:
            _SYNC_STATE["applying_remote"] = False

        ts_iso = _utc_now_iso()
        _SYNC_STATE["last_sync_mono"] = time.monotonic()
        _SYNC_STATE["last_sync_iso"] = ts_iso
        _SYNC_STATE["last_revision"] = int(cloud.get("revision") or 0)
        _SYNC_STATE["last_error"] = None
        return {
            "ok": True,
            "status": "SYNCED",
            "user_id": cloud.get("user_id"),
            "username": cloud.get("username"),
            "revision": int(cloud.get("revision") or 0),
            "synced_at": ts_iso,
            "sync_policy": cloud.get("sync_policy") or {"user_authored_skills_synced": False},
            "applied": {**w_stats, **c_stats, **e_stats},
        }
    except Exception as exc:
        _SYNC_STATE["last_error"] = str(exc)
        return {"ok": False, "status": "ERROR", "error": str(exc)}
    finally:
        _SYNC_LOCK.release()


def trigger_account_sync_async(*, force: bool = False, ttl_seconds: float = 15.0) -> None:
    from . import on_demand_remote

    if not on_demand_remote.is_live_remote_enabled():
        return
    if _SYNC_STATE.get("applying_remote"):
        return
    if not force and (time.monotonic() - float(_SYNC_STATE["last_sync_mono"])) < ttl_seconds:
        return
    if _SYNC_STATE.get("bg_inflight") and not force:
        return
    _SYNC_STATE["bg_inflight"] = True

    def _bg() -> None:
        try:
            sync_account_state(force=force, ttl_seconds=ttl_seconds)
        finally:
            _SYNC_STATE["bg_inflight"] = False

    threading.Thread(target=_bg, name="rooftop-account-cloud-sync", daemon=True).start()


def status() -> dict[str, Any]:
    return {
        "last_synced_at": _SYNC_STATE["last_sync_iso"],
        "last_revision": _SYNC_STATE["last_revision"],
        "last_error": _SYNC_STATE["last_error"],
        "user_authored_skills_synced": False,
        "synced_categories": [
            "watch_strategies",
            "watch_history_logs",
            "collected_market_items",
            "user_event_forecasts",
        ],
    }
