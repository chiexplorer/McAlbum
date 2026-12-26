"""首页轮播配置与有序照片关系的数据库访问。"""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import HomeCarouselItem, HomeCarouselSettings, Photo


class HomeCarouselRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def settings(self, *, lock: bool = False) -> HomeCarouselSettings | None:
        return self.db.get(
            HomeCarouselSettings, 1, with_for_update=lock, populate_existing=lock,
        )

    def selected_photos(self) -> list[Photo]:
        return list(self.db.scalars(
            select(Photo).join(HomeCarouselItem, HomeCarouselItem.photo_id == Photo.id)
            .order_by(HomeCarouselItem.position)
        ))

    def replace(self, photo_ids: list[str]) -> None:
        """在调用方已锁定配置行的事务内整体替换顺序。"""

        self.db.execute(delete(HomeCarouselItem))
        self.db.add_all(
            HomeCarouselItem(position=index, photo_id=photo_id)
            for index, photo_id in enumerate(photo_ids)
        )
