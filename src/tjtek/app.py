"""FastAPI entry point and WebSocket transport."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .game import CARD_DIR, Game

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="섯다 한 판")
app.mount("/cards", StaticFiles(directory=CARD_DIR), name="cards")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
game = Game()
lock = asyncio.Lock()
# Leave enough time for both stage overlays, all six opponent-card animations,
# and a few seconds of settled results before the next round starts.
RESULT_SECONDS = 10


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    static_dir = BASE_DIR / "static"
    version = max((static_dir / name).stat().st_mtime_ns for name in ("game.js", "style.css"))
    return templates.TemplateResponse(request, "index.html", {"asset_version": version})


async def broadcast() -> None:
    """Called with lock held so state updates and messages keep their order."""
    for seat, player in enumerate(game.players):
        if player is not None and player.socket is not None:
            try:
                await player.socket.send_json(game.snapshot(seat))
            except (RuntimeError, OSError):
                pass


def queue_next_round() -> None:
    if game.phase == "finished" and game.can_continue():
        finished_round = game.round_number
        asyncio.create_task(advance_round(finished_round))


async def advance_round(finished_round: int) -> None:
    await asyncio.sleep(RESULT_SECONDS)
    async with lock:
        if game.phase != "finished" or game.round_number != finished_round or not game.can_continue():
            return
        game.start(auto=True)
        game.run_bot()
        await broadcast()
        queue_next_round()


@app.websocket("/ws")
async def table_socket(websocket: WebSocket):
    await websocket.accept()
    seat = None
    try:
        first = await websocket.receive_json()
        if first.get("type") != "join" or not isinstance(first.get("name"), str):
            await websocket.send_json({"type": "error", "message": "이름을 입력해 주세요."})
            return
        name = first["name"].strip()
        if not name or len(name) > 16:
            await websocket.send_json({"type": "error", "message": "이름은 1~16자로 입력해 주세요."})
            return
        async with lock:
            try:
                seat = game.join(name, websocket, first.get("test_mode") is True)
            except ValueError as exc:
                await websocket.send_json({"type": "error", "message": str(exc)})
                return
            await broadcast()
        while True:
            data = await websocket.receive_json()
            async with lock:
                try:
                    match data.get("type"):
                        case "start":
                            game.start()
                            game.run_bot()
                        case "act":
                            game.act(seat, data.get("action"))
                            game.run_bot()
                        case "add_bot":
                            game.add_bot(seat, data.get("seat"))
                        case "leave":
                            break
                        case _:
                            raise ValueError("알 수 없는 요청입니다.")
                except ValueError as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                else:
                    await broadcast()
                    queue_next_round()
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        if seat is not None:
            async with lock:
                game.leave(seat, websocket)
                await broadcast()
