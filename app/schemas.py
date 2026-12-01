from datetime import date, datetime, time

from pydantic import BaseModel, Field, model_validator


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class UserOut(BaseModel):
    id: int
    telegram_chat_id: int | None
    display_name: str


class UserCreate(BaseModel):
    telegram_chat_id: int = Field(gt=0)
    display_name: str = Field(default="", max_length=120)


class UserPatch(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)


class LoginCodeOut(BaseModel):
    code: str
    url: str
    expires_at: datetime


class LessonIn(BaseModel):
    lesson_date: date
    start_time: time
    end_time: time
    subject: str = Field(min_length=1, max_length=300)
    kind: str = Field(min_length=1, max_length=120)
    rooms: str = Field(default="", max_length=400)
    teachers: str = Field(default="", max_length=500)
    weekday: str = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def time_order(self) -> "LessonIn":
        if self.end_time <= self.start_time:
            raise ValueError("конец пары должен быть позже начала")
        return self


class LessonCreate(LessonIn):
    group_name: str = Field(min_length=1, max_length=40)


class LessonPatch(BaseModel):
    lesson_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=300)
    kind: str | None = Field(default=None, min_length=1, max_length=120)
    rooms: str | None = Field(default=None, max_length=400)
    teachers: str | None = Field(default=None, max_length=500)
    weekday: str | None = Field(default=None, min_length=1, max_length=40)


class LessonOut(BaseModel):
    id: int
    group_name: str
    lesson_date: date
    start_time: str
    end_time: str
    subject: str
    kind: str
    rooms: str
    teachers: str
    weekday: str
    active: bool


class LessonPersonalOut(LessonOut):
    note: str | None = None
    deadlines: list[str] = Field(default_factory=list)
    skipped: bool = False


class RevisionOut(BaseModel):
    id: int
    lesson_id: int
    changed_at: datetime
    change_kind: str
    url: str
    session: bool
    date_label: str
    lesson_date: date
    start_time: str
    end_time: str
    subject: str
    kind: str
    rooms: str
    teachers: str
    weekday: str
    previous_lesson_date: date | None
    previous_start_time: str | None
    previous_end_time: str | None
    previous_subject: str | None
    previous_kind: str | None
    previous_rooms: str | None
    previous_teachers: str | None
    previous_weekday: str | None


class SyncIn(BaseModel):
    group_name: str = Field(min_length=1, max_length=40)
    start: date
    end: date
    lessons: list[LessonIn]


class SyncRevisionOut(BaseModel):
    revision_id: int
    change_kind: str
    date: date
    date_label: str
    start: str
    subject: str
    session: bool
    url: str


class SyncOut(BaseModel):
    created: int
    updated: int
    removed: int
    restored: int
    unchanged: int
    revisions: list[SyncRevisionOut]


class MarkBody(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class DeadlineBody(BaseModel):
    body: str = Field(min_length=1, max_length=500)


class NoteOut(BaseModel):
    id: int
    lesson_id: int
    body: str
    lesson_date: date
    start_time: str
    subject: str


class DeadlineOut(BaseModel):
    id: int
    lesson_id: int
    body: str
    lesson_date: date
    start_time: str
    subject: str


class SkipOut(BaseModel):
    id: int
    lesson_id: int
    lesson_date: date
    start_time: str
    subject: str


class DayItem(BaseModel):
    key: str
    label: str
    lesson_id: int
    deadlines: list[str]
    note: str | None
    skipped: bool


class NearestDeadline(BaseModel):
    when: str
    subject: str
    text: str
    key: str
    lesson_id: int
    url: str


class DayOut(BaseModel):
    date: date
    skipped_keys: list[str]
    items: list[DayItem]
    nearest_deadline: NearestDeadline | None
