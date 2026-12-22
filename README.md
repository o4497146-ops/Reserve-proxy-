# Cloady — one-service VLESS over WebSocket

This project runs Xray as a single web service. Cloady terminates HTTPS/TLS at its managed edge and forwards WebSocket traffic to the container on port 3000.

## Files
- `Dockerfile`
- `config.json`

## Deploy on Cloady
1. Put these two files in the repository root (same level).
2. Remove/rename `compose.yaml` so Cloady detects the Dockerfile instead.
3. Create a new application from this repository, or redeploy the app after changing its build source/configuration.
4. Set the service's HTTP endpoint to container port `3000`.
5. Use the Cloady-provided hostname as the client address and TLS SNI/Host. The platform-managed certificate is for that hostname.
6. Client transport: WebSocket; path: `/Telegram-@LibsVPN_UK`; TLS enabled on the client-facing connection.

## Important
- The VLESS UUID and WebSocket path from the supplied configuration are retained.
- TLS is terminated by Cloady's HTTPS edge; Xray listens internally without TLS.
- This does not reproduce third-party Host/SNI values such as `Smarty.uk` or `nexus-websocket-b.intercom.io`. Those names require control/authorization over the corresponding DNS and TLS endpoint. Do not configure a third-party hostname as a disguise for this service.
- The client's public port is normally 443 on the Cloady HTTPS hostname; the container listens on 3000.
