"""Historical, non-PII data provenance for AI data collection."""

from django.db import models


_REAL_USER_CREATION_TOKEN = object()


class ProvenanceQuerySet(models.QuerySet):
    """Prevent ordinary ORM bulk operations from rewriting historical origin."""

    def update(self, **kwargs):
        if "data_provenance" in kwargs:
            raise ValueError("La provenance historique est immuable.")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if "data_provenance" in fields:
            raise ValueError("La provenance historique est immuable.")
        return super().bulk_update(objs, fields, batch_size=batch_size)

    def bulk_create(self, objs, **kwargs):
        objects = list(objs)
        for obj in objects:
            obj._prepare_provenance_for_insert()
        return super().bulk_create(objects, **kwargs)


class ProvenanceManager(models.Manager.from_queryset(ProvenanceQuerySet)):
    pass


class DataProvenance(models.TextChoices):
    REAL = "real", "Real"
    DEMO = "demo", "Demo"
    UNKNOWN = "unknown", "Unknown"


def provenance_of(source):
    if source is None:
        return None
    if getattr(source, "is_demo", False):
        return DataProvenance.DEMO
    value = getattr(source, "data_provenance", DataProvenance.UNKNOWN)
    if value == DataProvenance.DEMO:
        return DataProvenance.DEMO
    if value == DataProvenance.REAL:
        return DataProvenance.REAL
    return DataProvenance.UNKNOWN


def combine_provenance(*sources):
    values = [provenance_of(source) for source in sources if source is not None]
    if not values:
        return DataProvenance.UNKNOWN
    if DataProvenance.DEMO in values:
        return DataProvenance.DEMO
    if all(value == DataProvenance.REAL for value in values):
        return DataProvenance.REAL
    return DataProvenance.UNKNOWN


class ProvenanceTrackedModel(models.Model):
    """Capture origin once on insert and reject later provenance rewrites."""

    data_provenance = models.CharField(
        max_length=8, choices=DataProvenance.choices,
        default=DataProvenance.UNKNOWN, editable=False, db_index=True,
    )

    class Meta:
        abstract = True

    objects = ProvenanceManager()

    def provenance_sources(self):
        return ()

    def infer_data_provenance(self):
        return combine_provenance(*self.provenance_sources())

    def __init__(self, *args, **kwargs):
        self._data_provenance_explicit = "data_provenance" in kwargs
        super().__init__(*args, **kwargs)

    def _prepare_provenance_for_insert(self, authority=None):
        inferred = self.infer_data_provenance()
        explicit = self._data_provenance_explicit
        supplied = self.data_provenance

        if explicit and supplied not in DataProvenance.values:
            raise ValueError("Valeur de provenance inconnue.")

        if authority is _REAL_USER_CREATION_TOKEN:
            if getattr(self, "is_demo", False):
                raise ValueError("Un compte de démonstration ne peut pas être déclaré réel.")
            self.data_provenance = DataProvenance.REAL
        elif explicit and supplied == DataProvenance.REAL and inferred != DataProvenance.REAL:
            raise ValueError("Une provenance réelle exige une source réelle établie.")
        elif explicit and supplied in (DataProvenance.DEMO, DataProvenance.UNKNOWN):
            # Explicit values may only make provenance more conservative.
            self.data_provenance = (
                DataProvenance.DEMO
                if inferred == DataProvenance.DEMO or supplied == DataProvenance.DEMO
                else DataProvenance.UNKNOWN
            )
        else:
            self.data_provenance = inferred

        if self.data_provenance not in DataProvenance.values:
            raise ValueError("Valeur de provenance inconnue.")
        self._data_provenance_explicit = False

    def save(self, *args, **kwargs):
        authority = kwargs.pop("_provenance_authority", None)
        if self._state.adding:
            self._prepare_provenance_for_insert(authority=authority)
        elif self.pk is not None:
            using = kwargs.get("using") or self._state.db
            stored = type(self)._base_manager.using(using).filter(pk=self.pk).values_list(
                "data_provenance", flat=True
            ).first()
            if stored is not None and stored != self.data_provenance:
                raise ValueError("La provenance historique est immuable.")
        return super().save(*args, **kwargs)
