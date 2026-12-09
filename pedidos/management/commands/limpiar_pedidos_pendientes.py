from django.core.management.base import BaseCommand

from pedidos.services import ServicioPedido


class Command(BaseCommand):
    help = 'Elimina pedidos en estado "Por Confirmar" con más de N horas.'

    def add_arguments(self, parser):
        parser.add_argument('--horas', type=int, default=24)

    def handle(self, *args, **options):
        horas = options['horas']
        resultado = ServicioPedido.limpiar_pedidos_por_confirmar(horas=horas)
        eliminados = resultado.get('eliminados', 0)
        self.stdout.write(
            self.style.SUCCESS(
                f'Pedidos "Por Confirmar" eliminados: {eliminados} (>{horas} horas).'
            )
        )
