from django.core.management.base import BaseCommand

from pedidos.services import ServicioPedido


class Command(BaseCommand):
    help = 'Elimina pedidos en estado "Por Confirmar" con más de N días.'

    def add_arguments(self, parser):
        parser.add_argument('--dias', type=int, default=5)

    def handle(self, *args, **options):
        dias = options['dias']
        resultado = ServicioPedido.limpiar_pedidos_por_confirmar(dias=dias)
        eliminados = resultado.get('eliminados', 0)
        self.stdout.write(
            self.style.SUCCESS(
                f'Pedidos "Por Confirmar" eliminados: {eliminados} (>{dias} días).'
            )
        )
