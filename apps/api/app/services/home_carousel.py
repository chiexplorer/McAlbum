"""首页轮播权限、有效图片过滤与整组配置保存。"""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.repositories.home_carousel import HomeCarouselRepository
from app.schemas.home_carousel import (
    HomeCarouselResponse,
    HomeCarouselSelection,
    HomeCarouselWrite,
    PublicHomeCarousel,
)
from app.services.auth import AuthService, Principal
from app.services.public_content import PublicContentService


class HomeCarouselService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = HomeCarouselRepository(db)
        self.content = PublicContentService(db)

    def public(self) -> PublicHomeCarousel:
        settings = self.repo.settings()
        if settings is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "请先完成首页轮播数据库迁移")
        photo_ids = None
        if settings.mode == "manual":
            photo_ids = [photo.id for photo in self.repo.selected_photos()]
        return PublicHomeCarousel(
            mode=settings.mode, items=self.content.carousel_photos(photo_ids),
        )

    def read(self, principal: Principal) -> HomeCarouselResponse:
        AuthService.require(principal, "home.carousel.manage")
        settings = self.repo.settings()
        if settings is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "请先完成首页轮播数据库迁移")
        photos = self.repo.selected_photos()
        photo_ids = [photo.id for photo in photos]
        available = {entry.photo.id for entry in self.content.carousel_photos(photo_ids)}
        return HomeCarouselResponse(
            mode=settings.mode, photo_ids=photo_ids,
            selections=[HomeCarouselSelection(
                photo_id=photo.id, title=photo.title, available=photo.id in available,
            ) for photo in photos],
        )

    def save(self, principal: Principal, payload: HomeCarouselWrite) -> HomeCarouselResponse:
        """锁定单例行后校验并保存模式与顺序，同一事务记录审计。"""

        AuthService.require(principal, "home.carousel.manage")
        settings = self.repo.settings(lock=True)
        if settings is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "请先完成首页轮播数据库迁移")
        available = {entry.photo.id for entry in self.content.carousel_photos(payload.photo_ids)}
        if payload.mode == "manual" and set(payload.photo_ids) != available:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "所选照片已下架或图片不可用，请重新选择",
            )
        photo_ids = [photo_id for photo_id in payload.photo_ids if photo_id in available]
        settings.mode = payload.mode
        settings.updated_at = utc_now()
        self.repo.replace(photo_ids)
        AuthService(self.db).audit(
            principal.user.id, "home.carousel.update", "home-carousel", "home",
            {"mode": payload.mode, "photoIds": photo_ids},
        )
        self.db.commit()
        return self.read(principal)
