"""复用媒体处理流程上传本人头像，并处理重复上传的安全重试。"""

from datetime import UTC, datetime

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.models import MediaAsset
from app.schemas.content import MediaAssetResponse
from app.services.auth import AuthService, Principal
from app.services.media import MediaService


class PlayerAvatarService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.media = MediaService(db)

    def upload(self, principal: Principal, file: UploadFile) -> MediaAssetResponse:
        """上传只创建媒体，玩家保存档案时再确认头像和公开范围。"""

        AuthService.require(principal, "profile.manage.own")
        try:
            asset = self.media.upload(
                principal, file, "玩家上传的头像", datetime.now(UTC), .5, .5,
                permission="profile.manage.own",
            )
        except HTTPException as caught:
            if caught.status_code != 409 or not isinstance(caught.detail, dict):
                raise
            asset = self.db.get(MediaAsset, caught.detail.get("assetId"))
            if (asset is None or asset.owner_user_id != principal.user.id
                    or asset.processing_status != "ready"):
                raise HTTPException(
                    status.HTTP_409_CONFLICT, "这张图片暂不可用，请选择其他头像图片",
                ) from None
        return self.media.response(asset)
