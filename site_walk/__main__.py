"""CLI 入口：python -m site_walk web / demo / doctor。"""

import json
from pathlib import Path

import typer
import uvicorn

from site_walk.adapters.db import DB_PATH, init_db, store
from site_walk.app import service
from site_walk.iface.config import PRODUCT

app = typer.Typer(help="Site Walk：现场巡检问题台")


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 工作台。"""
    init_db()
    store.ensure_seed()
    uvicorn.run("site_walk.iface.web:app", host=host, port=port, reload=False)


@app.command()
def demo(json_out: bool = False) -> None:
    """用内置种子跑一次巡检汇总，输出未结问题。"""
    init_db()
    snapshot = service.demo_snapshot()
    payload = {
        "walk": snapshot["walk"]["name"],
        "summary": snapshot["summary"],
        "unresolved": [
            {"id": item["id"], "title": item["title"], "owner": item["owner"], "status": item["status_label"]}
            for item in snapshot["items"]
        ],
    }
    if json_out:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    typer.echo(
        f"{snapshot['walk']['name']}：{snapshot['summary']['unresolved']} 项未结，"
        f"{snapshot['summary']['closed']} 项已闭环。"
    )
    for item in snapshot["items"]:
        typer.echo(
            f"- {item['id']} | {item['area_label']} | {item['title']} | {item['owner']} | {item['status_label']}"
        )


@app.command()
def doctor() -> None:
    """检查数据库、种子、照片目录和模型设置。"""
    init_db()
    store.ensure_seed()
    snapshot = service.workbench()
    typer.echo(f"db={DB_PATH}")
    typer.echo(
        f"walk={snapshot['walk']['id']} items={snapshot['summary']['total']} "
        f"unresolved={snapshot['summary']['unresolved']}"
    )
    uploads = Path("data") / "uploads"
    typer.echo(f"uploads={uploads.exists()} samples={(Path('assets') / 'sample-photos').exists()}")
    typer.echo(f"product={PRODUCT['name']} {PRODUCT['cn']}")


if __name__ == "__main__":
    app()
