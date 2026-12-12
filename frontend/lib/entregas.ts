import type { ServicioExternoPedido } from "./pedidos";

export type EntregaListItem = {
  id: number;
  cliente_id: number;
  cliente_nombre: string;
  direccion: string;
  provincia: string;
  municipio: string;
  fecha_creacion: string;
  fecha_entrega: string | null;
  fecha_entrega_real: string | null;
  entregado: boolean;
  estado: string;
  cantidad_pedidos: number;
  total_pedidos: string;
  total_anticipos: string;
  saldo_pedidos: string;
  costo_mensajeria: string;
  total_a_cobrar: string;
  total_pendiente: string;
};

export type EntregaPedido = {
  id: number;
  referencia_externa: string;
  libro_titulo: string;
  libro_autor: string;
  cantidad: number;
  precio_venta: string;
  anticipo_recibido: string;
  saldo_pendiente: string;
  estado_nombre: string;
  tipo_entrega?: 'DOMICILIO_PROPIO' | 'DOMICILIO_OTRO' | 'LOCAL';
  calle?: string;
  entre_calles?: string;
  edificio?: string;
  apto_o_casa?: string;
  es_edificio?: boolean;
  nombre_receptor?: string;
  telefono_receptor?: string;
  telefono_entrega?: string;
  direccion_entrega_completa?: string;
  direccion_entrega?: string;
  servicios_externos: ServicioExternoPedido[];
};

export type EntregaDetail = EntregaListItem & {
  cliente_telefono: string;
  cliente_direccion: string;
  notas: string;
  total_descuento: number;
  qr_imagen: string | null;
  pedidos: EntregaPedido[];
};
