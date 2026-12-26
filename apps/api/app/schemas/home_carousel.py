"""首页轮播的管理输入与公开输出。"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.public_content import PublicPhotoEntry


class HomeCarouselWrite(BaseModel):
    mode: Literal["auto", "manual"]
    photo_ids: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(max_length=5)

    @model_validator(mode="after")
    def validate_selection(self) -> "HomeCarouselWrite":
        """拒绝重复图片，并要求手动模式至少保留一张。"""

        if len(self.photo_ids) != len(set(self.photo_ids)):
            raise ValueError("轮播照片不能重复")
        if self.mode == "manual" and not self.photo_ids:
            raise ValueError("手动模式请选择 1 到 5 张照片")
        return self


class HomeCarouselSelection(BaseModel):
    photo_id: str
    title: str
    available: bool


class HomeCarouselResponse(BaseModel):
    mode: Literal["auto", "manual"]
    photo_ids: list[str]
    selections: list[HomeCarouselSelection]


class PublicHomeCarousel(BaseModel):
    mode: Literal["auto", "manual"]
    items: list[PublicPhotoEntry]
