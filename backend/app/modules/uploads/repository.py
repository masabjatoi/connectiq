from sqlalchemy import select

from app.db.ownership import OwnedRepository
from app.modules.uploads.models import Upload, UploadContent


class UploadRepository(OwnedRepository[Upload]):
    model = Upload

    def by_sha256(self, sha256: str) -> Upload | None:
        return self.session.scalars(self._select().where(Upload.sha256 == sha256)).first()

    def content(self, upload: Upload) -> UploadContent | None:
        # The upload was already checked to belong to this owner.
        return self.session.scalars(select(UploadContent).where(UploadContent.upload_id == upload.id)).first()

    def count(self) -> int:
        from app.core.pagination import count

        return count(self.session, self._select())
