#!/usr/bin/env bash
# Smoke test de CORS e /docs da API do RUmo (OWASP API8:2023 · issue #143).
#
# Uso:
#   ./smoke_cors.sh <URL_DA_API> <ORIGEM_DO_FRONT> [docs-desligado]
#
# Exemplos:
#   ./smoke_cors.sh http://localhost:8001 https://fcte-mapping.exemplo.app
#   ./smoke_cors.sh https://<api-producao> https://<front-producao> docs-desligado
#
# Sai com código 0 se tudo passou e 1 se algo falhou (dá para usar no CI).
set -u

API="${1:?informe a URL da API, ex.: http://localhost:8001}"
FRONT="${2:?informe a origem do front-end, ex.: https://meu-front.app}"
ESPERA_DOCS="${3:-}"
INTRUSO="https://site-malicioso.exemplo"
falhas=0

ok()    { printf '  \033[32mOK\033[0m   %s\n' "$1"; }
falha() { printf '  \033[31mFALHA\033[0m %s\n' "$1"; falhas=$((falhas + 1)); }

acao() { # imprime o Access-Control-Allow-Origin devolvido para a origem $1
  curl -s -o /dev/null -D - -X OPTIONS "$API/perguntar" \
    -H "Origin: $1" \
    -H "Access-Control-Request-Method: POST" \
    -H "Access-Control-Request-Headers: content-type" \
  | tr -d '\r' | awk -F': ' 'tolower($1)=="access-control-allow-origin"{print $2}'
}

echo "API:   $API"
echo "Front: $FRONT"
echo

echo "1. A API está no ar"
status=$(curl -s -o /dev/null -w '%{http_code}' "$API/saude")
[ "$status" = "200" ] && ok "/saude respondeu 200" || falha "/saude respondeu $status"

echo "2. O front autorizado é liberado"
v=$(acao "$FRONT")
[ "$v" = "$FRONT" ] && ok "Access-Control-Allow-Origin: $v" || falha "esperava '$FRONT', veio '${v:-nada}'"

echo "3. Uma origem estranha é bloqueada"
v=$(acao "$INTRUSO")
if [ -z "$v" ]; then ok "nenhum Access-Control-Allow-Origin para $INTRUSO"
elif [ "$v" = "*" ]; then falha "CORS ainda é '*' (RUMO_CORS_ORIGINS não foi configurada)"
else falha "a origem estranha recebeu '$v'"
fi

echo "4. Cabeçalhos de segurança"
cab=$(curl -s -o /dev/null -D - "$API/saude" | tr -d '\r' | tr 'A-Z' 'a-z')
for h in "x-content-type-options: nosniff" "x-frame-options: deny" "referrer-policy: no-referrer"; do
  echo "$cab" | grep -q "^$h" && ok "$h" || falha "faltou '$h'"
done

if [ "$ESPERA_DOCS" = "docs-desligado" ]; then
  echo "5. /docs, /redoc e /openapi.json fora do ar para o público"
  # 404 = RUMO_DOCS_ATIVO=0; 401 = rota barrada pelo RUMO_API_TOKEN (#148) antes de chegar ao 404
  for rota in /docs /redoc /openapi.json; do
    s=$(curl -s -o /dev/null -w '%{http_code}' "$API$rota")
    case "$s" in
      404|401) ok "$rota → $s" ;;
      *) falha "$rota → $s (esperava 404 ou 401; falta RUMO_DOCS_ATIVO=0?)" ;;
    esac
  done
fi

echo
if [ "$falhas" -eq 0 ]; then echo "Tudo certo."; exit 0; fi
echo "$falhas verificação(ões) falharam."; exit 1
