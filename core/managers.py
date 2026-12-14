from django.db import models


class NoAnuladosManager(models.Manager):
    """Manager por defecto que oculta los registros anulados en reportes.

    Usa ``Model.all_objects`` para acceder también a los anulados (editor de
    base de datos, anulación y relaciones internas).
    """

    def get_queryset(self):
        return super().get_queryset().filter(anulado=False)
