from django.core.management.base import BaseCommand

from core.services import enviar_informe_lunes


class Command(BaseCommand):
    help = 'Genera y envía el informe semanal (lunes) de la Oficina Virtual.'

    def add_arguments(self, parser):
        parser.add_argument('--fecha', type=str, default='', help='Fecha de referencia YYYY-MM-DD (debe ser lunes).')
        parser.add_argument('--solo-calcular', action='store_true', help='Calcula y guarda sin enviar correo.')

    def handle(self, *args, **options):
        fecha = (options.get('fecha') or '').strip() or None
        solo_calcular = bool(options.get('solo_calcular'))
        resultado = enviar_informe_lunes(fecha_referencia=fecha, enviar=not solo_calcular)
        if resultado.get('enviado'):
            self.stdout.write(self.style.SUCCESS(f"Informe enviado: {resultado.get('asunto')}"))
        else:
            self.stdout.write(self.style.WARNING(f"Informe generado (enviado={resultado.get('enviado')}): {resultado.get('asunto')}"))
        if resultado.get('error'):
            self.stderr.write(self.style.ERROR(str(resultado['error'])))
