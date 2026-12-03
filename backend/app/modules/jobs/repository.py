import uuid

from app.db.ownership import OwnedRepository
from app.modules.jobs.models import ProcessingJob


class JobRepository(OwnedRepository[ProcessingJob]):
    model = ProcessingJob

    def by_upload(self, upload_id: uuid.UUID) -> ProcessingJob | None:
        return self.session.scalars(self._select().where(ProcessingJob.upload_id == upload_id)).first()

    def by_uploads(self, upload_ids: list[uuid.UUID]) -> dict[uuid.UUID, ProcessingJob]:
        if not upload_ids:
            return {}
        jobs = self.session.scalars(self._select().where(ProcessingJob.upload_id.in_(upload_ids)))
        return {j.upload_id: j for j in jobs}
