from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from notepad_core import storage


class NoteInput(BaseModel):
    id: str | None = None
    title: str = Field(min_length=1, max_length=200)
    content: str


def create_notepad_router(
    get_current_user,
    get_user_id,
    storage_dir=None,
):
    router = APIRouter(
        prefix="/api/notepad",
        tags=["Notepad"],
    )

    def authenticated_user_id(user):
        if user is None:
            raise HTTPException(status_code=401, detail="Authentication required.")

        user_id = get_user_id(user)

        if user_id is None or not str(user_id).strip():
            raise HTTPException(status_code=401, detail="Valid user ID required.")

        return user_id
    @router.get("/notes")
    def list_user_notes(user=Depends(get_current_user)):
        user_id = authenticated_user_id(user)

        try:
            return storage.list_notes(user_id, storage_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/notes")
    def save_user_note(data: NoteInput, user=Depends(get_current_user)):
        user_id = authenticated_user_id(user)

        try:
            return storage.save_note(
                user_id=user_id,
                title=data.title,
                content=data.content,
                note_id=data.id,
                storage_dir=storage_dir,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.delete("/notes/{note_id}")
    def delete_user_note(note_id: str, user=Depends(get_current_user)):
        user_id = authenticated_user_id(user)

        try:
            deleted = storage.delete_note(user_id, note_id, storage_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        if not deleted:
            raise HTTPException(status_code=404, detail="Note not found.")

        return {"success": True}

    return router



