# Servidor Hogariva (Contabo) · Fase 1

Un solo comando deja listo: Ubuntu actualizado, firewall (solo 22/80/443), fail2ban,
actualizaciones de seguridad automáticas, Docker, PostgreSQL 16 + pgvector,
Redis, n8n y HTTPS automático con Caddy. También instala la copia diaria de las bases
(3:15 a.m., guarda 14 días) y la actualización semanal de los contenedores (domingo 4:30 a.m.).

## Instalar (Luis, desde PowerShell en Windows)

1. `ssh root@IP_DEL_SERVIDOR` y pega la contraseña del correo de Contabo (no se ve al escribir).
2. Pega:
   ```
   curl -fsSL https://raw.githubusercontent.com/luisdavidherreramanjarrez-prog/hogariva-motor/main/blueprint/servidor/instalar.sh -o instalar.sh && bash instalar.sh
   ```
3. Responde las 3 preguntas: dominio del panel, tu correo y la clave de cifrado de n8n
   (la de Render si vamos a traer los flujos; vacía para una nueva).
4. Crea el registro DNS tipo A que te indica al final.

Las claves quedan solo en `/opt/hogariva/.env` del servidor. Nada secreto va a GitHub.

## Qué hay dentro

| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | Los 4 servicios. Postgres y Redis no quedan expuestos a internet. |
| `Caddyfile` | HTTPS con certificado gratis de Let's Encrypt. |
| `db/000_iniciar.sh` | Primera vez: crea la base `hogariva`, pgvector y carga `blueprint/db/001` y `002`. |
| `copia.sh` | Copia diaria de las bases `n8n` y `hogariva` + configuración; la manda cifrada (AES-256, `COPIAS_CLAVE`) por Telegram. |
| `instalar.sh` | Todo lo anterior; se puede volver a correr para actualizar. |

## Pendiente

- Copia fuera del servidor: activa por Telegram (cifrada). Drive (`drive.sh`) queda opcional.
- Migrar los flujos de n8n desde Render/Supabase.
