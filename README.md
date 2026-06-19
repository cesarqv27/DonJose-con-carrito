# Tienda Don José

Sistema web en Flask para una tienda de abarrotes con dos módulos:

- **Tienda pública:** catálogo de productos, carrito, registro/inicio de sesión de clientes y confirmación de pedidos.
- **Panel administrador:** gestión de productos, servicios, clientes, usuarios y pedidos recibidos.

## Credenciales demo

Administrador:

- Correo: `admin@demo.com`
- Contraseña: `admin123`

Cliente:

- Correo: `cliente@demo.com`
- Contraseña: `cliente123`

## Flujo de compra

1. El cliente entra a `/tienda`.
2. Agrega productos al carrito.
3. Para confirmar la compra debe iniciar sesión o crear una cuenta.
4. Completa teléfono y dirección.
5. El sistema registra el pedido y descuenta stock.
6. El administrador revisa el pedido en `/pedidos` y cambia su estado.

## Instalación local

```bash
pip install -r requirements.txt
python app.py
```

Luego abrir:

```text
http://127.0.0.1:5000
```

## Rutas principales

- `/` inicio público
- `/tienda` catálogo
- `/carrito` carrito
- `/checkout` confirmar compra, requiere cliente logueado
- `/login` iniciar sesión
- `/registro` crear cuenta de cliente
- `/dashboard` panel admin
- `/productos` CRUD de productos, solo admin
- `/pedidos` pedidos recibidos, solo admin
