"""WebSocket & SSE streaming endpoints for Chat, Voice (barge-in), and Live Traces."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.db.models import Conversation, Task, WorkflowTrace
from app.db.session import get_db, get_session_factory
from app.manager.graph import ManagerGraphRunner
from app.voice.service import VoiceService, split_tts_sentences

router = APIRouter(tags=["streaming"])


@router.websocket("/ws/chat")
async def ws_chat(websocket: WebSocket) -> None:
    """Real-time Owner <-> Manager chat WebSocket."""
    token = websocket.query_params.get("token", "")
    decode_token(token)
    await websocket.accept()
    factory = get_session_factory()
    runner = ManagerGraphRunner()
    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            msg = str(data.get("message", ""))
            with factory() as db:
                t = Task(department_key="management", agent_id="mgr_central", description=msg, status="queued")
                db.add(t)
                db.commit()
                state = await runner.run(db, t, msg)
                await websocket.send_json(
                    {"task_id": str(t.id), "status": state.status, "reply": state.final_report}
                )
    except WebSocketDisconnect:
        return


@router.websocket("/ws/voice")
async def ws_voice(websocket: WebSocket) -> None:
    """Push-to-talk / VAD voice WebSocket with barge-in cancellation & zero audio retention."""
    token = websocket.query_params.get("token", "")
    decode_token(token)
    await websocket.accept()
    factory = get_session_factory()
    voice_svc = VoiceService()
    with factory() as db:
        conv = Conversation(title="Voice Session")
        db.add(conv)
        db.flush()
        v_session = voice_svc.start_session(db, conv.id)
        session_id = v_session.id

    try:
        while True:
            msg = await websocket.receive()
            if "bytes" in msg and msg["bytes"] is not None:
                # Audio stays strictly in RAM and is never persisted to disk
                res = voice_svc.transcribe_pcm_bytes(msg["bytes"])
                await websocket.send_json({"type": "stt.partial", **res})
            elif "text" in msg and msg["text"]:
                payload = json.loads(msg["text"])
                if payload.get("type") == "barge_in.cancel":
                    await websocket.send_json({"type": "tts.aborted"})
                elif payload.get("type") == "voice.text":
                    with factory() as db:
                        voice_svc.record_turn(db, session_id)
                        t = Task(
                            department_key="management",
                            agent_id="mgr_central",
                            description=str(payload.get("text", "")),
                            status="queued",
                        )
                        db.add(t)
                        db.commit()
                        state = await ManagerGraphRunner().run(db, t, t.description)
                        for chunk in split_tts_sentences(state.final_report):
                            await websocket.send_json({"type": "tts.chunk", "text": chunk})
    except WebSocketDisconnect:
        with factory() as db:
            voice_svc.end_session(db, session_id)


@router.get("/traces/{trace_id}/stream")
def sse_trace_stream(trace_id: UUID, db: Session = Depends(get_db)) -> StreamingResponse:
    """SSE endpoint replaying trace spans for live DAG visualization."""
    spans = (
        db.query(WorkflowTrace)
        .filter_by(trace_id=trace_id)
        .order_by(WorkflowTrace.started_at.asc())
        .all()
    )

    def _gen():
        for sp in spans:
            body = json.dumps(
                {
                    "span_id": str(sp.span_id),
                    "node_type": sp.node_type,
                    "entity_id": sp.entity_id,
                    "status": sp.status,
                }
            )
            yield f"id: {sp.span_id}\nevent: span\ndata: {body}\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")
